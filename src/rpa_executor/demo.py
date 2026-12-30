"""演示数据：一键生成假的流程、定时计划、历史执行记录与日志，方便演示界面。

约定：所有演示对象都带统一前缀，清除时只删除带前缀的对象，不影响用户真实数据。
- 流程 / 计划名称前缀：``演示 · ``
- 执行记录 ID 前缀：``demo-``
- 演示脚本目录：``data/demo/``
"""

from __future__ import annotations

import json
import random
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

from .db import repo_flows, repo_schedules

DEMO_FLOW_PREFIX = "演示 · "
DEMO_SCHEDULE_PREFIX = "演示 · "
DEMO_RUN_PREFIX = "demo-"

_DEMO_SCRIPT = '''"""RPA执行器 演示脚本（仅用于演示数据，可安全删除）。"""

import argparse
import time

parser = argparse.ArgumentParser(description="RPA执行器演示脚本")
parser.add_argument("--task", default="demo", help="任务名称")
parser.add_argument("--date", default="", help="业务日期")
parser.add_argument("--month", default="", help="业务月份")
parser.add_argument("--days", type=int, default=7, help="统计天数")
parser.add_argument("--output", default="summary.xlsx", help="输出文件")
parser.add_argument("--format", default="xlsx", choices=["xlsx", "pdf"], help="导出格式")
parser.add_argument("--region", default="华南", help="区域")
parser.add_argument("--warehouse", default="华南仓", help="仓库")
parser.add_argument("--check-type", default="full", choices=["full", "quick"], help="盘点类型")
parser.add_argument("--customer", default="全部客户", help="客户")
parser.add_argument("--invoice-file", default="invoices.xlsx", help="发票文件")
parser.add_argument("--dry-run", action="store_true", help="仅演练不发送")
parser.add_argument("--ocr", action="store_true", help="启用识别")
args = parser.parse_args()
print("[demo] 任务开始")
for i in range(1, 4):
    time.sleep(0.4)
    print(f"[demo] 处理进度 {i}/3 ...")
print("[demo] 任务完成")
'''


def _arg(name, label, kind="str", default=None, flag=None, required=False, choices=None, help_text=""):
    return {
        "name": name,
        "label": label,
        "flag": flag or ("--" + name.replace("_", "-")),
        "kind": kind,
        "required": required,
        "default": default,
        "choices": choices,
        "help": help_text,
        "positional": False,
    }


def _flows() -> list[dict]:
    specs = [
        {
            "name": "财务数据汇总",
            "description": "汇总每日财务流水并生成对账报表（演示数据）",
            "args_schema": [
                _arg("date", "业务日期", "str", "", help_text="为空表示今天"),
                _arg("days", "统计天数", "int", 7),
                _arg("output", "输出文件", "str", "summary.xlsx"),
                _arg("verbose", "详细日志", "bool", False, flag="--verbose"),
            ],
            "default_args": {"date": "", "days": 7, "output": "summary.xlsx", "verbose": False},
            "record_video": True,
            "timeout_sec": 600,
            "enabled": True,
            "weight": 20,
        },
        {
            "name": "销售报表生成",
            "description": "按区域生成月度销售报表并归档（演示数据）",
            "args_schema": [
                _arg("month", "月份", "str", "2026-12", required=True, help_text="格式 YYYY-MM"),
                _arg("format", "导出格式", "choice", "xlsx", choices=["xlsx", "pdf"]),
                _arg("region", "区域", "str", "华南"),
            ],
            "default_args": {"month": "2026-12", "format": "xlsx", "region": "华南"},
            "record_video": False,
            "timeout_sec": 300,
            "enabled": True,
            "weight": 16,
        },
        {
            "name": "供应商数据同步",
            "description": "从供应商门户同步订单与库存数据（演示数据）",
            "args_schema": [],
            "default_args": {},
            "record_video": True,
            "timeout_sec": 900,
            "enabled": True,
            "weight": 16,
        },
        {
            "name": "邮件自动发送",
            "description": "批量发送对账邮件与日报附件（演示数据，默认停用）",
            "args_schema": [
                _arg("recipient", "收件人", "str", "finance@example.com", required=True),
                _arg("subject", "主题", "str", "每日对账汇总"),
                _arg("dry_run", "仅演练", "bool", True, flag="--dry-run"),
            ],
            "default_args": {"recipient": "finance@example.com", "subject": "每日对账汇总", "dry_run": True},
            "record_video": False,
            "timeout_sec": 180,
            "enabled": False,
            "weight": 8,
        },
        {
            "name": "库存盘点核对",
            "description": "核对仓库账面库存与实盘数量并输出差异表（演示数据）",
            "args_schema": [
                _arg("warehouse", "仓库", "str", "华南仓"),
                _arg("check_type", "盘点类型", "choice", "full", choices=["full", "quick"]),
            ],
            "default_args": {"warehouse": "华南仓", "check_type": "full"},
            "record_video": False,
            "timeout_sec": 420,
            "enabled": True,
            "weight": 14,
        },
        {
            "name": "客户对账单生成",
            "description": "按客户生成月度对账单并按需发送邮件（演示数据）",
            "args_schema": [
                _arg("customer", "客户", "str", "全部客户"),
                _arg("month", "月份", "str", "2026-12"),
                _arg("send_mail", "发送邮件", "bool", False, flag="--send-mail"),
            ],
            "default_args": {"customer": "全部客户", "month": "2026-12", "send_mail": False},
            "record_video": True,
            "timeout_sec": 600,
            "enabled": True,
            "weight": 14,
        },
        {
            "name": "发票信息录入",
            "description": "读取发票台账并识别关键字段写入系统（演示数据）",
            "args_schema": [
                _arg("invoice_file", "发票文件", "str", "invoices.xlsx", required=True),
                _arg("ocr", "启用识别", "bool", True, flag="--ocr"),
            ],
            "default_args": {"invoice_file": "invoices.xlsx", "ocr": True},
            "record_video": False,
            "timeout_sec": 480,
            "enabled": True,
            "weight": 12,
        },
        {
            "name": "月度经营分析",
            "description": "汇总各业务线数据生成月度经营分析报告（演示数据，默认停用）",
            "args_schema": [_arg("month", "月份", "str", "2026-12")],
            "default_args": {"month": "2026-12"},
            "record_video": False,
            "timeout_sec": 900,
            "enabled": False,
            "weight": 6,
        },
    ]
    for spec in specs:
        for i, item in enumerate(spec["args_schema"]):
            item["index"] = i
    return specs


def _schedules() -> list[dict]:
    return [
        {
            "flow": "财务数据汇总",
            "name": "每工作日早九点",
            "rule_type": "weekly",
            "rule": {"days": [1, 2, 3, 4, 5], "time": "09:00"},
            "enabled": True,
        },
        {
            "flow": "供应商数据同步",
            "name": "每30分钟同步",
            "rule_type": "interval",
            "rule": {"minutes": 30},
            "enabled": True,
        },
        {
            "flow": "销售报表生成",
            "name": "每月28号报表",
            "rule_type": "cron",
            "rule": {"expr": "0 8 28 * *"},
            "enabled": True,
        },
        {
            "flow": "库存盘点核对",
            "name": "每日下班前盘点",
            "rule_type": "daily",
            "rule": {"times": ["12:00", "17:30"]},
            "enabled": True,
        },
        {
            "flow": "客户对账单生成",
            "name": "每周一客户对账",
            "rule_type": "weekly",
            "rule": {"days": [1], "time": "10:00"},
            "enabled": True,
        },
        {
            "flow": "发票信息录入",
            "name": "每日夜间发票录入",
            "rule_type": "daily",
            "rule": {"time": "22:30"},
            "enabled": False,
        },
        {
            "flow": "邮件自动发送",
            "name": "每日早间邮件推送",
            "rule_type": "daily",
            "rule": {"time": "08:15"},
            "enabled": False,
        },
        {
            "flow": "财务数据汇总",
            "name": "每月1号月结汇总",
            "rule_type": "monthly",
            "rule": {"day": 1, "times": ["08:30"]},
            "enabled": True,
        },
        {
            "flow": "库存盘点核对",
            "name": "每月最后一天库存盘点",
            "rule_type": "monthly",
            "rule": {"day": "last", "times": ["18:00"]},
            "enabled": True,
        },
    ]


# 每天生成的已完成演示记录数量：(成功, 失败类(失败/超时/异常), 取消)
_DAY_PLANS = {
    0: (9, 3, 1),
    1: (14, 4, 1),
    2: (11, 2, 1),
    3: (16, 4, 1),
    4: (9, 2, 0),
    5: (13, 2, 1),
    6: (10, 2, 1),
}

# 演示用的“正在执行 / 排队中”任务，可在看板或流程列表里点“停止”
_ACTIVE_RUNS = [
    {"flow": "财务数据汇总", "status": "running", "trigger_type": "schedule", "minutes_ago": 4},
    {"flow": "客户对账单生成", "status": "running", "trigger_type": "manual", "minutes_ago": 7.5},
    {"flow": "销售报表生成", "status": "queued", "trigger_type": "schedule", "minutes_ago": 1.5},
    {"flow": "发票信息录入", "status": "queued", "trigger_type": "manual", "minutes_ago": 0.5},
]

_FAIL_MODES = ("failed", "timeout", "error")

_LOG_STEPS = {
    "财务数据汇总": ["连接财务系统成功", "读取近 7 日流水 1,286 条", "核对银行流水与总账", "生成财务报表并校验公式"],
    "销售报表生成": ["读取各区域销售明细", "按区域汇总月度指标", "生成销售报表并排版", "导出报表文件并归档"],
    "供应商数据同步": ["登录供应商门户", "拉取待处理订单 56 条", "同步库存与交期数据", "核对差异并更新本地台账"],
    "邮件自动发送": ["加载收件人列表", "渲染邮件正文与附件", "校验邮箱地址格式", "提交邮件发送队列"],
    "库存盘点核对": ["读取仓库账面库存", "采集实盘盘点数据", "比对账实差异并分类", "生成差异明细表"],
    "客户对账单生成": ["读取客户账单明细", "计算应收与回款金额", "生成客户对账单 PDF", "校验金额合计"],
    "发票信息录入": ["打开发票台账文件", "识别发票号码与金额", "校验税号与开票日期", "写回业务系统"],
    "月度经营分析": ["汇总各业务线指标", "计算同比与环比", "生成图表与结论", "导出月度分析报告"],
}


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _build_log(run: dict, flow: dict, params: dict) -> str:
    short = flow["name"].replace(DEMO_FLOW_PREFIX, "")
    start = run.get("start_time") or run["created_at"]
    lines = [
        f"[{start}] 启动任务：{flow['name']}",
        f"[{start}] 解释器：{run['command'][0] if run['command'] else 'python'}",
        f"[{start}] 工作目录：{run['cwd']}",
        f"[{start}] 执行参数：{json.dumps(params, ensure_ascii=False)}",
    ]
    if run["status"] == "queued":
        lines.append(f"[{start}] 任务已进入执行队列，等待空闲执行槽位")
        return "\n".join(lines) + "\n"
    steps = _LOG_STEPS.get(short, ["初始化任务环境", "读取输入数据", "处理业务逻辑", "保存处理结果"])
    for step in steps:
        lines.append(f"[{start}] {step}")
    if run["status"] == "running":
        lines.append(f"[{start}] 任务执行中，请稍候...")
        return "\n".join(lines) + "\n"
    for i in range(1, 4):
        lines.append(f"[{start}] 处理进度 {i * 25}% ...")
    end = run.get("end_time") or start
    if run["status"] == "success":
        lines.append(f"[{end}] 任务执行成功，退出码 0")
    elif run["status"] == "timeout":
        lines.append(f"[{end}] 执行超时（超过 {flow.get('timeout_sec') or 0} 秒），已终止进程")
    elif run["status"] == "error":
        lines.append(f"[{end}] 执行异常：{run.get('error_message') or '未知错误'}")
    elif run["status"] == "cancelled":
        lines.append(f"[{end}] 任务已被用户取消")
    else:
        lines.append(f"[{end}] 执行失败：{run.get('error_message') or '退出码 1'}")
    return "\n".join(lines) + "\n"


def demo_status(db, data_root: Path) -> dict:
    with db.read() as conn:
        flows = conn.execute(
            "SELECT COUNT(*) FROM flows WHERE name LIKE ?", (DEMO_FLOW_PREFIX + "%",)
        ).fetchone()[0]
        schedules = conn.execute(
            "SELECT COUNT(*) FROM schedules WHERE name LIKE ?", (DEMO_SCHEDULE_PREFIX + "%",)
        ).fetchone()[0]
        runs = conn.execute(
            "SELECT COUNT(*) FROM runs WHERE id LIKE ?", (DEMO_RUN_PREFIX + "%",)
        ).fetchone()[0]
    return {
        "ok": True,
        "has_demo": bool(flows or schedules or runs),
        "flows": flows,
        "schedules": schedules,
        "runs": runs,
    }


def clear_demo(db, scheduler, events, data_root: Path) -> dict:
    data_root = Path(data_root)
    with db.tx() as conn:
        flow_ids = [
            int(r["id"])
            for r in conn.execute(
                "SELECT id FROM flows WHERE name LIKE ?", (DEMO_FLOW_PREFIX + "%",)
            ).fetchall()
        ]
        schedule_rows = conn.execute(
            "SELECT id FROM schedules WHERE name LIKE ?", (DEMO_SCHEDULE_PREFIX + "%",)
        ).fetchall()
        schedule_ids = {int(r["id"]) for r in schedule_rows}
        if flow_ids:
            marks = ",".join("?" * len(flow_ids))
            for r in conn.execute(
                f"SELECT id FROM schedules WHERE flow_id IN ({marks})", flow_ids
            ).fetchall():
                schedule_ids.add(int(r["id"]))
            conn.execute(f"DELETE FROM schedules WHERE flow_id IN ({marks})", flow_ids)
        if schedule_ids:
            smarks = ",".join("?" * len(schedule_ids))
            conn.execute(f"DELETE FROM schedules WHERE id IN ({smarks})", list(schedule_ids))
        run_rows = conn.execute(
            "SELECT id FROM runs WHERE id LIKE ?", (DEMO_RUN_PREFIX + "%",)
        ).fetchall()
        run_ids = {str(r["id"]) for r in run_rows}
        if flow_ids:
            marks = ",".join("?" * len(flow_ids))
            for r in conn.execute(
                f"SELECT id FROM runs WHERE flow_id IN ({marks})", flow_ids
            ).fetchall():
                run_ids.add(str(r["id"]))
            conn.execute(f"DELETE FROM runs WHERE flow_id IN ({marks})", flow_ids)
        for rid in run_ids:
            conn.execute("DELETE FROM runs WHERE id = ?", (rid,))
        if flow_ids:
            marks = ",".join("?" * len(flow_ids))
            conn.execute(f"DELETE FROM flows WHERE id IN ({marks})", flow_ids)

    for sid in schedule_ids:
        try:
            scheduler.remove_schedule(sid)
        except Exception:  # noqa: BLE001
            pass
    for rid in run_ids:
        rec_dir = data_root / "records" / rid
        if rec_dir.is_dir():
            shutil.rmtree(rec_dir, ignore_errors=True)
    demo_dir = data_root / "demo"
    if demo_dir.is_dir():
        shutil.rmtree(demo_dir, ignore_errors=True)
    if schedule_ids:
        events.emit("schedule_changed", None)
    if run_ids:
        events.emit("run_updated", None)
    return {
        "ok": True,
        "deleted": {"flows": len(flow_ids), "schedules": len(schedule_ids), "runs": len(run_ids)},
    }


def load_demo(db, scheduler, events, data_root: Path) -> dict:
    data_root = Path(data_root)
    # 幂等：先清掉旧的演示数据，再按当前日期重新生成
    clear_demo(db, scheduler, events, data_root)

    demo_dir = data_root / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    script_path = demo_dir / "demo_task.py"
    script_path.write_text(_DEMO_SCRIPT, encoding="utf-8")

    python_path = sys.executable if not getattr(sys, "frozen", False) else "python"
    flow_specs = _flows()
    created_flows: list[dict] = []
    with db.tx() as conn:
        for spec in flow_specs:
            flow = repo_flows.create_flow(
                conn,
                {
                    "name": DEMO_FLOW_PREFIX + spec["name"],
                    "description": spec["description"],
                    "python_path": python_path,
                    "script_path": str(script_path),
                    "work_dir": str(demo_dir),
                    "args_schema": spec["args_schema"],
                    "args_source": "manual",
                    "default_args": spec["default_args"],
                    "record_video": spec["record_video"],
                    "timeout_sec": spec["timeout_sec"],
                    "enabled": spec["enabled"],
                },
            )
            flow["_weight"] = spec["weight"]
            flow["_short_name"] = spec["name"]
            flow["_default_args"] = spec["default_args"]
            created_flows.append(flow)

        by_name = {f["_short_name"]: f for f in created_flows}
        created_schedules: list[dict] = []
        for sspec in _schedules():
            flow = by_name[sspec["flow"]]
            sched = repo_schedules.create_schedule(
                conn,
                {
                    "flow_id": flow["id"],
                    "name": DEMO_SCHEDULE_PREFIX + sspec["name"],
                    "rule_type": sspec["rule_type"],
                    "rule": sspec["rule"],
                    "args_override": {},
                    "enabled": sspec["enabled"],
                },
            )
            created_schedules.append(sched)

        rng = random.Random(20261229)
        now = datetime.now().replace(microsecond=0)
        sequence = 0
        created_runs: list[dict] = []
        weighted = []
        for f in created_flows:
            weighted.extend([f] * int(f["_weight"]))
        enabled_flows = [f for f in created_flows if f["enabled"]]
        schedules_by_flow: dict[int, list[dict]] = {}
        for sched in created_schedules:
            if sched.get("enabled"):
                schedules_by_flow.setdefault(int(sched["flow_id"]), []).append(sched)

        def build_command(flow):
            command = [flow["python_path"], flow["script_path"]]
            params = flow["_default_args"]
            if params:
                for k, v in params.items():
                    if isinstance(v, bool):
                        if v:
                            command.append("--" + k.replace("_", "-"))
                    elif v not in ("", None):
                        command.extend(["--" + k.replace("_", "-"), str(v)])
            return command

        def insert_run(run):
            conn.execute(
                "INSERT INTO runs (id, flow_id, flow_name, schedule_id, trigger_type, status, params_json, command_json, "
                "cwd, exit_code, created_at, start_time, end_time, duration_ms, log_path, video_path, error_message) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run["id"], run["flow_id"], run["flow_name"], run["schedule_id"], run["trigger_type"],
                    run["status"], json.dumps(run["params"], ensure_ascii=False),
                    json.dumps(run["command"], ensure_ascii=False), run["cwd"], run["exit_code"],
                    run["created_at"], run["start_time"], run["end_time"], run["duration_ms"],
                    run["log_path"], run["video_path"], run["error_message"],
                ),
            )
            created_runs.append(run)

        for day_offset in range(6, -1, -1):
            day = (now - timedelta(days=day_offset)).date()
            succ_n, fail_n, cancel_n = _DAY_PLANS.get(day_offset, (8, 2, 1))
            statuses = (
                ["success"] * succ_n
                + [_FAIL_MODES[i % len(_FAIL_MODES)] for i in range(fail_n)]
                + ["cancelled"] * cancel_n
            )
            rng.shuffle(statuses)
            count = len(statuses)
            if day_offset == 0:
                # 今天的时间不能晚于当前时间
                day_start = now.replace(hour=0, minute=0, second=0)
                max_back = max(0, min(int((now - day_start).total_seconds() // 60), 600))
                offsets = [rng.randint(0, max_back) for _ in range(count)]
                times = sorted(now - timedelta(minutes=m) for m in offsets)
            else:
                base = datetime(day.year, day.month, day.day)
                minutes = sorted(rng.randint(8 * 60, 20 * 60) for _ in range(count))
                times = [base + timedelta(minutes=m) for m in minutes]

            for occur_at, status in zip(times, statuses):
                sequence += 1
                if status == "cancelled":
                    flow = rng.choice(created_flows)
                    trigger = "manual"
                elif rng.random() < 0.62:
                    flow = rng.choice(enabled_flows)
                    trigger = "schedule"
                else:
                    flow = rng.choice(weighted)
                    trigger = rng.choice(["manual", "manual", "manual", "rerun"])
                schedule_id = None
                if trigger == "schedule":
                    cands = schedules_by_flow.get(int(flow["id"]), [])
                    if cands:
                        schedule_id = int(rng.choice(cands)["id"])
                run_id = f"{DEMO_RUN_PREFIX}{day.strftime('%Y%m%d')}-{sequence:03d}"
                params = dict(flow["_default_args"])
                if "date" in params and day_offset == 0:
                    params["date"] = day.strftime("%Y-%m-%d")
                if "month" in params:
                    params["month"] = day.strftime("%Y-%m")
                if status == "timeout":
                    duration_ms = int((flow.get("timeout_sec") or 300) * 1000)
                elif status == "success":
                    duration_ms = rng.randint(4, 95) * 1000 + rng.randint(0, 999)
                elif status == "cancelled":
                    duration_ms = rng.randint(3, 40) * 1000
                elif status == "error":
                    duration_ms = rng.randint(1, 5) * 1000
                else:
                    duration_ms = rng.randint(2, 20) * 1000
                start_dt = occur_at
                end_dt = occur_at + timedelta(milliseconds=duration_ms)
                if end_dt > now:
                    end_dt = now
                exit_code = 0 if status == "success" else (None if status in ("timeout", "cancelled") else 1)
                error_message = {
                    "failed": "子进程退出码 1，业务校验未通过",
                    "timeout": f"执行超过 {flow.get('timeout_sec') or 300} 秒，已终止",
                    "error": "启动子进程失败：找不到指定解释器",
                    "cancelled": None,
                    "success": None,
                }[status]
                insert_run(
                    {
                        "id": run_id,
                        "flow_id": int(flow["id"]),
                        "flow_name": flow["name"],
                        "schedule_id": schedule_id,
                        "trigger_type": trigger,
                        "status": status,
                        "params": params,
                        "command": build_command(flow),
                        "cwd": flow["work_dir"],
                        "exit_code": exit_code,
                        "created_at": _fmt(start_dt),
                        "start_time": _fmt(start_dt),
                        "end_time": _fmt(end_dt),
                        "duration_ms": int((end_dt - start_dt).total_seconds() * 1000),
                        "log_path": f"records/{run_id}/run.log",
                        "video_path": None,
                        "error_message": error_message,
                    }
                )

        # 正在执行 / 排队中的演示任务（可在界面点停止）
        for idx, spec in enumerate(_ACTIVE_RUNS, start=1):
            flow = by_name[spec["flow"]]
            created_dt = now - timedelta(minutes=spec["minutes_ago"])
            run_id = f"{DEMO_RUN_PREFIX}active-{idx:02d}"
            params = dict(flow["_default_args"])
            is_running = spec["status"] == "running"
            schedule_id = None
            if spec["trigger_type"] == "schedule":
                cands = schedules_by_flow.get(int(flow["id"]), [])
                if cands:
                    schedule_id = int(cands[0]["id"])
            insert_run(
                {
                    "id": run_id,
                    "flow_id": int(flow["id"]),
                    "flow_name": flow["name"],
                    "schedule_id": schedule_id,
                    "trigger_type": spec["trigger_type"],
                    "status": spec["status"],
                    "params": params,
                    "command": build_command(flow),
                    "cwd": flow["work_dir"],
                    "exit_code": None,
                    "created_at": _fmt(created_dt),
                    "start_time": _fmt(created_dt) if is_running else None,
                    "end_time": None,
                    "duration_ms": None,
                    "log_path": f"records/{run_id}/run.log",
                    "video_path": None,
                    "error_message": "等待执行" if not is_running else None,
                }
            )

        # 给定时计划写上次触发时间，让列表更真实
        for sched in created_schedules:
            last = now - timedelta(hours=rng.randint(1, 20))
            conn.execute("UPDATE schedules SET last_run_at = ? WHERE id = ?", (_fmt(last), sched["id"]))

    # 写日志文件
    flow_map = {int(f["id"]): f for f in created_flows}
    records_dir = data_root / "records"
    for run in created_runs:
        rec_dir = records_dir / run["id"]
        rec_dir.mkdir(parents=True, exist_ok=True)
        log_text = _build_log(run, flow_map[run["flow_id"]], run["params"])
        (rec_dir / "run.log").write_text(log_text, encoding="utf-8")

    # 同步调度器（启用的演示计划会进入 upcoming）
    for sched in created_schedules:
        try:
            scheduler.reload_schedule(int(sched["id"]))
        except Exception:  # noqa: BLE001
            pass
    events.emit("schedule_changed", None)
    events.emit("run_updated", None)
    return {
        "ok": True,
        "message": "演示数据已生成",
        "counts": {
            "flows": len(created_flows),
            "schedules": len(created_schedules),
            "runs": len(created_runs),
            "running": sum(1 for r in created_runs if r["status"] == "running"),
            "queued": sum(1 for r in created_runs if r["status"] == "queued"),
        },
    }