"""定时规则：校验、规范化、中文描述、转 APScheduler Trigger、下次运行时间预览。"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from ..const import (
    RULE_CRON,
    RULE_DAILY,
    RULE_INTERVAL,
    RULE_MONTHLY,
    RULE_TYPES,
    RULE_WEEKLY,
)

TZ = ZoneInfo("Asia/Shanghai")

_WEEKDAY_NAMES = {1: "mon", 2: "tue", 3: "wed", 4: "thu", 5: "fri", 6: "sat", 7: "sun"}
_WEEKDAY_CN = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "日"}
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _parse_time(value) -> tuple[str | None, str | None]:
    """返回 (HH:MM, error)。"""
    text = str(value or "").strip()
    m = _TIME_RE.match(text)
    if not m:
        return None, "时间格式应为 HH:MM（如 09:30）"
    return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}", None


def _parse_times(rule: dict) -> tuple[list[str], bool, list[str]]:
    """解析单时间（兼容旧格式 time）或多时间（times 数组）。

    返回 (排序去重后的 HH:MM 列表, 是否使用单时间旧格式, 错误列表)。
    """
    errors: list[str] = []
    if "times" in rule and rule.get("times") is not None:
        raw = rule.get("times")
        if not isinstance(raw, (list, tuple)):
            return [], False, ["执行时间格式不正确"]
        prefer_single = False
        values = list(raw)
    else:
        raw_time = rule.get("time")
        prefer_single = True
        values = [raw_time] if raw_time not in (None, "") else []
    parsed: list[str] = []
    for value in values:
        hm, err = _parse_time(value)
        if err:
            errors.append(err)
            continue
        if hm not in parsed:
            parsed.append(hm)
    if not parsed and not errors:
        errors.append("请至少设置一个执行时间")
    parsed.sort()
    return parsed, prefer_single, errors


def _time_fields(times: list[str], prefer_single: bool) -> dict:
    """单时间且来自旧格式 time 时保持 {"time": "HH:MM"}，否则用 {"times": [...]}。"""
    if prefer_single and len(times) == 1:
        return {"time": times[0]}
    return {"times": times}


def _rule_times(r: dict) -> list[str]:
    if isinstance(r.get("times"), list) and r["times"]:
        return list(r["times"])
    if r.get("time"):
        return [r["time"]]
    return []


def _parse_month_day(value) -> tuple[int | str | None, str | None]:
    if value in ("last", "LAST", "L"):
        return "last", None
    if value in (0, "0"):
        return "last", None
    try:
        day = int(value)
    except (TypeError, ValueError):
        return None, "每月日期应为 1-31 或最后一天"
    if not 1 <= day <= 31:
        return None, "每月日期应为 1-31 或最后一天"
    return day, None


def normalize_rule(rule_type: str, rule: dict | None) -> dict:
    """校验并规范化规则。返回 {ok, errors, rule_type, rule}。"""
    errors: list[str] = []
    rule = rule if isinstance(rule, dict) else {}
    norm: dict = {}

    if rule_type not in RULE_TYPES:
        return {"ok": False, "errors": ["定时规则类型不正确"], "rule_type": rule_type, "rule": {}}

    if rule_type == RULE_DAILY:
        times, prefer_single, time_errors = _parse_times(rule)
        errors.extend(time_errors)
        if not errors:
            norm = _time_fields(times, prefer_single)

    elif rule_type == RULE_WEEKLY:
        days_raw = rule.get("days") or []
        days: list[int] = []
        try:
            days = sorted({int(d) for d in days_raw if 1 <= int(d) <= 7})
        except (TypeError, ValueError):
            errors.append("星期取值应为 1-7 的整数（1=周一）")
        if not days and not errors:
            errors.append("请至少选择一天")
        times, prefer_single, time_errors = _parse_times(rule)
        errors.extend(time_errors)
        if not errors:
            norm = {"days": days, **_time_fields(times, prefer_single)}

    elif rule_type == RULE_MONTHLY:
        day, day_err = _parse_month_day(rule.get("day"))
        if day_err:
            errors.append(day_err)
        times, prefer_single, time_errors = _parse_times(rule)
        errors.extend(time_errors)
        if not errors:
            norm = {"day": day, **_time_fields(times, prefer_single)}

    elif rule_type == RULE_INTERVAL:
        found = False
        for key in ("seconds", "minutes", "hours"):
            if key in rule and rule[key] not in (None, ""):
                found = True
                try:
                    value = int(rule[key])
                except (TypeError, ValueError):
                    errors.append("间隔必须为正整数")
                    break
                if value <= 0:
                    errors.append("间隔必须大于 0")
                    break
                norm = {key: value}
                break
        if not found and not errors:
            errors.append("请填写间隔时间")

    elif rule_type == RULE_CRON:
        expr = str(rule.get("expr") or "").strip()
        if len(expr.split()) != 5:
            errors.append("Cron 表达式应为 5 段：分 时 日 月 周（如 */10 * * * *）")
        else:
            try:
                CronTrigger.from_crontab(expr, timezone=TZ)
                norm = {"expr": expr}
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Cron 表达式不正确：{exc}")

    return {"ok": not errors, "errors": errors, "rule_type": rule_type, "rule": norm}


def describe_rule(rule_type: str, rule: dict | None) -> str:
    """规则的中文描述；规则非法时返回空串。"""
    result = normalize_rule(rule_type, rule)
    if not result["ok"]:
        return ""
    r = result["rule"]
    times_text = "、".join(_rule_times(r))
    if rule_type == RULE_DAILY:
        return f"每天 {times_text}"
    if rule_type == RULE_WEEKLY:
        days = r["days"]
        if days == [1, 2, 3, 4, 5]:
            prefix = "每周一至周五"
        elif days == [1, 2, 3, 4, 5, 6, 7]:
            prefix = "每天"
        elif days == [6, 7]:
            prefix = "每周六、周日"
        else:
            prefix = "每周" + "、".join(_WEEKDAY_CN[d] for d in days)
        return f"{prefix} {times_text}"
    if rule_type == RULE_MONTHLY:
        day = r["day"]
        prefix = "每月最后一天" if day == "last" else f"每月 {day} 日"
        return f"{prefix} {times_text}"
    if rule_type == RULE_INTERVAL:
        if "seconds" in r:
            return f"每隔 {r['seconds']} 秒"
        if "minutes" in r:
            return f"每隔 {r['minutes']} 分钟"
        return f"每隔 {r['hours']} 小时"
    if rule_type == RULE_CRON:
        return f"Cron {r['expr']}"
    return ""


def _build_cron(times: list[str], **kwargs):
    """按一个或多个 HH:MM 构造 CronTrigger；多个时间用 OrTrigger 组合。"""
    triggers = []
    for hm in times:
        hour, minute = [int(x) for x in hm.split(":")]
        triggers.append(CronTrigger(hour=hour, minute=minute, timezone=TZ, **kwargs))
    if len(triggers) == 1:
        return triggers[0]
    return OrTrigger(triggers)


def build_trigger(rule_type: str, rule: dict):
    """按规则构造 APScheduler Trigger（规则非法时抛 ValueError）。"""
    result = normalize_rule(rule_type, rule)
    if not result["ok"]:
        raise ValueError("；".join(result["errors"]))
    r = result["rule"]
    times = _rule_times(r)
    if rule_type == RULE_DAILY:
        return _build_cron(times)
    if rule_type == RULE_WEEKLY:
        dow = ",".join(_WEEKDAY_NAMES[d] for d in r["days"])
        return _build_cron(times, day_of_week=dow)
    if rule_type == RULE_MONTHLY:
        day = r["day"]
        return _build_cron(times, day=day if day == "last" else str(day))
    if rule_type == RULE_INTERVAL:
        kwargs = {k: r[k] for k in ("seconds", "minutes", "hours") if k in r}
        return IntervalTrigger(timezone=TZ, **kwargs)
    if rule_type == RULE_CRON:
        return CronTrigger.from_crontab(r["expr"], timezone=TZ)
    raise ValueError("不支持的规则类型")


def preview_next_times(rule_type: str, rule: dict, count: int = 3, now: datetime | None = None) -> dict:
    """计算未来 count 次运行时间。返回 {ok, next_times, rule_text, errors}。"""
    result = normalize_rule(rule_type, rule)
    if not result["ok"]:
        return {"ok": False, "errors": result["errors"], "next_times": [], "rule_text": ""}
    try:
        trigger = build_trigger(rule_type, result["rule"])
    except ValueError as exc:
        return {"ok": False, "errors": [str(exc)], "next_times": [], "rule_text": ""}
    from datetime import timedelta

    now = now or datetime.now(TZ)
    times: list[str] = []
    # 间隔触发器直接按 now + N*间隔 预算，避免依赖 Trigger 内部 start_date
    if rule_type == RULE_INTERVAL:
        r = result["rule"]
        delta = timedelta(
            seconds=r.get("seconds", 0), minutes=r.get("minutes", 0), hours=r.get("hours", 0)
        )
        for i in range(1, max(1, min(20, int(count))) + 1):
            times.append((now + delta * i).astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S"))
        return {"ok": True, "errors": [], "next_times": times,
                "rule_text": describe_rule(rule_type, result["rule"])}
    prev = None
    for _ in range(max(1, min(20, int(count)))):
        base_now = now if prev is None else prev + timedelta(microseconds=1)
        nxt = trigger.get_next_fire_time(prev, base_now)
        if nxt is None:
            break
        times.append(nxt.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S"))
        prev = nxt
    return {
        "ok": True,
        "errors": [],
        "next_times": times,
        "rule_text": describe_rule(rule_type, result["rule"]),
    }