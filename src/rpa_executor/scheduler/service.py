"""定时计划调度服务：基于 APScheduler BackgroundScheduler（内存 jobstore，启动时从数据库恢复）。"""

from __future__ import annotations

import logging
from datetime import datetime

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.background import BackgroundScheduler

from ..const import TRIGGER_SCHEDULE
from ..db import repo_flows, repo_schedules
from ..events import EventBus
from ..runner.manager import RunManager
from ..util import now_iso
from .rules import TZ, build_trigger, describe_rule, normalize_rule

logger = logging.getLogger(__name__)


class ScheduleService:
    def __init__(self, db, runner: RunManager, events: EventBus, license_check=None):
        self.db = db
        self.runner = runner
        self.events = events
        self._license_check = license_check
        self._scheduler = BackgroundScheduler(
            timezone=TZ,
            job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300},
        )
        self._started = False

    def _license_active(self) -> bool:
        if self._license_check is None:
            return True
        try:
            return bool(self._license_check())
        except Exception:  # noqa: BLE001
            logger.exception("license check failed")
            return False

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._started:
            return
        self._scheduler.start()
        self._started = True
        self.reload_all()
        logger.info("schedule service started")

    def stop(self) -> None:
        if not self._started:
            return
        try:
            self._scheduler.shutdown(wait=False)
        finally:
            self._started = False
        logger.info("schedule service stopped")

    @staticmethod
    def _job_id(schedule_id: int) -> str:
        return f"schedule-{int(schedule_id)}"

    def reload_all(self) -> None:
        with self.db.read() as conn:
            schedules = repo_schedules.list_schedules(conn)
        for sched in schedules:
            self._sync_job(sched)

    def reload_schedule(self, schedule_id: int) -> None:
        with self.db.read() as conn:
            sched = repo_schedules.get_schedule(conn, int(schedule_id))
        self._remove_job(int(schedule_id))
        if sched:
            self._sync_job(sched)

    def remove_schedule(self, schedule_id: int) -> None:
        self._remove_job(int(schedule_id))

    def _remove_job(self, schedule_id: int) -> None:
        if not self._started:
            return
        try:
            self._scheduler.remove_job(self._job_id(schedule_id))
        except JobLookupError:
            pass

    def _sync_job(self, sched: dict) -> None:
        if not self._started:
            return
        sid = int(sched["id"])
        if not sched.get("enabled"):
            return
        try:
            trigger = build_trigger(sched["rule_type"], sched.get("rule") or {})
        except Exception as exc:  # noqa: BLE001
            logger.warning("schedule %s has invalid rule, skipped: %s", sid, exc)
            return
        self._scheduler.add_job(
            self._fire,
            trigger=trigger,
            args=[sid],
            id=self._job_id(sid),
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
            name=sched.get("name") or f"schedule-{sid}",
        )

    def next_run_time(self, schedule_id: int) -> str | None:
        if not self._started:
            return None
        job = self._scheduler.get_job(self._job_id(schedule_id))
        if job is None:
            return None
        nrt = getattr(job, "next_run_time", None)
        if nrt is None:
            return None
        try:
            return nrt.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:  # noqa: BLE001
            return str(nrt)

    # ---------- 触发 ----------

    def _fire(self, schedule_id: int) -> None:
        """APScheduler 到点回调：提交到 RunManager。"""
        try:
            if not self._license_active():
                logger.warning("schedule %s skipped: 软件未激活或授权已到期", schedule_id)
                return
            with self.db.read() as conn:
                sched = repo_schedules.get_schedule(conn, int(schedule_id))
                flow = repo_flows.get_flow(conn, int(sched["flow_id"])) if sched else None
            if not sched or not sched.get("enabled"):
                return
            if not flow:
                logger.warning("schedule %s skipped: flow missing", schedule_id)
                return
            if not flow.get("enabled", True):
                logger.warning("schedule %s skipped: flow disabled", schedule_id)
                return
            res = self.runner.submit(
                flow,
                trigger_type=TRIGGER_SCHEDULE,
                params_override=sched.get("args_override") or {},
                schedule_id=int(schedule_id),
            )
            if res.get("ok"):
                with self.db.tx() as conn:
                    repo_schedules.mark_run(conn, int(schedule_id), now_iso())
                logger.info("schedule %s fired -> run %s", schedule_id, res.get("run_id"))
                self.events.emit("schedule_changed", None)
            else:
                logger.warning("schedule %s skipped: %s", schedule_id, res.get("message"))
        except Exception:  # noqa: BLE001
            logger.exception("schedule fire failed: %s", schedule_id)

    def run_now(self, schedule_id: int) -> dict:
        """立即启动一次（不等待到点、不影响下次触发时间）。"""
        try:
            sid = int(schedule_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": "计划 ID 不正确"}
        if not self._license_active():
            return {"ok": False, "message": "软件未激活或授权已到期，请先重新激活"}
        with self.db.read() as conn:
            sched = repo_schedules.get_schedule(conn, sid)
            if not sched:
                return {"ok": False, "message": "定时计划不存在"}
            if not sched.get("enabled"):
                return {"ok": False, "message": "计划已停用，请先启用后再执行"}
            flow = repo_flows.get_flow(conn, int(sched["flow_id"]))
        if not flow:
            return {"ok": False, "message": "计划关联的流程不存在"}
        if not flow.get("enabled", True):
            return {"ok": False, "message": "关联流程已停用，请先启用流程"}
        res = self.runner.submit(
            flow,
            trigger_type=TRIGGER_SCHEDULE,
            params_override=sched.get("args_override") or {},
            schedule_id=sid,
        )
        if res.get("ok"):
            with self.db.tx() as conn:
                repo_schedules.mark_run(conn, sid, now_iso())
            self.events.emit("schedule_changed", None)
        return res

    # ---------- 展示增强 ----------

    def enrich(self, sched: dict) -> dict:
        out = dict(sched)
        try:
            result = normalize_rule(sched.get("rule_type", ""), sched.get("rule") or {})
            out["rule_text"] = describe_rule(sched.get("rule_type", ""), sched.get("rule") or {}) if result["ok"] else ""
        except Exception:  # noqa: BLE001
            out["rule_text"] = ""
        out["next_run_time"] = self.next_run_time(int(sched["id"])) if sched.get("enabled") else None
        return out