"""暴露给前端的 js_api 方法（window.pywebview.api.*）。"""

from __future__ import annotations

import ctypes
import functools
import inspect
import json
import logging
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import webview

from . import APP_NAME, APP_VERSION, demo, feishu, paths
from .const import RULE_TYPES, RUN_STATUSES, TRIGGER_RERUN, TRIGGER_TYPES
from .db import Database, repo_flows, repo_runs, repo_schedules, repo_settings
from .events import EventBus
from .flows.introspect import introspect
from .flows.validate import validate_flow_payload
from .license import LicenseError, LicenseGuard
from .license_notifier import config_from_mapping, send_test_notification
from .media_server import MediaServer
from .runner.manager import RunManager
from .scheduler.rules import normalize_rule, preview_next_times
from .scheduler.service import ScheduleService
from .util import now_iso

logger = logging.getLogger(__name__)

_FLOW_FIELDS = (
    "name",
    "description",
    "python_path",
    "script_path",
    "work_dir",
    "args_schema",
    "args_source",
    "default_args",
    "record_video",
    "timeout_sec",
    "enabled",
)


def _copy_text_to_clipboard(text: str) -> bool:
    """普通权限写 Windows 剪贴板（64 位下必须显式声明指针类型的 argtypes/restype，否则句柄会被截断）。"""
    if os.name != "nt":
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = wintypes.BOOL
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.restype = ctypes.c_void_p
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.OpenClipboard.restype = wintypes.BOOL
        user32.EmptyClipboard.restype = wintypes.BOOL
        user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.restype = wintypes.BOOL

        GMEM_MOVEABLE = 0x0002
        CF_UNICODETEXT = 13
        opened = False
        for _ in range(5):
            if user32.OpenClipboard(None):
                opened = True
                break
            time.sleep(0.05)
        if not opened:
            logger.warning("copy_text: OpenClipboard failed, err=%s", ctypes.get_last_error())
            return False

        handle = None
        try:
            if not user32.EmptyClipboard():
                logger.warning("copy_text: EmptyClipboard failed, err=%s", ctypes.get_last_error())
                return False
            buf = ctypes.create_unicode_buffer(str(text))
            size = ctypes.sizeof(buf)
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
            if not handle:
                logger.warning("copy_text: GlobalAlloc failed, err=%s", ctypes.get_last_error())
                return False
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                logger.warning("copy_text: GlobalLock failed, err=%s", ctypes.get_last_error())
                return False
            try:
                ctypes.memmove(ptr, buf, size)
            finally:
                kernel32.GlobalUnlock(handle)
            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                logger.warning("copy_text: SetClipboardData failed, err=%s", ctypes.get_last_error())
                return False
            handle = None  # 所有权已交给系统，不能 GlobalFree
            return True
        finally:
            if handle:
                kernel32.GlobalFree(handle)
            user32.CloseClipboard()
    except Exception:  # noqa: BLE001
        logger.exception("copy_text failed")
        return False


def _clean_schema(schema) -> list[dict]:
    """规范化参数定义，补齐字段并重排 index。"""
    cleaned: list[dict] = []
    if not isinstance(schema, list):
        return cleaned
    for i, raw in enumerate(schema):
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        kind = raw.get("kind") if raw.get("kind") in ("bool", "int", "float", "str", "choice") else "str"
        choices = raw.get("choices")
        if isinstance(choices, (list, tuple)):
            choices = [str(c) for c in choices]
        else:
            choices = None
        cleaned.append(
            {
                "name": name,
                "label": str(raw.get("label") or name),
                "flag": str(raw.get("flag") or ("--" + name.replace("_", "-"))).strip(),
                "kind": kind,
                "required": bool(raw.get("required", False)),
                "default": raw.get("default", None),
                "choices": choices,
                "help": str(raw.get("help") or ""),
                "positional": bool(raw.get("positional", False)),
                "index": i,
            }
        )
    return cleaned


def _requires_activation(fallback=None):
    """未激活时拦截业务 API：只允许激活相关白名单方法调用。"""

    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            active = self._is_activated() if hasattr(self, "_is_activated") else bool(getattr(self, "_activated", False))
            if not active:
                if fallback is not None:
                    return fallback() if callable(fallback) else fallback
                return {"ok": False, "code": "NOT_ACTIVATED", "message": "软件未激活或授权已到期，请先完成激活"}
            return fn(self, *args, **kwargs)

        wrapper.__signature__ = inspect.signature(fn)
        return wrapper

    return decorator


# 未激活时仍可调用的白名单（安装码/激活/复制/退出/窗口绑定）；其余公开方法默认全部拦截
_API_ALLOWLIST = {"get_bootstrap", "get_activation_info", "activate", "copy_text", "quit_app", "bind_window"}
_API_STRING_FALLBACK = {"pick_file", "pick_folder"}


def _guard_public_api(cls):
    for name, attr in list(cls.__dict__.items()):
        if name.startswith("_") or name in _API_ALLOWLIST or not callable(attr):
            continue
        fallback = "" if name in _API_STRING_FALLBACK else None
        setattr(cls, name, _requires_activation(fallback)(attr))
    return cls


@_guard_public_api
class Api:
    def __init__(self, db: Database, guard: LicenseGuard, events: EventBus, data_root: Path,
                 runner: RunManager | None = None, scheduler: ScheduleService | None = None,
                 media_server: MediaServer | None = None, manage_services: bool = False):
        self.db = db
        self.guard = guard
        self.events = events
        self.data_root = Path(data_root)
        self.runner = runner or RunManager(db, events, self.data_root)
        self.scheduler = scheduler or ScheduleService(db, self.runner, events)
        self.media = media_server or MediaServer(self.data_root)
        self._window = None
        self._manage_services = bool(manage_services)
        self._services_started = False
        self._activated = bool(self.guard.status().get("activated"))

    def bind_window(self, window) -> None:
        self._window = window

    def _is_activated(self) -> bool:
        """动态检查激活与到期状态（运行中到期后立即拦截业务接口）。"""
        try:
            return bool(self.guard.status().get("activated"))
        except Exception:  # noqa: BLE001
            logger.exception("check activation status failed")
            return False

    def _start_services(self) -> None:
        """激活成功后再启动任务执行/定时/媒体服务，未激活时保持休眠。"""
        if self._services_started or not self._manage_services:
            return
        self.runner.start()
        self.scheduler.start()
        self.media.start()
        self._services_started = True
        logger.info("business services started (runner/scheduler/media)")

    # ---------- 应用/激活 ----------

    def get_activation_info(self) -> dict:
        """激活页/状态轮询专用：只返回安装码与授权状态等最小信息。"""
        status = self.guard.status()
        return {
            "ok": True,
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "install_code": status.get("install_code", ""),
            "activated": bool(status.get("activated")),
            "reason": status.get("reason", ""),
            "customer": status.get("customer", ""),
            "issued_at": status.get("issued_at", ""),
            "activated_at": status.get("activated_at", ""),
            "expires_at": status.get("expires_at", ""),
            "expires_at_local": status.get("expires_at_local", ""),
            "permanent": bool(status.get("permanent")),
            "expired": bool(status.get("expired")),
            "remaining_seconds": status.get("remaining_seconds"),
            "days_left": status.get("days_left"),
            "clock_rollback": bool(status.get("clock_rollback")),
        }

    def get_bootstrap(self) -> dict:
        status = self.guard.status()
        if not self._is_activated():
            # 未激活/已到期不返回设置/枚举/业务数据，防止通过 API 探测主界面信息
            return {
                "app_name": APP_NAME,
                "app_version": APP_VERSION,
                "status": status,
            }
        return {
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "status": status,
            "settings": self.get_settings(),
            "enums": {
                "run_statuses": RUN_STATUSES,
                "trigger_types": TRIGGER_TYPES,
                "rule_types": RULE_TYPES,
            },
        }

    def activate(self, code: str) -> dict:
        try:
            status = self.guard.activate(code)
        except LicenseError as exc:
            return {"ok": False, "message": str(exc)}
        except Exception as exc:  # noqa: BLE001
            logger.exception("activate failed")
            return {"ok": False, "message": f"激活失败：{exc}"}
        self._activated = bool(status.get("activated"))
        try:
            with self.db.tx() as conn:
                conn.execute(
                    "INSERT INTO activation (id, install_code, license_code, customer, issued_at, activated_at) "
                    "VALUES (1, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET install_code=excluded.install_code, license_code=excluded.license_code, "
                    "customer=excluded.customer, issued_at=excluded.issued_at, activated_at=excluded.activated_at",
                    (
                        status["install_code"],
                        "".join(str(code).split()),
                        status.get("customer", ""),
                        status.get("issued_at", ""),
                        status.get("activated_at") or now_iso(),
                    ),
                )
        except Exception:  # noqa: BLE001
            logger.exception("write activation record failed")
        logger.info("activated: customer=%s expires_at=%s", status.get("customer", ""), status.get("expires_at_local", ""))
        self._start_services()
        return {"ok": True, "status": status}

    # ---------- 飞书通知 ----------

    def list_feishu_chats(self, app_id: str = "", app_secret: str = "") -> dict:
        try:
            chats = feishu.list_chats(app_id, app_secret)
            return {"ok": True, "chats": chats}
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if "权限" in msg or "scope" in msg.lower() or "99991672" in msg:
                msg += "；请确认飞书应用已开通 im:chat:readonly（或 im:chat）权限并发布版本，且机器人已加入群聊"
            return {"ok": False, "message": msg, "chats": []}

    def test_feishu_notification(self, config: dict | None = None) -> dict:
        if isinstance(config, dict):
            raw = config
        else:
            with self.db.read() as conn:
                raw = repo_settings.get_all(conn)
        cfg = config_from_mapping(raw)
        # 测试时不要求先打开总开关
        cfg["enabled"] = True
        res = send_test_notification(cfg, self.guard)
        return res

    # ---------- 设置 ----------

    def get_settings(self) -> dict:
        with self.db.read() as conn:
            return repo_settings.get_all(conn)

    def save_settings(self, patch: dict) -> dict:
        if not isinstance(patch, dict):
            return {"ok": False, "message": "参数格式不正确"}
        with self.db.tx() as conn:
            settings = repo_settings.set_many(conn, patch)
        if "auto_start" in patch:
            self._apply_auto_start(bool(settings.get("auto_start")))
        return {"ok": True, "settings": settings}

    def _apply_auto_start(self, enabled: bool) -> None:
        """开机自启只写当前用户 HKCU\\...\\Run，无需管理员；源码运行时不写注册表。"""
        if not paths.is_frozen():
            return
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE
            ) as key:
                if enabled:
                    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, f'"{sys.executable}"')
                else:
                    try:
                        winreg.DeleteValue(key, APP_NAME)
                    except FileNotFoundError:
                        pass
        except Exception:  # noqa: BLE001
            logger.exception("apply auto_start failed")

    # ---------- 流程管理 ----------

    def list_flows(self, keyword: str | None = None, enabled: bool | None = None) -> dict:
        with self.db.read() as conn:
            flows = repo_flows.list_flows(conn, keyword, enabled)
            rows = conn.execute(
                """
                SELECT flow_id, id, status, start_time, created_at FROM (
                    SELECT flow_id, id, status, start_time, created_at,
                           ROW_NUMBER() OVER (PARTITION BY flow_id ORDER BY created_at DESC, rowid DESC) AS rn
                    FROM runs
                ) WHERE rn = 1
                """
            ).fetchall()
            schedule_counts = {
                int(r["flow_id"]): int(r["cnt"])
                for r in conn.execute("SELECT flow_id, COUNT(*) AS cnt FROM schedules GROUP BY flow_id").fetchall()
            }
            run_counts = {
                int(r["flow_id"]): int(r["cnt"])
                for r in conn.execute("SELECT flow_id, COUNT(*) AS cnt FROM runs GROUP BY flow_id").fetchall()
            }
        latest = {int(r["flow_id"]): dict(r) for r in rows}
        for flow in flows:
            flow["last_run"] = latest.get(int(flow["id"]))
            flow["param_count"] = len(flow.get("args_schema") or [])
            flow["running"] = self.runner.is_busy(int(flow["id"]))
            flow["schedule_count"] = int(schedule_counts.get(int(flow["id"]), 0))
            flow["run_count"] = int(run_counts.get(int(flow["id"]), 0))
        return {"ok": True, "flows": flows}

    def get_flow(self, flow_id: int) -> dict:
        try:
            fid = int(flow_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "流程 ID 不正确"}
        with self.db.read() as conn:
            flow = repo_flows.get_flow(conn, fid)
        if not flow:
            return {"ok": False, "message": "流程不存在"}
        flow["running"] = self.runner.is_busy(fid)
        return {"ok": True, "flow": flow}

    def validate_flow(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {"ok": False, "errors": ["参数格式不正确"], "warnings": []}
        data = dict(payload)
        data["args_schema"] = _clean_schema(payload.get("args_schema"))
        return validate_flow_payload(data)

    def introspect_script(self, python_path: str, script_path: str, work_dir: str = "") -> dict:
        return introspect(python_path or "", script_path or "", work_dir or "")

    def save_flow(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {"ok": False, "message": "参数格式不正确"}
        flow_id = payload.get("id")
        data = {k: payload.get(k) for k in _FLOW_FIELDS if k in payload}
        data.setdefault("description", "")
        data.setdefault("args_schema", [])
        data.setdefault("args_source", "none")
        data.setdefault("default_args", {})
        data.setdefault("record_video", False)
        data.setdefault("timeout_sec", 0)
        data.setdefault("enabled", True)
        data["args_schema"] = _clean_schema(data.get("args_schema"))
        # 默认参数只保留 schema 中存在的参数（若提供了 schema）
        if isinstance(data.get("default_args"), dict):
            names = {item["name"] for item in data["args_schema"]}
            data["default_args"] = {k: v for k, v in data["default_args"].items() if (not names or k in names)}
        else:
            data["default_args"] = {}
        data["name"] = (data.get("name") or "").strip()
        for key in ("python_path", "script_path", "work_dir"):
            if isinstance(data.get(key), str):
                data[key] = data[key].strip()

        validation = validate_flow_payload(data)
        if not validation["ok"]:
            return {"ok": False, "message": "；".join(validation["errors"]), "errors": validation["errors"]}

        try:
            with self.db.tx() as conn:
                if flow_id:
                    fid = int(flow_id)
                    if not repo_flows.get_flow(conn, fid):
                        return {"ok": False, "message": "流程不存在"}
                    flow = repo_flows.update_flow(conn, fid, data)
                else:
                    flow = repo_flows.create_flow(conn, data)
        except sqlite3.IntegrityError:
            return {"ok": False, "message": "流程名称已存在，请换一个名称"}
        except Exception as exc:  # noqa: BLE001
            logger.exception("save flow failed")
            return {"ok": False, "message": f"保存失败：{exc}"}
        return {"ok": True, "flow": flow, "warnings": validation["warnings"]}

    def delete_flow(self, flow_id: int) -> dict:
        try:
            fid = int(flow_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "流程 ID 不正确"}
        if self.runner.is_busy(fid):
            return {"ok": False, "message": "该流程正在执行或排队中，无法删除"}
        with self.db.tx() as conn:
            ok = repo_flows.delete_flow(conn, fid)
        if not ok:
            return {"ok": False, "message": "流程不存在"}
        return {"ok": True}

    def duplicate_flow(self, flow_id: int) -> dict:
        try:
            fid = int(flow_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "流程 ID 不正确"}
        with self.db.tx() as conn:
            src = repo_flows.get_flow(conn, fid)
            if not src:
                return {"ok": False, "message": "流程不存在"}
            base_name = f"{src['name']} - 副本"
            name = base_name
            n = 2
            while conn.execute("SELECT 1 FROM flows WHERE name = ?", (name,)).fetchone():
                name = f"{base_name} {n}"
                n += 1
            data = {k: src.get(k) for k in _FLOW_FIELDS}
            data["name"] = name
            data["enabled"] = src.get("enabled", True)
            new_flow = repo_flows.create_flow(conn, data)
        return {"ok": True, "flow": new_flow}

    def toggle_flow(self, flow_id: int, enabled: bool) -> dict:
        try:
            fid = int(flow_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "流程 ID 不正确"}
        with self.db.tx() as conn:
            flow = repo_flows.set_enabled(conn, fid, bool(enabled))
        if not flow:
            return {"ok": False, "message": "流程不存在"}
        return {"ok": True, "flow": flow}

    # ---------- 执行 ----------

    def run_flow_now(self, flow_id: int, params_override: dict | None = None) -> dict:
        try:
            fid = int(flow_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "流程 ID 不正确"}
        with self.db.read() as conn:
            flow = repo_flows.get_flow(conn, fid)
        if not flow:
            return {"ok": False, "message": "流程不存在"}
        if not flow.get("enabled", True):
            return {"ok": False, "message": "流程已停用，请先启用后再执行"}
        if not isinstance(params_override, dict):
            params_override = {}
        return self.runner.submit(flow, trigger_type="manual", params_override=params_override)

    def rerun(self, run_id: str) -> dict:
        with self.db.read() as conn:
            run = repo_runs.get_run(conn, run_id)
        if not run:
            return {"ok": False, "message": "执行记录不存在"}
        with self.db.read() as conn:
            flow = repo_flows.get_flow(conn, int(run["flow_id"]))
        if not flow:
            return {"ok": False, "message": "原流程已不存在"}
        return self.runner.submit(flow, trigger_type=TRIGGER_RERUN, params_override=run.get("params") or {})

    def get_run(self, run_id: str) -> dict:
        with self.db.read() as conn:
            run = repo_runs.get_run(conn, run_id)
        if not run:
            return {"ok": False, "message": "执行记录不存在"}
        return {"ok": True, "run": run}

    def get_run_log(self, run_id: str, offset: int = 0) -> dict:
        return self.runner.get_run_log(run_id, offset)

    def cancel_run(self, run_id: str) -> dict:
        return self.runner.cancel_run(run_id)

    # ---------- 定时计划 ----------

    def list_schedules(self, flow_id=None) -> dict:
        try:
            fid = int(flow_id) if flow_id not in (None, "") else None
        except (TypeError, ValueError):
            fid = None
        with self.db.read() as conn:
            schedules = repo_schedules.list_schedules(conn, fid)
            counts = {
                int(r["schedule_id"]): int(r["cnt"])
                for r in conn.execute(
                    "SELECT schedule_id, COUNT(*) AS cnt FROM runs WHERE schedule_id IS NOT NULL GROUP BY schedule_id"
                ).fetchall()
            }
        for s in schedules:
            s["run_count"] = int(counts.get(int(s["id"]), 0))
        return {"ok": True, "schedules": [self.scheduler.enrich(s) for s in schedules]}

    def preview_schedule(self, rule_type: str, rule: dict | None = None) -> dict:
        return preview_next_times(rule_type or "", rule or {}, count=3)

    def save_schedule(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {"ok": False, "message": "参数格式不正确"}
        sid = payload.get("id")
        flow_id = payload.get("flow_id")
        name = (payload.get("name") or "").strip()
        rule_type = payload.get("rule_type") or ""
        rule = payload.get("rule") if isinstance(payload.get("rule"), dict) else {}
        errors: list[str] = []
        if not name:
            errors.append("请输入计划名称")
        elif len(name) > 80:
            errors.append("计划名称不能超过 80 个字符")
        flow = None
        if flow_id in (None, ""):
            errors.append("请选择流程")
        else:
            try:
                with self.db.read() as conn:
                    flow = repo_flows.get_flow(conn, int(flow_id))
            except (TypeError, ValueError):
                flow = None
            if not flow:
                errors.append("所选流程不存在")
        norm = normalize_rule(rule_type, rule)
        if not norm["ok"]:
            errors.extend(norm["errors"])
        if errors:
            msg = "；".join(errors)
            return {"ok": False, "message": msg, "errors": errors}

        args_override = payload.get("args_override") if isinstance(payload.get("args_override"), dict) else {}
        data = {
            "flow_id": int(flow_id),
            "name": name,
            "rule_type": rule_type,
            "rule": norm["rule"],
            "args_override": args_override,
            "enabled": bool(payload.get("enabled", True)),
        }
        try:
            with self.db.tx() as conn:
                if sid:
                    if not repo_schedules.get_schedule(conn, int(sid)):
                        return {"ok": False, "message": "定时计划不存在"}
                    sched = repo_schedules.update_schedule(conn, int(sid), data)
                else:
                    sched = repo_schedules.create_schedule(conn, data)
        except Exception as exc:  # noqa: BLE001
            logger.exception("save schedule failed")
            return {"ok": False, "message": f"保存失败：{exc}"}
        self.scheduler.reload_schedule(int(sched["id"]))
        self.events.emit("schedule_changed", None)
        with self.db.read() as conn:
            run_count = conn.execute("SELECT COUNT(*) FROM runs WHERE schedule_id = ?", (int(sched["id"]),)).fetchone()[0]
        out_sched = self.scheduler.enrich(sched)
        out_sched["run_count"] = int(run_count or 0)
        return {"ok": True, "schedule": out_sched}

    def delete_schedule(self, schedule_id: int) -> dict:
        try:
            sid = int(schedule_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "计划 ID 不正确"}
        with self.db.tx() as conn:
            ok = repo_schedules.delete_schedule(conn, sid)
        if not ok:
            return {"ok": False, "message": "定时计划不存在"}
        self.scheduler.remove_schedule(sid)
        self.events.emit("schedule_changed", None)
        return {"ok": True}

    def toggle_schedule(self, schedule_id: int, enabled: bool) -> dict:
        try:
            sid = int(schedule_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "计划 ID 不正确"}
        with self.db.tx() as conn:
            sched = repo_schedules.set_enabled(conn, sid, bool(enabled))
        if not sched:
            return {"ok": False, "message": "定时计划不存在"}
        self.scheduler.reload_schedule(sid)
        self.events.emit("schedule_changed", None)
        with self.db.read() as conn:
            run_count = conn.execute("SELECT COUNT(*) FROM runs WHERE schedule_id = ?", (sid,)).fetchone()[0]
        out_sched = self.scheduler.enrich(sched)
        out_sched["run_count"] = int(run_count or 0)
        return {"ok": True, "schedule": out_sched}

    def run_schedule_now(self, schedule_id: int) -> dict:
        return self.scheduler.run_now(schedule_id)

    # ---------- 执行记录 ----------

    def list_runs(self, filters: dict | None = None) -> dict:
        f = filters if isinstance(filters, dict) else {}
        statuses = f.get("statuses")
        if isinstance(statuses, str):
            statuses = [statuses] if statuses else None
        if not isinstance(statuses, list) or not statuses:
            statuses = None
        flow_id = f.get("flow_id")
        try:
            flow_id = int(flow_id) if flow_id not in (None, "") else None
        except (TypeError, ValueError):
            flow_id = None
        schedule_id = f.get("schedule_id")
        try:
            schedule_id = int(schedule_id) if schedule_id not in (None, "") else None
        except (TypeError, ValueError):
            schedule_id = None
        trigger_type = f.get("trigger_type") or None
        date_from = f.get("date_from") or None
        date_to = f.get("date_to") or None
        try:
            page = int(f.get("page") or 1)
            page_size = int(f.get("page_size") or 20)
        except (TypeError, ValueError):
            page, page_size = 1, 20
        with self.db.read() as conn:
            res = repo_runs.list_runs(
                conn,
                flow_id=flow_id,
                schedule_id=schedule_id,
                statuses=statuses,
                trigger_type=trigger_type,
                date_from=date_from,
                date_to=date_to,
                page=page,
                page_size=page_size,
            )
        return {"ok": True, **res}

    # ---------- 录屏回放 ----------

    def get_run_video_url(self, run_id: str) -> dict:
        with self.db.read() as conn:
            run = repo_runs.get_run(conn, run_id)
        if not run:
            return {"ok": False, "message": "执行记录不存在"}
        rel = run.get("video_path")
        if not rel:
            return {"ok": False, "message": "该次执行没有录屏"}
        path = self.data_root / rel
        if not path.is_file() or path.stat().st_size <= 0:
            return {"ok": False, "message": "录屏文件不存在或为空"}
        return {"ok": True, "url": self.media.url_for(run_id)}

    # ---------- 看板 ----------

    def get_dashboard(self) -> dict:
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        start7 = (now - timedelta(days=6)).strftime("%Y-%m-%d")

        def conv(row):
            d = dict(row)
            d["params"] = json.loads(d.pop("params_json", "{}") or "{}")
            d["command"] = json.loads(d.pop("command_json", "[]") or "[]")
            return d

        with self.db.read() as conn:
            flows = repo_flows.list_flows(conn)
            today_rows = conn.execute(
                "SELECT trigger_type, status FROM runs WHERE substr(created_at,1,10) = ?", (today,)
            ).fetchall()
            rows7 = conn.execute(
                "SELECT flow_id, flow_name, status, created_at FROM runs WHERE substr(created_at,1,10) >= ?",
                (start7,),
            ).fetchall()
            running_count = conn.execute("SELECT COUNT(*) FROM runs WHERE status = 'running'").fetchone()[0]
            queued_count = conn.execute("SELECT COUNT(*) FROM runs WHERE status = 'queued'").fetchone()[0]
            running_rows = conn.execute(
                "SELECT * FROM runs WHERE status IN ('queued','running') ORDER BY created_at ASC, rowid ASC LIMIT 10"
            ).fetchall()
            recent_rows = conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC, rowid DESC LIMIT 8"
            ).fetchall()
            schedules = repo_schedules.list_schedules(conn)

        buckets: dict[str, dict] = {}
        for i in range(6, -1, -1):
            d = (now - timedelta(days=i)).strftime("%Y-%m-%d")
            buckets[d] = {"date": d, "label": d[5:], "success": 0, "failed": 0, "other": 0}

        succ7 = 0
        fail7 = 0
        flow_stats: dict[int, dict] = {}
        for r in rows7:
            d = str(r["created_at"] or "")[:10]
            st = r["status"]
            b = buckets.get(d)
            if b is not None:
                if st == "success":
                    b["success"] += 1
                    succ7 += 1
                elif st in ("failed", "timeout", "error"):
                    b["failed"] += 1
                    fail7 += 1
                else:
                    b["other"] += 1
            key = int(r["flow_id"])
            stat = flow_stats.setdefault(
                key, {"flow_id": key, "name": r["flow_name"], "success": 0, "failed": 0, "total": 0}
            )
            stat["total"] += 1
            if st == "success":
                stat["success"] += 1
            elif st in ("failed", "timeout", "error"):
                stat["failed"] += 1

        terminated = succ7 + fail7
        rate = round(succ7 / terminated * 100, 1) if terminated else None
        flow_top = sorted(flow_stats.values(), key=lambda x: (-x["total"], x["name"]))[:5]

        upcoming = []
        for s in schedules:
            es = self.scheduler.enrich(s)
            if es.get("enabled") and es.get("next_run_time"):
                upcoming.append(
                    {
                        "id": es["id"],
                        "name": es["name"],
                        "flow_name": es.get("flow_name", ""),
                        "rule_text": es.get("rule_text", ""),
                        "next_run_time": es["next_run_time"],
                    }
                )
        upcoming.sort(key=lambda x: x["next_run_time"])
        upcoming = upcoming[:5]

        kpis = {
            "flow_total": len(flows),
            "flow_enabled": sum(1 for f in flows if f["enabled"]),
            "schedule_total": len(schedules),
            "schedule_enabled": sum(1 for s in schedules if s.get("enabled")),
            "today_runs": len(today_rows),
            "today_success": sum(1 for r in today_rows if r["status"] == "success"),
            "today_failed": sum(1 for r in today_rows if r["status"] in ("failed", "timeout", "error")),
            "today_manual": sum(1 for r in today_rows if r["trigger_type"] == "manual"),
            "today_schedule": sum(1 for r in today_rows if r["trigger_type"] == "schedule"),
            "running": running_count,
            "queued": queued_count,
            "success_rate_7d": rate,
        }
        with self.db.read() as conn:
            totals = conn.execute(
                "SELECT COUNT(*) AS total, "
                "COALESCE(SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END), 0) AS success, "
                "COALESCE(SUM(CASE WHEN status IN ('failed','timeout','error') THEN 1 ELSE 0 END), 0) AS failed "
                "FROM runs"
            ).fetchone()
        kpis["total_runs"] = int(totals["total"] or 0)
        kpis["total_success"] = int(totals["success"] or 0)
        kpis["total_failed"] = int(totals["failed"] or 0)
        return {
            "ok": True,
            "kpis": kpis,
            "trend": list(buckets.values()),
            "flow_top": flow_top,
            "running": [conv(r) for r in running_rows],
            "upcoming": upcoming,
            "recent": [conv(r) for r in recent_rows],
        }

    # ---------- 演示数据 ----------

    def get_demo_status(self) -> dict:
        try:
            return demo.demo_status(self.db, self.data_root)
        except Exception as exc:  # noqa: BLE001
            logger.exception("get demo status failed")
            return {"ok": False, "has_demo": False, "message": f"读取演示数据状态失败：{exc}"}

    def load_demo_data(self) -> dict:
        try:
            res = demo.load_demo(self.db, self.scheduler, self.events, self.data_root)
            self._reload_scheduler()
            logger.info("demo data loaded: %s", res.get("counts"))
            return res
        except Exception as exc:  # noqa: BLE001
            logger.exception("load demo data failed")
            return {"ok": False, "message": f"生成演示数据失败：{exc}"}

    def clear_demo_data(self) -> dict:
        try:
            res = demo.clear_demo(self.db, self.scheduler, self.events, self.data_root)
            self._reload_scheduler()
            logger.info("demo data cleared: %s", res.get("deleted"))
            return res
        except Exception as exc:  # noqa: BLE001
            logger.exception("clear demo data failed")
            return {"ok": False, "message": f"清除演示数据失败：{exc}"}

    def _reload_scheduler(self) -> None:
        try:
            self.scheduler.reload_all()
        except Exception:  # noqa: BLE001
            logger.exception("reload scheduler failed")

    # ---------- 系统交互 ----------

    def copy_text(self, text: str) -> bool:
        return _copy_text_to_clipboard(text)

    def pick_file(self, file_types=None) -> str:
        if self._window is None:
            return ""
        try:
            types = tuple(file_types) if file_types else ("所有文件 (*.*)",)
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN, allow_multiple=False, file_types=types
            )
            return result[0] if result else ""
        except Exception:  # noqa: BLE001
            logger.exception("pick_file failed")
            return ""

    def pick_folder(self) -> str:
        if self._window is None:
            return ""
        try:
            result = self._window.create_file_dialog(webview.FileDialog.FOLDER)
            return result[0] if result else ""
        except Exception:  # noqa: BLE001
            logger.exception("pick_folder failed")
            return ""

    def open_path(self, path: str = "") -> dict:
        if path:
            target = Path(path)
            if not target.is_absolute():
                target = self.data_root / target
        else:
            target = self.data_root
        try:
            if not target.exists():
                return {"ok": False, "message": "路径不存在"}
            os.startfile(str(target))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": str(exc)}

    def quit_app(self) -> bool:
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:  # noqa: BLE001
                logger.exception("destroy window failed")
        return True