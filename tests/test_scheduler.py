"""第 3 步测试：定时规则、下次时间预览、调度服务触发/立即启动一次、执行记录筛选。"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from rpa_executor.api import Api
from rpa_executor.db import Database, init_db, repo_flows
from rpa_executor.license import LicenseGuard
from rpa_executor.runner.manager import RunManager
from rpa_executor.scheduler.rules import (
    TZ,
    build_trigger,
    describe_rule,
    normalize_rule,
    preview_next_times,
)
from rpa_executor.scheduler.service import ScheduleService

ROOT = Path(__file__).resolve().parents[1]
from helpers import PUB_KEY, issue_license  # noqa: E402

PYTHON = sys.executable


class FakeEvents:
    def __init__(self):
        self.events = []

    def emit(self, event, data=None):
        self.events.append((event, data))


def write_script(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def test_rules_validate_and_describe():
    assert normalize_rule("daily", {"time": "9:30"})["ok"]
    assert normalize_rule("daily", {"time": "9:30"})["rule"] == {"time": "09:30"}
    assert describe_rule("daily", {"time": "09:30"}) == "每天 09:30"
    assert normalize_rule("daily", {"time": "25:00"})["ok"] is False
    assert normalize_rule("daily", {"time": "abc"})["ok"] is False

    wk = normalize_rule("weekly", {"days": [5, 1, 2, 3, 4], "time": "09:00"})
    assert wk["ok"] and wk["rule"]["days"] == [1, 2, 3, 4, 5]
    assert describe_rule("weekly", {"days": [1, 2, 3, 4, 5], "time": "09:00"}) == "每周一至周五 09:00"
    assert describe_rule("weekly", {"days": [6, 7], "time": "10:00"}) == "每周六、周日 10:00"
    assert describe_rule("weekly", {"days": [1, 3, 5], "time": "10:00"}) == "每周一、三、五 10:00"
    assert normalize_rule("weekly", {"days": [], "time": "10:00"})["ok"] is False
    assert normalize_rule("weekly", {"days": [0, 8], "time": "10:00"})["ok"] is False

    assert normalize_rule("interval", {"minutes": 30})["rule"] == {"minutes": 30}
    assert describe_rule("interval", {"minutes": 30}) == "每隔 30 分钟"
    assert describe_rule("interval", {"hours": 2}) == "每隔 2 小时"
    assert normalize_rule("interval", {"minutes": 0})["ok"] is False
    assert normalize_rule("interval", {})["ok"] is False

    assert normalize_rule("cron", {"expr": "*/10 * * * *"})["ok"]
    assert describe_rule("cron", {"expr": "*/10 * * * *"}) == "Cron */10 * * * *"
    assert normalize_rule("cron", {"expr": "bad expr"})["ok"] is False
    assert normalize_rule("hourly", {"time": "09:00"})["ok"] is False
    assert build_trigger("daily", {"time": "09:30"}) is not None


def test_preview_next_times():
    now = datetime(2026, 12, 29, 8, 0, 5, tzinfo=TZ)  # 周二
    r = preview_next_times("daily", {"time": "09:30"}, count=3, now=now)
    assert r["ok"] and r["next_times"] == [
        "2026-12-29 09:30:00",
        "2026-12-30 09:30:00",
        "2026-12-31 09:30:00",
    ]
    r = preview_next_times("weekly", {"days": [1, 2, 3, 4, 5], "time": "09:00"}, count=2, now=now)
    assert r["next_times"][0] == "2026-12-29 09:00:00"
    r = preview_next_times("interval", {"minutes": 30}, count=3, now=now)
    assert r["next_times"] == [
        "2026-12-29 08:30:05",
        "2026-12-29 09:00:05",
        "2026-12-29 09:30:05",
    ]
    r = preview_next_times("cron", {"expr": "*/10 * * * *"}, count=2, now=now)
    assert r["next_times"][0] == "2026-12-29 08:10:00"
    bad = preview_next_times("daily", {"time": "xx"})
    assert bad["ok"] is False and bad["errors"] and bad["next_times"] == []


def make_env(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    guard = LicenseGuard(tmp_path, PUB_KEY)
    guard.activate(issue_license(guard.install_code)["license_code"])
    events = FakeEvents()
    runner = RunManager(db, events, tmp_path)
    runner.start()
    scheduler = ScheduleService(db, runner, events)
    scheduler.start()
    api = Api(db, guard, events, tmp_path, runner, scheduler)
    return db, events, runner, scheduler, api


def make_flow(db, tmp_path, script, name="定时测试流程"):
    with db.tx() as conn:
        return repo_flows.create_flow(
            conn,
            {
                "name": name,
                "python_path": PYTHON,
                "script_path": str(script),
                "work_dir": str(tmp_path),
                "args_schema": [],
                "default_args": {},
                "timeout_sec": 0,
            },
        )


def stop_env(runner, scheduler):
    scheduler.stop()
    runner.shutdown()


def test_schedule_crud_and_validation(tmp_path):
    db, events, runner, scheduler, api = make_env(tmp_path)
    try:
        script = write_script(tmp_path, "tick.py", "print('tick')\n")
        flow = make_flow(db, tmp_path, script)
        fid = flow["id"]

        # 校验失败
        r = api.save_schedule({"flow_id": fid, "name": "", "rule_type": "daily", "rule": {"time": "09:00"}})
        assert r["ok"] is False and "计划名称" in r["message"]
        r = api.save_schedule({"flow_id": 99999, "name": "x", "rule_type": "daily", "rule": {"time": "09:00"}})
        assert r["ok"] is False and "流程" in r["message"]
        r = api.save_schedule({"flow_id": fid, "name": "x", "rule_type": "cron", "rule": {"expr": "bad"}})
        assert r["ok"] is False and "Cron" in r["message"]

        # 创建
        res = api.save_schedule({
            "flow_id": fid, "name": "每工作日早九点", "rule_type": "weekly",
            "rule": {"days": [1, 2, 3, 4, 5], "time": "09:00"}, "args_override": {},
        })
        assert res["ok"] is True, res
        sched = res["schedule"]
        sid = sched["id"]
        assert sched["rule_text"] == "每周一至周五 09:00"
        assert sched["next_run_time"] is not None
        assert sched["flow_name"] == "定时测试流程"

        listing = api.list_schedules()
        assert listing["ok"] and len(listing["schedules"]) == 1
        assert listing["schedules"][0]["next_run_time"] is not None

        # 预览
        prev = api.preview_schedule("weekly", {"days": [1, 2, 3, 4, 5], "time": "09:00"})
        assert prev["ok"] and len(prev["next_times"]) == 3

        # 更新规则
        upd = api.save_schedule({"id": sid, "flow_id": fid, "name": "每30分钟", "rule_type": "interval",
                                 "rule": {"minutes": 30}})
        assert upd["ok"] and upd["schedule"]["rule_text"] == "每隔 30 分钟"

        # 停用 / 启用
        off = api.toggle_schedule(sid, False)
        assert off["ok"] and off["schedule"]["enabled"] is False and off["schedule"]["next_run_time"] is None
        r = api.run_schedule_now(sid)
        assert r["ok"] is False and "停用" in r["message"]
        on = api.toggle_schedule(sid, True)
        assert on["ok"] and on["schedule"]["next_run_time"] is not None

        # 删除
        assert api.delete_schedule(sid)["ok"] is True
        assert api.list_schedules()["schedules"] == []
        assert api.delete_schedule(sid)["ok"] is False
        assert any(e == "schedule_changed" for e, _ in events.events)
    finally:
        stop_env(runner, scheduler)


def test_run_schedule_now_and_interval_fire(tmp_path):
    db, events, runner, scheduler, api = make_env(tmp_path)
    try:
        script = write_script(tmp_path, "tick.py", "import time\nprint('tick')\ntime.sleep(0.1)\n")
        flow = make_flow(db, tmp_path, script)
        fid = flow["id"]

        # 1) 立即启动一次
        res = api.save_schedule({"flow_id": fid, "name": "手动触发计划", "rule_type": "daily",
                                 "rule": {"time": "23:59"}})
        sid = res["schedule"]["id"]
        nxt_before = res["schedule"]["next_run_time"]
        fired = api.run_schedule_now(sid)
        assert fired["ok"] is True, fired
        assert runner.wait_idle(15)
        run = api.get_run(fired["run_id"])["run"]
        assert run["status"] == "success"
        assert run["trigger_type"] == "schedule"
        assert run["schedule_id"] == sid
        sched = api.list_schedules()["schedules"][0]
        assert sched["last_run_at"] is not None
        assert sched["next_run_time"] == nxt_before  # 立即一次不影响下次触发时间

        # 2) 间隔 1 秒自动触发
        res2 = api.save_schedule({"flow_id": fid, "name": "每秒触发", "rule_type": "interval",
                                  "rule": {"seconds": 1}})
        sid2 = res2["schedule"]["id"]
        deadline = time.time() + 8
        triggered = False
        while time.time() < deadline:
            with db.read() as conn:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE schedule_id = ? AND trigger_type = 'schedule'", (sid2,)
                ).fetchall()
            if rows:
                triggered = True
                break
            time.sleep(0.2)
        assert triggered, "间隔 1 秒的计划应在数秒内自动触发一次"
        # 关掉，等待现有任务结束
        api.toggle_schedule(sid2, False)
        assert api.toggle_schedule(sid, False)["ok"]
        assert runner.wait_idle(20)
        with db.read() as conn:
            st = conn.execute("SELECT status FROM runs WHERE id = ?", (rows[0]["id"],)).fetchone()["status"]
        assert st in ("success", "queued", "running")
    finally:
        stop_env(runner, scheduler)


def test_list_runs_filters(tmp_path):
    db, events, runner, scheduler, api = make_env(tmp_path)
    try:
        ok_script = write_script(tmp_path, "ok.py", "print('ok')\n")
        bad_script = write_script(tmp_path, "bad.py", "import sys\nsys.exit(2)\n")
        f1 = make_flow(db, tmp_path, ok_script, name="成功流程")
        f2 = make_flow(db, tmp_path, bad_script, name="失败流程")

        r1 = api.run_flow_now(f1["id"], {})
        assert r1["ok"] and runner.wait_idle(15)
        r2 = api.run_flow_now(f2["id"], {})
        assert r2["ok"] and runner.wait_idle(15)

        res = api.save_schedule({"flow_id": f1["id"], "name": "计划A", "rule_type": "daily", "rule": {"time": "23:59"}})
        r3 = api.run_schedule_now(res["schedule"]["id"])
        assert r3["ok"] and runner.wait_idle(15)

        today = datetime.now().strftime("%Y-%m-%d")
        all_runs = api.list_runs({"page": 1, "page_size": 20})
        assert all_runs["ok"] and all_runs["total"] == 3
        assert all_runs["items"][0]["created_at"] >= all_runs["items"][-1]["created_at"]

        by_flow = api.list_runs({"flow_id": f1["id"]})
        assert by_flow["total"] == 2
        by_status = api.list_runs({"statuses": ["failed"]})
        assert by_status["total"] == 1 and by_status["items"][0]["flow_name"] == "失败流程"
        by_trigger = api.list_runs({"trigger_type": "schedule"})
        assert by_trigger["total"] == 1 and by_trigger["items"][0]["schedule_id"] == res["schedule"]["id"]
        by_date = api.list_runs({"date_from": today, "date_to": today})
        assert by_date["total"] == 3
        none_day = api.list_runs({"date_from": "2000-01-01", "date_to": "2000-01-02"})
        assert none_day["total"] == 0
        page2 = api.list_runs({"page": 2, "page_size": 2})
        assert len(page2["items"]) == 1 and page2["page"] == 2
    finally:
        stop_env(runner, scheduler)