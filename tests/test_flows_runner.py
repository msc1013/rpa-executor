"""第 2 步测试：参数识别、命令拼装、校验、RunManager 执行/取消/超时/互斥、流程 API。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from rpa_executor.api import Api
from rpa_executor.db import Database, init_db, repo_flows
from rpa_executor.events import EventBus
from rpa_executor.flows.command import build_command
from rpa_executor.flows.introspect import extract_ast_args, introspect, parse_help_text
from rpa_executor.flows.validate import validate_flow_payload
from rpa_executor.license import LicenseGuard
from rpa_executor.runner.manager import RunManager

ROOT = Path(__file__).resolve().parents[1]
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


SAMPLE_ARGS_SCRIPT = '''
import argparse, sys, time

parser = argparse.ArgumentParser(description="示例脚本")
parser.add_argument("--date", default="今天", help="要处理的日期")
parser.add_argument("--days", type=int, default=7, help="统计天数")
parser.add_argument("--output", required=True, help="输出文件路径")
parser.add_argument("--verbose", action="store_true", help="输出详细日志")
parser.add_argument("--mode", choices=["fast", "slow"], default="fast", help="模式")
parser.add_argument("target", help="目标名称")
args = parser.parse_args()
print("date=", args.date)
print("days=", args.days)
print("output=", args.output)
print("verbose=", args.verbose)
print("mode=", args.mode)
print("target=", args.target)
'''


def test_introspect_ast(tmp_path):
    script = write_script(tmp_path, "sample.py", SAMPLE_ARGS_SCRIPT)
    res = introspect(PYTHON, str(script), str(tmp_path))
    assert res["ok"] is True
    assert res["args_source"] == "ast"
    args = {a["name"]: a for a in res["args_schema"]}
    assert args["date"]["flag"] == "--date" and args["date"]["kind"] == "str"
    assert args["date"]["default"] == "今天"
    assert args["days"]["kind"] == "int" and args["days"]["default"] == 7
    assert args["output"]["required"] is True
    assert args["verbose"]["kind"] == "bool" and args["verbose"]["default"] is False
    assert args["mode"]["kind"] == "choice" and args["mode"]["choices"] == ["fast", "slow"]
    assert args["target"]["positional"] is True
    assert [a["index"] for a in res["args_schema"]] == [0, 1, 2, 3, 4, 5]


def test_introspect_help_fallback(tmp_path):
    script = write_script(
        tmp_path,
        "dyn.py",
        '''
import argparse
p = argparse.ArgumentParser()
name = "--dynamic"
p.add_argument(name, help="动态添加的参数")
p.add_argument(name + "-num", type=int, default=3, help="数字")
p.parse_args()
''',
    )
    res = introspect(PYTHON, str(script), str(tmp_path))
    assert res["ok"] is True
    assert res["args_source"] == "help"
    args = {a["name"]: a for a in res["args_schema"]}
    assert "dynamic" in args
    assert args["dynamic"]["flag"] == "--dynamic"
    assert "dynamic_num" in args or "dynamic-num" in "".join(args.keys()).replace("_", "-")


def test_parse_help_text():
    text = """
usage: tool.py [-h] [--date DATE] [--count N] [--verbose]

options:
  -h, --help     show this help message and exit
  --date DATE    要处理的日期 (default: today)
  --count N      数量 (default: 5)
  --verbose      输出详细日志
  --mode {a,b}   模式选择
"""
    args = {a["name"]: a for a in parse_help_text(text)}
    assert args["date"]["kind"] == "str" and args["date"]["default"] == "today"
    assert args["count"]["kind"] == "int"
    assert args["verbose"]["kind"] == "str"
    assert args["mode"]["kind"] == "choice" and args["mode"]["choices"] == ["a", "b"]


def test_extract_ast_no_args():
    assert extract_ast_args("print('hello')\n") == []
    assert extract_ast_args("def broken(:\n") == []


def test_build_command_and_required(tmp_path):
    flow = {
        "python_path": PYTHON,
        "script_path": str(tmp_path / "x.py"),
        "args_schema": [
            {"name": "date", "flag": "--date", "kind": "str", "required": False, "default": "今天", "index": 0},
            {"name": "days", "flag": "--days", "kind": "int", "required": False, "default": 7, "index": 1},
            {"name": "output", "flag": "--output", "kind": "str", "required": True, "default": None, "index": 2},
            {"name": "verbose", "flag": "--verbose", "kind": "bool", "required": False, "default": False, "index": 3},
            {"name": "mode", "flag": "--mode", "kind": "choice", "required": False, "default": "fast",
             "choices": ["fast", "slow"], "index": 4},
            {"name": "target", "flag": "", "kind": "str", "required": False, "default": "t1", "positional": True, "index": 0},
        ],
        "default_args": {},
    }
    argv, params = build_command(flow, {"output": "out.xlsx", "verbose": True, "days": "3"})
    assert argv[:2] == [PYTHON, flow["script_path"]]
    assert "--date" in argv and argv[argv.index("--date") + 1] == "今天"
    assert argv[argv.index("--days") + 1] == "3"
    assert argv[argv.index("--output") + 1] == "out.xlsx"
    assert "--verbose" in argv
    assert argv[-1] == "t1"
    assert params["days"] == 3 and params["verbose"] is True

    with pytest.raises(ValueError, match="必填"):
        build_command(flow, {})
    with pytest.raises(ValueError, match="整数"):
        build_command(flow, {"output": "a", "days": "abc"})
    with pytest.raises(ValueError, match="只能取"):
        build_command(flow, {"output": "a", "mode": "bad"})


def test_validate_payload(tmp_path):
    script = write_script(tmp_path, "a.py", "print(1)\n")
    good = {
        "name": "测试流程",
        "python_path": PYTHON,
        "script_path": str(script),
        "work_dir": str(tmp_path),
        "args_schema": [],
    }
    assert validate_flow_payload(good)["ok"] is True
    bad = dict(good, name="", python_path=str(tmp_path / "no.exe"), script_path=str(tmp_path / "no.py"),
               work_dir=str(tmp_path / "nodir"))
    res = validate_flow_payload(bad)
    assert res["ok"] is False and len(res["errors"]) >= 3


def make_env(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    events = FakeEvents()
    manager = RunManager(db, events, tmp_path)
    manager.start()
    return db, events, manager


def make_flow(db, tmp_path, script, name="测试流程", timeout_sec=0, args_schema=None, default_args=None):
    with db.tx() as conn:
        flow = repo_flows.create_flow(
            conn,
            {
                "name": name,
                "python_path": PYTHON,
                "script_path": str(script),
                "work_dir": str(tmp_path),
                "args_schema": args_schema or [],
                "default_args": default_args or {},
                "timeout_sec": timeout_sec,
            },
        )
    return flow


def save_flow_via_api(api, tmp_path, script, **extra):
    payload = {
        "name": "示例流程",
        "description": "测试用",
        "python_path": PYTHON,
        "script_path": str(script),
        "work_dir": str(tmp_path),
        "args_schema": [],
        "args_source": "ast",
        "default_args": {},
        "record_video": False,
        "timeout_sec": 0,
        "enabled": True,
    }
    payload.update(extra)
    res = api.save_flow(payload)
    assert res["ok"] is True, res
    return res["flow"]


def test_runner_success_and_log(tmp_path):
    script = write_script(
        tmp_path,
        "ok.py",
        """
import argparse, sys, time
p = argparse.ArgumentParser()
p.add_argument("--name", default="world")
a = p.parse_args()
print("hello", a.name)
print("中文输出 OK")
sys.stdout.flush()
time.sleep(0.2)
print("done")
""",
    )
    db, events, manager = make_env(tmp_path)
    try:
        flow = make_flow(
            db, tmp_path, script, name="ok",
            args_schema=[{"name": "name", "flag": "--name", "kind": "str", "default": "world", "index": 0}],
        )
        res = manager.submit(flow, params_override={"name": "RPA"})
        assert res["ok"] is True
        run_id = res["run_id"]
        assert manager.is_busy(flow["id"])
        assert manager.wait_idle(15)
        with db.read() as conn:
            run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        assert run["status"] == "success" and run["exit_code"] == 0
        assert run["duration_ms"] >= 150
        assert run["start_time"] and run["end_time"]
        log = manager.get_run_log(run_id)
        assert "hello RPA" in log["content"] and "中文输出 OK" in log["content"] and "done" in log["content"]
        # 增量读取
        part = manager.get_run_log(run_id, log["offset"])
        assert part["content"] == ""
        types = [e for e, _ in events.events]
        assert types.count("run_updated") >= 2
        assert any(e == "log_appended" and d["run_id"] == run_id for e, d in events.events)
    finally:
        manager.shutdown()


def test_runner_failed(tmp_path):
    script = write_script(tmp_path, "fail.py", "import sys\nprint('oops')\nsys.exit(3)\n")
    db, _, manager = make_env(tmp_path)
    try:
        flow = make_flow(db, tmp_path, script, name="fail")
        res = manager.submit(flow)
        assert manager.wait_idle(15)
        with db.read() as conn:
            run = conn.execute("SELECT * FROM runs WHERE id = ?", (res["run_id"],)).fetchone()
        assert run["status"] == "failed" and run["exit_code"] == 3
    finally:
        manager.shutdown()


def test_runner_cancel_and_mutex(tmp_path):
    script = write_script(tmp_path, "sleep.py", "import time\nprint('start', flush=True)\ntime.sleep(30)\nprint('end')\n")
    db, _, manager = make_env(tmp_path)
    try:
        flow = make_flow(db, tmp_path, script, name="sleep")
        res = manager.submit(flow)
        run_id = res["run_id"]
        # 同一流程互斥
        second = manager.submit(flow)
        assert second["ok"] is False and "正在执行" in second["message"]
        # 等进入 running
        deadline = time.time() + 10
        while time.time() < deadline:
            with db.read() as conn:
                st = conn.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()["status"]
            if st == "running":
                break
            time.sleep(0.1)
        assert st == "running"
        assert manager.cancel_run(run_id)["ok"] is True
        assert manager.wait_idle(15)
        with db.read() as conn:
            run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        assert run["status"] == "cancelled"
        assert not manager.is_busy(flow["id"])
    finally:
        manager.shutdown()


def test_runner_timeout(tmp_path):
    script = write_script(tmp_path, "slow.py", "import time\nprint('begin')\ntime.sleep(20)\n")
    db, _, manager = make_env(tmp_path)
    try:
        flow = make_flow(db, tmp_path, script, name="slow", timeout_sec=1)
        res = manager.submit(flow)
        assert manager.wait_idle(20)
        with db.read() as conn:
            run = conn.execute("SELECT * FROM runs WHERE id = ?", (res["run_id"],)).fetchone()
        assert run["status"] == "timeout"
        assert "超时" in run["error_message"]
    finally:
        manager.shutdown()


def test_flow_api_crud_and_run(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    guard = LicenseGuard(tmp_path, PUB_KEY)
    guard.activate(issue_license(guard.install_code)["license_code"])
    events = FakeEvents()
    manager = RunManager(db, events, tmp_path)
    manager.start()
    api = Api(db, guard, events, tmp_path, manager)
    try:
        script = write_script(tmp_path, "echo.py", SAMPLE_ARGS_SCRIPT)
        intro = api.introspect_script(PYTHON, str(script), str(tmp_path))
        assert intro["ok"] and intro["args_source"] == "ast"

        flow = save_flow_via_api(
            api, tmp_path, script,
            name="参数流程",
            args_schema=intro["args_schema"],
            args_source="ast",
            default_args={"output": "out.txt", "target": "demo"},
        )
        fid = flow["id"]
        assert flow["args_schema"] and len(flow["args_schema"]) == 6
        assert flow["default_args"] == {"output": "out.txt", "target": "demo"}

        # 重名
        dup_name = api.save_flow({**{k: flow[k] for k in ("python_path", "script_path", "work_dir")},
                                  "name": "参数流程", "args_schema": []})
        assert dup_name["ok"] is False and "已存在" in dup_name["message"]

        # 列表与最近执行
        listing = api.list_flows(keyword="参数")
        assert listing["ok"] and len(listing["flows"]) == 1 and listing["flows"][0]["last_run"] is None

        # 手动执行（缺必填 output 若未给）
        bad = api.run_flow_now(fid, {})
        # default_args 有 output，所以应成功
        assert bad["ok"] is True
        run_id = bad["run_id"]
        assert manager.wait_idle(15)
        run = api.get_run(run_id)["run"]
        assert run["status"] == "success"
        log = api.get_run_log(run_id)["content"]
        assert "date= 今天" in log and "days= 7" in log and "output= out.txt" in log and "target= demo" in log
        assert "--verbose" not in (run["command"] or [])

        # 立即执行时覆盖参数：verbose=True
        res2 = api.run_flow_now(fid, {"verbose": True, "days": 2})
        assert res2["ok"] and manager.wait_idle(15)
        run2 = api.get_run(res2["run_id"])["run"]
        assert run2["status"] == "success"
        log2 = api.get_run_log(res2["run_id"])["content"]
        assert "verbose= True" in log2 and "days= 2" in log2

        listing = api.list_flows()
        assert listing["flows"][0]["last_run"]["status"] == "success"

        # 复制、启停、删除
        dup = api.duplicate_flow(fid)
        assert dup["ok"] and dup["flow"]["name"] == "参数流程 - 副本"
        assert api.toggle_flow(fid, False)["flow"]["enabled"] is False
        disabled = api.run_flow_now(fid, {})
        assert disabled["ok"] is False and "停用" in disabled["message"]
        assert api.delete_flow(dup["flow"]["id"])["ok"] is True
        assert api.delete_flow(fid)["ok"] is True
        assert api.list_flows()["flows"] == []
    finally:
        manager.shutdown()