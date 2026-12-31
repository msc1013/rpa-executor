"""授权到期飞书通知服务。

规则：
- 剩余时间不足 3 天：每天本地时间 12:00 后发送一次（当天错过则在后续检查补发一次）；
- 已过期：同一个激活码/到期时间只发送一次；
- 发送失败不更新已发送标记，30 分钟后重试；不影响主程序运行。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import APP_VERSION
from .db import repo_settings
from .feishu import AT_ALL, build_card, field, send_card
from .license.guard import LicenseGuard
from .license.verify import parse_exp_to_utc
from .util import atomic_write_json, read_json

logger = logging.getLogger(__name__)

WARNING_SECONDS = 3 * 86400
RETRY_DELAY = timedelta(minutes=30)
CHECK_INTERVAL = 30.0


def _normalize_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.astimezone().astimezone(timezone.utc)
    return now.astimezone(timezone.utc)


def _local_text(now_utc: datetime) -> str:
    return now_utc.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days > 0:
        return f"{days} 天 {hours} 小时"
    if hours > 0:
        return f"{hours} 小时 {minutes} 分钟"
    return f"{max(1, minutes)} 分钟"


def _remaining_text(seconds: float | int | None) -> str:
    if seconds is None:
        return "—"
    return _format_duration(seconds)


def config_from_mapping(data: dict | None) -> dict:
    """兼容 settings 扁平键（feishu_*）和前端对象的配置解析。"""
    src = data or {}

    def pick(key: str, default=""):
        if key in src:
            return src.get(key)
        if f"feishu_{key}" in src:
            return src.get(f"feishu_{key}")
        return default

    return {
        "enabled": bool(pick("enabled", False)),
        "mode": str(pick("mode", "app") or "app").strip().lower(),
        "app_id": str(pick("app_id", "") or "").strip(),
        "app_secret": str(pick("app_secret", "") or "").strip(),
        "chat_id": str(pick("chat_id", "") or "").strip(),
        "chat_name": str(pick("chat_name", "") or "").strip(),
        "webhook_url": str(pick("webhook_url", "") or "").strip(),
        "webhook_secret": str(pick("webhook_secret", "") or "").strip(),
    }


def validate_config(cfg: dict) -> str:
    mode = cfg.get("mode") or "app"
    if mode == "webhook":
        if not cfg.get("webhook_url"):
            return "请填写 Webhook 地址"
        return ""
    if not cfg.get("app_id") or not cfg.get("app_secret"):
        return "请填写飞书 AppID 和 AppSecret"
    if not cfg.get("chat_id"):
        return "请选择通知群"
    return ""


def _status_state_text(status: dict) -> str:
    if status.get("permanent"):
        return "已激活（永久有效）"
    if status.get("expired"):
        return "已过期"
    if status.get("activated"):
        return f"已激活（剩余 {_remaining_text(status.get('remaining_seconds'))}）"
    return str(status.get("reason") or "未激活")


def build_warning_card(status: dict, now_utc: datetime) -> dict:
    remaining = _remaining_text(status.get("remaining_seconds"))
    card = build_card(
        "⏰ RPA执行器授权即将到期",
        "orange",
        summary=f"{AT_ALL}\n**授权剩余时间不足 3 天，请及时续期。**\n当前剩余：**{remaining}**",
        fields=[
            field("客户名称", status.get("customer") or "未填写"),
            field("安装码", status.get("install_code")),
            field("到期时间", status.get("expires_at_local")),
            field("剩余时间", remaining),
            field("软件版本", APP_VERSION),
            field("通知时间", _local_text(now_utc)),
        ],
        sections=["**建议**\n请联系管理员获取新的激活码，在“设置 > 重新激活”中粘贴续期。"],
        note="RPA执行器 · 授权到期预警",
    )
    return card


def build_expired_card(status: dict, now_utc: datetime, guard: LicenseGuard | None = None) -> dict:
    exp_raw = status.get("expires_at") or ""
    expired_for = "—"
    if exp_raw:
        try:
            exp_dt = parse_exp_to_utc(exp_raw)
            effective = guard.effective_now(now_utc)[0] if guard is not None else now_utc
            elapsed = (effective - exp_dt).total_seconds()
            expired_for = "刚刚过期" if elapsed <= 0 else _format_duration(elapsed)
        except Exception:  # noqa: BLE001
            expired_for = "—"
    return build_card(
        "🔴 RPA执行器授权已过期",
        "red",
        summary=f"{AT_ALL}\n**授权已到期，软件已限制继续执行新任务。**",
        fields=[
            field("客户名称", status.get("customer") or "未填写"),
            field("安装码", status.get("install_code")),
            field("到期时间", status.get("expires_at_local")),
            field("已过期", expired_for),
            field("软件版本", APP_VERSION),
            field("通知时间", _local_text(now_utc)),
        ],
        sections=["**处理建议**\n请重新签发激活码并在激活页粘贴续期。"],
        note="RPA执行器 · 授权到期通知",
    )


def build_test_card(status: dict, now_utc: datetime) -> dict:
    return build_card(
        "🔔 RPA执行器飞书通知测试",
        "blue",
        summary=f"{AT_ALL}\n**飞书通知配置测试成功，后续授权预警与过期通知将发送到本群。**",
        fields=[
            field("客户名称", status.get("customer") or "未填写"),
            field("安装码", status.get("install_code")),
            field("到期时间", status.get("expires_at_local") or "—"),
            field("当前状态", _status_state_text(status)),
            field("软件版本", APP_VERSION),
            field("测试时间", _local_text(now_utc)),
        ],
        note="RPA执行器 · 飞书通知测试",
    )


def send_test_notification(config: dict, guard: LicenseGuard, now: datetime | None = None) -> dict:
    cfg = config_from_mapping(config)
    err = validate_config(cfg)
    if err:
        return {"ok": False, "message": err}
    now_utc = _normalize_now(now)
    try:
        status = guard.status(now=now_utc)
        card = build_test_card(status, now_utc)
        send_card(cfg, card)
        return {"ok": True, "message": "测试通知已发送（包含@所有人）"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": str(exc)}


class LicenseNotificationService:
    def __init__(
        self,
        guard: LicenseGuard,
        db,
        data_root: str | Path,
        interval: float = CHECK_INTERVAL,
    ):
        self.guard = guard
        self.db = db
        self.data_root = Path(data_root)
        self.state_path = self.data_root / "license_notify_state.json"
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._retry_after: dict[str, datetime] = {}
        self._last_config_error = ""

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="rpa-license-notify", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.check_once()
            except Exception:  # noqa: BLE001
                logger.exception("license notification check failed")
            self._stop.wait(self.interval)

    def _load_config(self) -> dict:
        with self.db.read() as conn:
            settings = repo_settings.get_all(conn)
        return config_from_mapping(settings)

    def _load_state(self) -> dict:
        state = read_json(self.state_path, {})
        return state if isinstance(state, dict) else {}

    def _save_state(self, state: dict) -> None:
        try:
            atomic_write_json(self.state_path, state)
        except Exception:  # noqa: BLE001
            logger.exception("write license_notify_state.json failed")

    def _retry_allowed(self, kind: str, now_utc: datetime) -> bool:
        retry_at = self._retry_after.get(kind)
        return retry_at is None or now_utc >= retry_at

    def _on_fail(self, kind: str, now_utc: datetime, exc: Exception) -> None:
        self._retry_after[kind] = now_utc + RETRY_DELAY
        logger.warning("飞书授权通知发送失败（%s），将在稍后重试：%s", kind, exc)

    def check_once(self, now: datetime | None = None) -> dict:
        now_utc = _normalize_now(now)
        cfg = self._load_config()
        if not cfg.get("enabled"):
            return {"ok": True, "sent": [], "message": "未启用飞书通知"}
        err = validate_config(cfg)
        if err:
            if err != self._last_config_error:
                self._last_config_error = err
                logger.info("飞书通知配置不完整，暂不发送：%s", err)
            return {"ok": False, "sent": [], "message": err}
        self._last_config_error = ""
        status = self.guard.status(now=now_utc)
        exp_raw = status.get("expires_at") or ""
        if not exp_raw:
            return {"ok": True, "sent": [], "message": "永久授权或未激活，无需到期通知"}
        if not status.get("activated") and not status.get("expired"):
            return {"ok": True, "sent": [], "message": "授权状态无效，跳过通知"}

        license_key = f"{status.get('install_code', '')}|{exp_raw}"
        state = self._load_state()
        if state.get("license_key") != license_key:
            state = {"license_key": license_key}
        sent: list[str] = []
        local_now = now_utc.astimezone()

        if status.get("expired"):
            if state.get("expired_notified") != license_key and self._retry_allowed("expired", now_utc):
                try:
                    card = build_expired_card(status, now_utc, self.guard)
                    send_card(cfg, card)
                    state["expired_notified"] = license_key
                    self._retry_after.pop("expired", None)
                    self._save_state(state)
                    sent.append("expired")
                    logger.info("已发送授权过期飞书通知：%s", license_key)
                except Exception as exc:  # noqa: BLE001
                    self._on_fail("expired", now_utc, exc)
        else:
            remaining = status.get("remaining_seconds")
            if remaining is not None and remaining < WARNING_SECONDS and local_now.hour >= 12:
                today = local_now.strftime("%Y-%m-%d")
                if state.get("warning_date") != today and self._retry_allowed("warning", now_utc):
                    try:
                        card = build_warning_card(status, now_utc)
                        send_card(cfg, card)
                        state["warning_date"] = today
                        self._retry_after.pop("warning", None)
                        self._save_state(state)
                        sent.append("warning")
                        logger.info("已发送授权到期预警飞书通知：%s date=%s", license_key, today)
                    except Exception as exc:  # noqa: BLE001
                        self._on_fail("warning", now_utc, exc)
        return {"ok": True, "sent": sent}
