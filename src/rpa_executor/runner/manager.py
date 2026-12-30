"""任务运行管理器：全局队列、并发控制、每流程互斥、子进程执行、日志采集与实时推送。

状态机：queued -> running -> success / failed / timeout / cancelled / error
"""

from __future__ import annotations

import logging
import os
import queue
import secrets
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from ..const import (
    STATUS_CANCELLED,
    STATUS_ERROR,
    STATUS_FAILED,
    STATUS_QUEUED,
    STATUS_RUNNING,
    STATUS_SUCCESS,
    STATUS_TIMEOUT,
    TRIGGER_MANUAL,
)
from ..db import repo_flows, repo_runs, repo_settings
from ..events import EventBus
from ..flows.command import build_command
from ..util import now_iso
from .recorder import ScreenRecorder, cleanup_orphans
from .retention import cleanup_expired

logger = logging.getLogger(__name__)

_CREATE_NO_WINDOW = 0x08000000


def _new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


class RunManager:
    def __init__(self, db, events: EventBus, data_root: str | Path, ffmpeg_path: str | Path | None = None):
        self.db = db
        self.events = events
        self.data_root = Path(data_root)
        self.records_dir = self.data_root / "records"
        self.ffmpeg_path = Path(ffmpeg_path) if ffmpeg_path else None

        self._queue: queue.Queue[str] = queue.Queue()
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._busy_flows: dict[int, str] = {}      # flow_id -> run_id（排队或运行中）
        self._queued_ids: set[str] = set()
        self._cancelled_ids: set[str] = set()
        self._procs: dict[str, subprocess.Popen] = {}
        self._recorders: dict[str, ScreenRecorder] = {}
        self._threads: list[threading.Thread] = []
        self._dispatcher: threading.Thread | None = None

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._dispatcher and self._dispatcher.is_alive():
            return
        self._recover_startup()
        self._stop.clear()
        self._dispatcher = threading.Thread(target=self._dispatch_loop, name="rpa-dispatcher", daemon=True)
        self._dispatcher.start()
        logger.info("run manager started")

    def _recover_startup(self) -> None:
        """启动恢复：清理孤儿录屏进程、把上次异常退出的任务标记为中断、执行过期清理。"""
        try:
            cleanup_orphans(self.data_root)
        except Exception:  # noqa: BLE001
            logger.exception("cleanup orphan ffmpeg failed")
        try:
            with self.db.tx() as conn:
                cur = conn.execute(
                    "UPDATE runs SET status = ?, end_time = ?, error_message = ? "
                    "WHERE status IN (?, ?) AND id NOT LIKE 'demo-%'",
                    (STATUS_ERROR, now_iso(), "程序上次异常退出，任务被中断", STATUS_RUNNING, STATUS_QUEUED),
                )
                if cur.rowcount:
                    logger.info("recovered %s interrupted run(s)", cur.rowcount)
        except Exception:  # noqa: BLE001
            logger.exception("recover interrupted runs failed")
        try:
            cleanup_expired(self.db, self.data_root)
        except Exception:  # noqa: BLE001
            logger.exception("retention cleanup failed")

    def _record_fps(self) -> int:
        try:
            with self.db.read() as conn:
                return int(repo_settings.get_all(conn).get("record_fps", 10) or 10)
        except Exception:  # noqa: BLE001
            return 10

    def _stop_recorder(self, run_id: str) -> None:
        with self._lock:
            rec = self._recorders.pop(run_id, None)
        if rec is not None:
            try:
                rec.stop()
            except Exception:  # noqa: BLE001
                logger.exception("stop recorder failed: %s", run_id)

    def shutdown(self) -> None:
        self._stop.set()
        with self._lock:
            procs = list(self._procs.items())
        for run_id, proc in procs:
            self._cancelled_ids.add(run_id)
            self._kill_tree(proc)
        if self._dispatcher:
            self._dispatcher.join(timeout=2)
        logger.info("run manager stopped")

    # ---------- 提交/取消 ----------

    def submit(self, flow: dict, trigger_type: str = TRIGGER_MANUAL, params_override: dict | None = None,
               schedule_id: int | None = None) -> dict:
        """提交一次执行。返回 {ok, run_id} 或 {ok: False, message}。"""
        flow_id = int(flow["id"])
        try:
            argv, params = build_command(flow, params_override or {})
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}

        with self._lock:
            if flow_id in self._busy_flows:
                return {"ok": False, "message": "该流程正在执行或排队中，请等待结束"}
            run_id = _new_run_id()
            while True:
                with self.db.read() as conn:
                    exists = conn.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone()
                if not exists:
                    break
                run_id = _new_run_id()
            try:
                with self.db.tx() as conn:
                    repo_runs.create_run(
                        conn,
                        {
                            "id": run_id,
                            "flow_id": flow_id,
                            "flow_name": flow["name"],
                            "schedule_id": schedule_id,
                            "trigger_type": trigger_type,
                            "status": STATUS_QUEUED,
                            "params": params,
                            "command": argv,
                            "cwd": flow.get("work_dir", ""),
                        },
                    )
            except Exception as exc:  # noqa: BLE001
                logger.exception("create run failed")
                return {"ok": False, "message": f"创建执行记录失败：{exc}"}
            self._busy_flows[flow_id] = run_id
            self._queued_ids.add(run_id)
            self._queue.put(run_id)

        self._emit_run(run_id)
        logger.info("run queued: %s flow=%s(%s) trigger=%s", run_id, flow["name"], flow_id, trigger_type)
        return {"ok": True, "run_id": run_id}

    def cancel_run(self, run_id: str) -> dict:
        with self.db.read() as conn:
            run = repo_runs.get_run(conn, run_id)
        if not run:
            return {"ok": False, "message": "执行记录不存在"}
        status = run["status"]
        if status == STATUS_QUEUED:
            with self._lock:
                self._cancelled_ids.add(run_id)
                self._queued_ids.discard(run_id)
                self._busy_flows.pop(int(run["flow_id"]), None)
            with self.db.tx() as conn:
                repo_runs.update_run(conn, run_id, status=STATUS_CANCELLED, end_time=now_iso(), error_message="排队中被取消")
            self._emit_run(run_id)
            return {"ok": True}
        if status == STATUS_RUNNING:
            with self._lock:
                self._cancelled_ids.add(run_id)
                proc = self._procs.get(run_id)
            if proc is not None:
                self._kill_tree(proc)
                return {"ok": True}
            # 没有对应子进程（如演示数据中的运行中任务，或进程尚未登记）：直接把记录落到已取消
            with self.db.tx() as conn:
                current = repo_runs.get_run(conn, run_id)
                if current and current.get("status") == STATUS_RUNNING:
                    repo_runs.update_run(
                        conn, run_id, status=STATUS_CANCELLED, end_time=now_iso(), error_message="手动停止"
                    )
            self._emit_run(run_id)
            return {"ok": True}
        return {"ok": False, "message": "该任务已结束，无法取消"}

    # ---------- 查询日志 ----------

    def get_run_log(self, run_id: str, offset: int = 0) -> dict:
        with self.db.read() as conn:
            run = repo_runs.get_run(conn, run_id)
        if not run:
            return {"ok": False, "message": "执行记录不存在"}
        rel = run.get("log_path")
        path = self.data_root / rel if rel else self.records_dir / run_id / "run.log"
        if not path.is_file():
            return {"ok": True, "content": "", "offset": 0, "size": 0}
        try:
            offset = max(0, int(offset or 0))
            size = path.stat().st_size
            if offset > size:
                offset = 0
            with open(path, "rb") as fh:
                fh.seek(offset)
                data = fh.read()
            return {
                "ok": True,
                "content": data.decode("utf-8", errors="replace"),
                "offset": offset + len(data),
                "size": size,
            }
        except OSError as exc:
            return {"ok": False, "message": str(exc)}

    # ---------- 内部：调度 ----------

    def _concurrency(self) -> int:
        try:
            with self.db.read() as conn:
                value = int(repo_settings.get_all(conn).get("concurrency", 1) or 1)
            return max(1, min(16, value))
        except Exception:  # noqa: BLE001
            return 1

    def _alive_workers(self) -> int:
        with self._lock:
            self._threads = [t for t in self._threads if t.is_alive()]
            return len(self._threads)

    def _dispatch_loop(self) -> None:
        while not self._stop.is_set():
            try:
                run_id = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            # 等待并发槽位
            while not self._stop.is_set():
                if self._alive_workers() < self._concurrency():
                    break
                time.sleep(0.1)
            if self._stop.is_set():
                break
            with self._lock:
                if run_id in self._cancelled_ids:
                    self._cancelled_ids.discard(run_id)
                    continue
                self._queued_ids.discard(run_id)
                t = threading.Thread(target=self._execute, args=(run_id,), name=f"rpa-run-{run_id}", daemon=True)
                self._threads.append(t)
                t.start()

    # ---------- 内部：执行 ----------

    def _execute(self, run_id: str) -> None:
        proc: subprocess.Popen | None = None
        started = time.time()
        timed_out = False
        reader: threading.Thread | None = None
        flow: dict | None = None
        flow_id: int | None = None
        try:
            with self.db.read() as conn:
                run = repo_runs.get_run(conn, run_id)
            if not run:
                return
            flow_id = int(run["flow_id"])
            if run_id in self._cancelled_ids:
                return
            with self.db.read() as conn:
                flow = repo_flows.get_flow(conn, flow_id)
            if not flow:
                raise RuntimeError("流程不存在或已被删除")

            run_dir = self.records_dir / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            log_file = run_dir / "run.log"
            rel_log = f"records/{run_id}/run.log"

            # 录屏：任务开始前拉起 ffmpeg；失败不影响任务本身
            recorder = None
            video_rel = None
            rec_error = ""
            if flow.get("record_video"):
                try:
                    recorder = ScreenRecorder(run_dir / "screen.mp4", fps=self._record_fps(), ffmpeg=self.ffmpeg_path)
                    recorder.start()
                    video_rel = f"records/{run_id}/screen.mp4"
                    with self._lock:
                        self._recorders[run_id] = recorder
                except Exception as exc:  # noqa: BLE001
                    logger.warning("start recorder failed: %s", exc)
                    rec_error = f"录屏启动失败：{exc}"
                    recorder = None
                    video_rel = None

            with self.db.tx() as conn:
                repo_runs.update_run(
                    conn,
                    run_id,
                    status=STATUS_RUNNING,
                    start_time=now_iso(),
                    log_path=rel_log,
                    video_path=video_rel,
                    duration_ms=None,
                )
            self._emit_run(run_id)

            with open(log_file, "ab") as log_fh:
                if rec_error:
                    line = f"[{now_iso()}] {rec_error}"
                    log_fh.write((line + "\n").encode("utf-8"))
                    log_fh.flush()
                    self.events.emit("log_appended", {"run_id": run_id, "lines": [line]})

            argv = run["command"] or [flow["python_path"], flow["script_path"]]
            cwd = flow.get("work_dir") or None
            env = os.environ.copy()
            env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})

            with open(log_file, "ab") as log_fh:
                try:
                    proc = subprocess.Popen(
                        argv,
                        cwd=cwd,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        creationflags=_CREATE_NO_WINDOW,
                    )
                except Exception as exc:  # noqa: BLE001
                    msg = f"[{now_iso()}] 启动失败：{exc}\n"
                    log_fh.write(msg.encode("utf-8"))
                    log_fh.flush()
                    self.events.emit("log_appended", {"run_id": run_id, "lines": [msg.rstrip("\n")]})
                    with self.db.tx() as conn:
                        repo_runs.update_run(
                            conn, run_id, status=STATUS_ERROR, end_time=now_iso(),
                            duration_ms=int((time.time() - started) * 1000), error_message=str(exc),
                        )
                    self._emit_run(run_id)
                    return

                with self._lock:
                    self._procs[run_id] = proc
                    cancelled_before_start = run_id in self._cancelled_ids
                if cancelled_before_start:
                    # 取消发生在 DB 已置 running、子进程刚拉起的窗口内：立即结束它
                    self._kill_tree(proc)

                def _reader() -> None:
                    buf: list[str] = []
                    last_flush = time.time()
                    try:
                        for raw in iter(proc.stdout.readline, b""):
                            text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                            line = f"[{now_iso()}] {text}" if text else ""
                            log_fh.write((line + "\n").encode("utf-8"))
                            log_fh.flush()
                            buf.append(line)
                            now = time.time()
                            if len(buf) >= 20 or now - last_flush >= 0.15:
                                self.events.emit("log_appended", {"run_id": run_id, "lines": buf})
                                buf = []
                                last_flush = now
                    except Exception:  # noqa: BLE001
                        logger.exception("read log failed: %s", run_id)
                    if buf:
                        self.events.emit("log_appended", {"run_id": run_id, "lines": buf})

                reader = threading.Thread(target=_reader, name=f"rpa-log-{run_id}", daemon=True)
                reader.start()

                timeout_sec = int(flow.get("timeout_sec") or 0)
                try:
                    if timeout_sec > 0:
                        proc.wait(timeout=timeout_sec)
                    else:
                        proc.wait()
                except subprocess.TimeoutExpired:
                    timed_out = True
                    self._kill_tree(proc)
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                reader.join(timeout=3)
                exit_code = proc.returncode

            # 先停止录屏保证 mp4 收尾，再落终态
            self._stop_recorder(run_id)

            end = time.time()
            duration_ms = int((end - started) * 1000)
            if run_id in self._cancelled_ids:
                status = STATUS_CANCELLED
            elif timed_out:
                status = STATUS_TIMEOUT
            elif exit_code == 0:
                status = STATUS_SUCCESS
            else:
                status = STATUS_FAILED
            error_message = ""
            if status == STATUS_TIMEOUT:
                error_message = f"执行超时（超过 {int(flow.get('timeout_sec') or 0)} 秒）"
            elif status == STATUS_CANCELLED:
                error_message = "手动取消"
            with self.db.tx() as conn:
                repo_runs.update_run(
                    conn, run_id, status=status, exit_code=exit_code,
                    end_time=now_iso(), duration_ms=duration_ms, error_message=error_message,
                )
            logger.info("run finished: %s status=%s exit=%s duration=%sms", run_id, status, exit_code, duration_ms)
        except Exception as exc:  # noqa: BLE001
            logger.exception("run failed: %s", run_id)
            try:
                with self.db.tx() as conn:
                    repo_runs.update_run(
                        conn, run_id, status=STATUS_ERROR, end_time=now_iso(),
                        duration_ms=int((time.time() - started) * 1000), error_message=str(exc),
                    )
            except Exception:  # noqa: BLE001
                pass
        finally:
            self._stop_recorder(run_id)
            with self._lock:
                self._procs.pop(run_id, None)
                self._cancelled_ids.discard(run_id)
                if flow_id is not None:
                    self._busy_flows.pop(flow_id, None)
            self._emit_run(run_id)

    def _kill_tree(self, proc: subprocess.Popen) -> None:
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
                timeout=5,
            )
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass

    def _emit_run(self, run_id: str) -> None:
        try:
            with self.db.read() as conn:
                run = repo_runs.get_run(conn, run_id)
            if run:
                self.events.emit("run_updated", run)
        except Exception:  # noqa: BLE001
            logger.exception("emit run failed")

    # ---------- 测试辅助 ----------

    def is_busy(self, flow_id: int) -> bool:
        with self._lock:
            return int(flow_id) in self._busy_flows

    def wait_idle(self, timeout: float = 30.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                busy = bool(self._busy_flows)
            if not busy and self._queue.empty() and self._alive_workers() == 0:
                return True
            time.sleep(0.1)
        return False