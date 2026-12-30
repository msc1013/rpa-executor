"""第 4 步测试：录屏命令/真实录屏、媒体服务 Range、保留清理、启动恢复、看板数据。"""

from __future__ import annotations

import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from rpa_executor.api import Api
from rpa_executor.db import Database, init_db, repo_flows, repo_runs, repo_settings
from rpa_executor.license import LicenseGuard
from rpa_executor.media_server import MediaServer
from rpa_executor.runner.manager import RunManager
from rpa_executor.runner.recorder import ScreenRecorder, build_record_command, cleanup_orphans
from rpa_executor.runner.retention import cleanup_expired
from rpa_executor.scheduler.service import ScheduleService

ROOT = Path(__file__).resolve().parents[1]
FFMPEG = ROOT / "tools" / "ffmpeg.exe"
PYTHON = sys.executable
from helpers import PUB_KEY, issue_license  # noqa: E402


class FakeEvents:
    def __init__(self):
        self.events = []

    def emit(self, event, data=None):
        self.events.append((event, data))


def write_script(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def test_build_record_command_and_missing_ffmpeg(tmp_path):
    cmd = build_record_command("C:/x/tools/ffmpeg.exe", tmp_path / "screen.mp4", 15)
    assert cmd[0] == "C:/x/tools/ffmpeg.exe"
    assert cmd[cmd.index("-f") + 1] == "gdigrab"
    assert cmd[cmd.index("-framerate") + 1] == "15"
    assert cmd[cmd.index("-i") + 1] == "desktop"
    assert cmd[cmd.index("-c:v") + 1] == "libx264"
    assert cmd[-1].endswith("screen.mp4")
    assert build_record_command("f", "o", 0)[build_record_command("f", "o", 0).index("-framerate") + 1] == "1"
    assert build_record_command("f", "o", 999)[build_record_command("f", "o", 999).index("-framerate") + 1] == "30"
    with pytest.raises(RuntimeError, match="ffmpeg"):
        ScreenRecorder(tmp_path / "screen.mp4", ffmpeg=tmp_path / "missing.exe").start()


@pytest.mark.skipif(not FFMPEG.is_file(), reason="tools/ffmpeg.exe 不存在")
def test_real_recorder_start_stop(tmp_path):
    rec = ScreenRecorder(tmp_path / "screen.mp4", fps=5, ffmpeg=FFMPEG)
    rec.start()
    time.sleep(1.6)
    assert rec.is_running()
    rec.stop()
    out = tmp_path / "screen.mp4"
    assert out.is_file() and out.stat().st_size > 0
    assert not (tmp_path / "ffmpeg.pid").exists()


def make_env(tmp_path, ffmpeg=None):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    guard = LicenseGuard(tmp_path, PUB_KEY)
    guard.activate(issue_license(guard.install_code)["license_code"])
    events = FakeEvents()
    runner = RunManager(db, events, tmp_path, ffmpeg_path=ffmpeg)
    runner.start()
    scheduler = ScheduleService(db, runner, events)
    scheduler.start()
    media = MediaServer(tmp_path)
    api = Api(db, guard, events, tmp_path, runner, scheduler, media)
    return db, events, runner, scheduler, media, api


def stop_env(runner, scheduler, media):
    media.stop()
    scheduler.stop()
    runner.shutdown()


def make_flow(db, tmp_path, script, name="测试流程", record_video=False):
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
                "record_video": record_video,
                "timeout_sec": 0,
            },
        )


@pytest.mark.skipif(not FFMPEG.is_file(), reason="tools/ffmpeg.exe 不存在")
def test_run_with_recording_and_media_server(tmp_path):
    db, events, runner, scheduler, media, api = make_env(tmp_path, ffmpeg=FFMPEG)
    try:
        script = write_script(tmp_path, "work.py", "import time\nprint('working', flush=True)\ntime.sleep(1.2)\nprint('done')\n")
        flow = make_flow(db, tmp_path, script, name="录屏流程", record_video=True)
        res = api.run_flow_now(flow["id"], {})
        assert res["ok"] and runner.wait_idle(20)
        run = api.get_run(res["run_id"])["run"]
        assert run["status"] == "success"
        assert run["video_path"] == f"records/{res['run_id']}/screen.mp4"
        video_file = tmp_path / run["video_path"]
        assert video_file.is_file() and video_file.stat().st_size > 0

        url_res = api.get_run_video_url(res["run_id"])
        assert url_res["ok"] is True and url_res["url"].startswith("http://127.0.0.1:")
        assert str(tmp_path.as_posix()) not in url_res["url"]

        # 整文件请求
        with urllib.request.urlopen(url_res["url"], timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("Accept-Ranges") == "bytes"
            data = resp.read()
        assert data == video_file.read_bytes()

        # Range 请求
        req = urllib.request.Request(url_res["url"], headers={"Range": "bytes=0-99"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 206
            assert resp.headers.get("Content-Range", "").startswith("bytes 0-99/")
            assert len(resp.read()) == min(100, video_file.stat().st_size)

        # 错误令牌 / 不存在 run
        bad_url = url_res["url"].replace(media.token, "0" * len(media.token))
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(bad_url, timeout=5)
        assert ei.value.code == 404

        # 没有录屏的记录
        no_video = api.get_run_video_url("not-exist-run")
        assert no_video["ok"] is False
    finally:
        stop_env(runner, scheduler, media)


def test_run_without_ffmpeg_graceful(tmp_path):
    script = write_script(tmp_path, "work.py", "print('ok')\n")
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    events = FakeEvents()
    runner = RunManager(db, events, tmp_path, ffmpeg_path=tmp_path / "missing_ffmpeg.exe")
    runner.start()
    try:
        flow = make_flow(db, tmp_path, script, name="缺ffmpeg流程", record_video=True)
        res = runner.submit(flow)
        assert res["ok"] and runner.wait_idle(15)
        with db.read() as conn:
            run = repo_runs.get_run(conn, res["run_id"])
        assert run["status"] == "success"
        assert run["video_path"] is None
        log = runner.get_run_log(res["run_id"])["content"]
        assert "录屏启动失败" in log
    finally:
        runner.shutdown()


def test_retention_cleanup(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    with db.tx() as conn:
        repo_settings.set_many(conn, {"log_retention_days": 30, "video_retention_days": 14})
        flow = repo_flows.create_flow(
            conn,
            {"name": "f", "python_path": PYTHON, "script_path": "x.py", "work_dir": str(tmp_path)},
        )
        old_id = "20200101-000000-aaaaaa"
        new_id = "20991231-000000-bbbbbb"
        old_ts = "2020-01-01 00:00:00"
        new_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for rid, ts in ((old_id, old_ts), (new_id, new_ts)):
            (tmp_path / "records" / rid).mkdir(parents=True)
            (tmp_path / "records" / rid / "run.log").write_text("log", encoding="utf-8")
            (tmp_path / "records" / rid / "screen.mp4").write_bytes(b"video")
            (tmp_path / "records" / rid / "ffmpeg.log").write_text("err", encoding="utf-8")
            repo_runs.create_run(
                conn,
                {"id": rid, "flow_id": flow["id"], "flow_name": "f", "trigger_type": "manual",
                 "status": "success", "created_at": ts},
            )
            repo_runs.update_run(
                conn, rid, log_path=f"records/{rid}/run.log", video_path=f"records/{rid}/screen.mp4"
            )
    res = cleanup_expired(db, tmp_path)
    assert res["removed_logs"] == 1 and res["removed_videos"] == 1
    assert not (tmp_path / "records" / old_id / "run.log").exists()
    assert not (tmp_path / "records" / old_id / "screen.mp4").exists()
    assert not (tmp_path / "records" / old_id / "ffmpeg.log").exists()
    assert (tmp_path / "records" / new_id / "run.log").exists()
    assert (tmp_path / "records" / new_id / "screen.mp4").exists()
    with db.read() as conn:
        old = repo_runs.get_run(conn, old_id)
        new = repo_runs.get_run(conn, new_id)
    assert old["log_path"] is None and old["video_path"] is None
    assert new["log_path"] and new["video_path"]


def test_startup_recovery_and_orphan_pid_cleanup(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    with db.tx() as conn:
        flow = repo_flows.create_flow(
            conn,
            {"name": "f", "python_path": PYTHON, "script_path": "x.py", "work_dir": str(tmp_path)},
        )
        for rid, st in (("run-running-1", "running"), ("run-queued-1", "queued"), ("run-ok-1", "success")):
            repo_runs.create_run(
                conn,
                {"id": rid, "flow_id": flow["id"], "flow_name": "f", "trigger_type": "manual", "status": st},
            )
    orphan_dir = tmp_path / "records" / "old-run" / "ffmpeg.pid"
    orphan_dir.parent.mkdir(parents=True)
    orphan_dir.write_text("999999", encoding="utf-8")
    assert cleanup_orphans(tmp_path) == 0
    assert not orphan_dir.exists()
    # 再次放入，交给 start 的恢复流程清理
    orphan_dir.write_text("999999", encoding="utf-8")

    events = FakeEvents()
    manager = RunManager(db, events, tmp_path)
    manager.start()
    try:
        assert not orphan_dir.exists()
        with db.read() as conn:
            running = repo_runs.get_run(conn, "run-running-1")
            queued = repo_runs.get_run(conn, "run-queued-1")
            ok = repo_runs.get_run(conn, "run-ok-1")
        assert running["status"] == "error" and "中断" in running["error_message"]
        assert queued["status"] == "error"
        assert ok["status"] == "success"
    finally:
        manager.shutdown()


def test_dashboard_and_video_url(tmp_path):
    db, events, runner, scheduler, media, api = make_env(tmp_path)
    try:
        ok_script = write_script(tmp_path, "ok.py", "print('ok')\n")
        bad_script = write_script(tmp_path, "bad.py", "import sys\nsys.exit(1)\n")
        f1 = make_flow(db, tmp_path, ok_script, name="流程A")
        f2 = make_flow(db, tmp_path, bad_script, name="流程B")

        r1 = api.run_flow_now(f1["id"], {})
        assert r1["ok"] and runner.wait_idle(15)
        r2 = api.run_flow_now(f2["id"], {})
        assert r2["ok"] and runner.wait_idle(15)
        sch = api.save_schedule({"flow_id": f1["id"], "name": "每日计划", "rule_type": "daily", "rule": {"time": "23:59"}})
        assert sch["ok"]
        r3 = api.run_schedule_now(sch["schedule"]["id"])
        assert r3["ok"] and runner.wait_idle(15)

        dash = api.get_dashboard()
        assert dash["ok"] is True
        k = dash["kpis"]
        assert k["flow_total"] == 2 and k["flow_enabled"] == 2
        assert k["today_runs"] == 3 and k["today_success"] == 2 and k["today_failed"] == 1
        assert k["today_manual"] == 2 and k["today_schedule"] == 1
        assert k["running"] == 0 and k["queued"] == 0
        assert k["success_rate_7d"] == pytest.approx(66.7, abs=0.1)
        assert len(dash["trend"]) == 7
        today_bucket = dash["trend"][-1]
        assert today_bucket["success"] == 2 and today_bucket["failed"] == 1
        assert len(dash["flow_top"]) == 2
        top = dash["flow_top"][0]
        assert top["name"] in ("流程A", "流程B") and top["total"] == 2
        assert len(dash["upcoming"]) == 1 and dash["upcoming"][0]["name"] == "每日计划"
        assert dash["upcoming"][0]["next_run_time"]
        assert len(dash["recent"]) == 3
        assert dash["recent"][0]["status"] == "success"
        assert dash["running"] == []

        # 没有录屏的 run 返回明确提示
        nv = api.get_run_video_url(r1["run_id"])
        assert nv["ok"] is False and "录屏" in nv["message"]
    finally:
        stop_env(runner, scheduler, media)