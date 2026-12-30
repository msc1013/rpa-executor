"""第 1 步骨架测试：DB 迁移/默认设置、安装码、激活验签、Api.activate、repo CRUD。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from rpa_executor.api import Api
from rpa_executor.const import DEFAULT_SETTINGS
from rpa_executor.db import Database, init_db
from rpa_executor.db import repo_flows, repo_runs, repo_schedules, repo_settings
from rpa_executor.events import EventBus
from rpa_executor.license import LicenseError, LicenseGuard
from rpa_executor.license.install_code import normalize_install_code
from rpa_executor.license.verify import b64u_decode, b64u_encode
from rpa_executor import util

ROOT = Path(__file__).resolve().parents[1]
from helpers import PUB_KEY, issue_license  # noqa: E402


def test_db_migrations_and_settings(tmp_path):
    db = Database(tmp_path / "rpa.db")
    assert init_db(db) == 1
    with db.read() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        s = repo_settings.get_all(conn)
    for key, value in DEFAULT_SETTINGS.items():
        assert s[key] == value
    with db.tx() as conn:
        updated = repo_settings.set_many(conn, {"concurrency": 3, "close_to_tray": False, "unknown_key": 1})
    assert updated["concurrency"] == 3
    assert updated["close_to_tray"] is False
    assert "unknown_key" not in updated


def test_install_code_and_persistence(tmp_path):
    g1 = LicenseGuard(tmp_path, PUB_KEY)
    assert normalize_install_code(g1.install_code) == g1.install_code
    assert len(g1.install_code) == 23
    g2 = LicenseGuard(tmp_path, PUB_KEY)
    assert g2.install_code == g1.install_code
    other = LicenseGuard(tmp_path / "other", PUB_KEY)
    assert other.install_code != g1.install_code


def test_activation_flow_and_tamper(tmp_path):
    guard = LicenseGuard(tmp_path, PUB_KEY)
    assert guard.status()["activated"] is False

    with pytest.raises(LicenseError):
        guard.activate("not-a-code")
    with pytest.raises(LicenseError):
        guard.activate("RPA1.abc.def")

    issued = issue_license(guard.install_code, customer="测试客户")
    # 其他安装码的激活码不能用
    other_code = issue_license("RPA-AAAA-BBBB-CCCC-DDDD", customer="别人")["license_code"]
    with pytest.raises(LicenseError):
        guard.activate(other_code)

    # 篡改签名
    prefix, payload_b64, sig_b64 = issued["license_code"].split(".")
    sig = bytearray(b64u_decode(sig_b64))
    sig[0] ^= 0xFF
    tampered = f"{prefix}.{payload_b64}.{b64u_encode(bytes(sig))}"
    with pytest.raises(LicenseError):
        guard.activate(tampered)

    st = guard.activate(issued["license_code"])
    assert st["activated"] is True
    assert st["customer"] == "测试客户"
    assert guard.license_path.exists()

    # 重启后仍有效
    assert LicenseGuard(tmp_path, PUB_KEY).status()["activated"] is True


def test_api_activate_writes_db(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    guard = LicenseGuard(tmp_path, PUB_KEY)
    api = Api(db, guard, EventBus(), tmp_path)

    boot = api.get_bootstrap()
    assert boot["app_name"] == "RPA执行器"
    assert boot["status"]["activated"] is False
    assert "settings" not in boot

    # 未激活时业务 API 全部拦截
    blocked = api.list_flows()
    assert blocked["ok"] is False and blocked.get("code") == "NOT_ACTIVATED"
    assert api.get_dashboard()["code"] == "NOT_ACTIVATED"
    assert api.get_activation_info()["install_code"] == guard.install_code

    bad = api.activate("bad-code")
    assert bad["ok"] is False and bad["message"]

    code = issue_license(guard.install_code, customer="某公司")["license_code"]
    res = api.activate(code)
    assert res["ok"] is True
    assert res["status"]["activated"] is True
    boot2 = api.get_bootstrap()
    assert boot2["status"]["activated"] is True
    assert "settings" in boot2 and "enums" in boot2
    assert api.list_flows()["ok"] is True

    with db.read() as conn:
        row = conn.execute("SELECT * FROM activation WHERE id = 1").fetchone()
    assert row["install_code"] == guard.install_code
    assert row["customer"] == "某公司"


def test_flows_schedules_runs_crud(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    with db.tx() as conn:
        flow = repo_flows.create_flow(
            conn,
            {
                "name": "财务数据汇总",
                "description": "每日汇总",
                "python_path": r"C:\Python311\python.exe",
                "script_path": r"D:\scripts\run_finance.py",
                "work_dir": r"D:\scripts",
                "args_schema": [{"name": "date", "flag": "--date", "kind": "str"}],
                "default_args": {"date": "2026-12-29"},
                "record_video": True,
            },
        )
        assert flow["id"] > 0
        assert flow["args_schema"][0]["flag"] == "--date"
        assert flow["record_video"] is True

        updated = repo_flows.set_enabled(conn, flow["id"], False)
        assert updated["enabled"] is False
        assert repo_flows.list_flows(conn, keyword="财务")[0]["id"] == flow["id"]

        sched = repo_schedules.create_schedule(
            conn,
            {
                "flow_id": flow["id"],
                "name": "每工作日早九点",
                "rule_type": "weekly",
                "rule": {"days": [1, 2, 3, 4, 5], "time": "09:00"},
            },
        )
        assert sched["rule"]["time"] == "09:00"
        assert sched["flow_name"] == "财务数据汇总"
        repo_schedules.mark_run(conn, sched["id"], "2026-12-29 09:00:00")
        assert repo_schedules.get_schedule(conn, sched["id"])["last_run_at"] == "2026-12-29 09:00:00"

        run = repo_runs.create_run(
            conn,
            {
                "id": "20261229-093000-abc123",
                "flow_id": flow["id"],
                "flow_name": flow["name"],
                "schedule_id": sched["id"],
                "trigger_type": "schedule",
                "status": "queued",
                "params": {"date": "2026-12-29"},
                "cwd": flow["work_dir"],
            },
        )
        assert run["status"] == "queued"
        repo_runs.update_run(conn, run["id"], status="success", exit_code=0, duration_ms=42300)
        listing = repo_runs.list_runs(conn, flow_id=flow["id"], statuses=["success"])
        assert listing["total"] == 1
        assert listing["items"][0]["duration_ms"] == 42300


def test_util_atomic_json(tmp_path):
    p = tmp_path / "a.json"
    util.atomic_write_json(p, {"k": "值"})
    assert util.read_json(p) == {"k": "值"}
    assert list(tmp_path.iterdir()) == [p]