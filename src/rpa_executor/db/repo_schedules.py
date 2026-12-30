"""schedules 表读写。"""

from __future__ import annotations

import json
import sqlite3

from ..util import now_iso


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["rule"] = json.loads(d.pop("rule_json") or "{}")
    d["args_override"] = json.loads(d.get("args_override") or "{}")
    d["enabled"] = bool(d.get("enabled"))
    d["flow_name"] = d.get("flow_name", "")
    return d


def list_schedules(conn: sqlite3.Connection, flow_id: int | None = None) -> list[dict]:
    sql = (
        "SELECT s.*, COALESCE(f.name, '') AS flow_name FROM schedules s "
        "LEFT JOIN flows f ON f.id = s.flow_id"
    )
    args: list = []
    if flow_id is not None:
        sql += " WHERE s.flow_id = ?"
        args.append(flow_id)
    sql += " ORDER BY s.id DESC"
    return [_row_to_dict(r) for r in conn.execute(sql, args).fetchall()]


def get_schedule(conn: sqlite3.Connection, schedule_id: int) -> dict | None:
    row = conn.execute(
        "SELECT s.*, COALESCE(f.name, '') AS flow_name FROM schedules s "
        "LEFT JOIN flows f ON f.id = s.flow_id WHERE s.id = ?",
        (schedule_id,),
    ).fetchone()
    return _row_to_dict(row) if row else None


def create_schedule(conn: sqlite3.Connection, data: dict) -> dict:
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO schedules (flow_id, name, rule_type, rule_json, args_override, enabled, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            int(data["flow_id"]),
            (data.get("name") or "").strip(),
            data["rule_type"],
            json.dumps(data.get("rule", {}), ensure_ascii=False),
            json.dumps(data.get("args_override", {}), ensure_ascii=False),
            1 if data.get("enabled", True) else 0,
            ts,
            ts,
        ),
    )
    return get_schedule(conn, cur.lastrowid)  # type: ignore[return-value]


def update_schedule(conn: sqlite3.Connection, schedule_id: int, data: dict) -> dict | None:
    fields: dict = {}
    for key in ("flow_id", "name", "rule_type", "enabled"):
        if key in data:
            fields[key] = data[key]
    if "flow_id" in fields:
        fields["flow_id"] = int(fields["flow_id"])
    if "enabled" in fields:
        fields["enabled"] = 1 if fields["enabled"] else 0
    if "rule" in data:
        fields["rule_json"] = json.dumps(data["rule"], ensure_ascii=False)
    if "args_override" in data:
        fields["args_override"] = json.dumps(data["args_override"], ensure_ascii=False)
    if not fields:
        return get_schedule(conn, schedule_id)
    sets = ", ".join(f"{k} = ?" for k in fields) + ", updated_at = ?"
    conn.execute(f"UPDATE schedules SET {sets} WHERE id = ?", list(fields.values()) + [now_iso(), schedule_id])
    return get_schedule(conn, schedule_id)


def delete_schedule(conn: sqlite3.Connection, schedule_id: int) -> bool:
    cur = conn.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
    return cur.rowcount > 0


def set_enabled(conn: sqlite3.Connection, schedule_id: int, enabled: bool) -> dict | None:
    conn.execute(
        "UPDATE schedules SET enabled = ?, updated_at = ? WHERE id = ?",
        (1 if enabled else 0, now_iso(), schedule_id),
    )
    return get_schedule(conn, schedule_id)


def mark_run(conn: sqlite3.Connection, schedule_id: int, when: str) -> None:
    conn.execute("UPDATE schedules SET last_run_at = ? WHERE id = ?", (when, schedule_id))