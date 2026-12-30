"""runs 表读写。"""

from __future__ import annotations

import json
import sqlite3

from ..util import now_iso


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["params"] = json.loads(d.pop("params_json") or "{}")
    d["command"] = json.loads(d.pop("command_json") or "[]")
    return d


def create_run(conn: sqlite3.Connection, data: dict) -> dict:
    conn.execute(
        "INSERT INTO runs (id, flow_id, flow_name, schedule_id, trigger_type, status, params_json, command_json, cwd, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            data["id"],
            int(data["flow_id"]),
            data.get("flow_name", ""),
            data.get("schedule_id"),
            data.get("trigger_type", "manual"),
            data.get("status", "queued"),
            json.dumps(data.get("params", {}), ensure_ascii=False),
            json.dumps(data.get("command", []), ensure_ascii=False),
            data.get("cwd", ""),
            data.get("created_at") or now_iso(),
        ),
    )
    return get_run(conn, data["id"])  # type: ignore[return-value]


def update_run(conn: sqlite3.Connection, run_id: str, **fields) -> dict | None:
    if not fields:
        return get_run(conn, run_id)
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE runs SET {sets} WHERE id = ?", list(fields.values()) + [run_id])
    return get_run(conn, run_id)


def get_run(conn: sqlite3.Connection, run_id: str) -> dict | None:
    row = conn.execute(
        "SELECT r.*, COALESCE(s.name, '') AS schedule_name FROM runs r "
        "LEFT JOIN schedules s ON s.id = r.schedule_id WHERE r.id = ?",
        (run_id,),
    ).fetchone()
    return _row_to_dict(row) if row else None


def list_runs(
    conn: sqlite3.Connection,
    flow_id: int | None = None,
    schedule_id: int | None = None,
    statuses: list[str] | None = None,
    trigger_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    base = "FROM runs r LEFT JOIN schedules s ON s.id = r.schedule_id"
    where = " WHERE 1=1"
    args: list = []
    if flow_id is not None:
        where += " AND r.flow_id = ?"
        args.append(flow_id)
    if schedule_id is not None:
        where += " AND r.schedule_id = ?"
        args.append(schedule_id)
    if statuses:
        where += " AND r.status IN (%s)" % ",".join("?" * len(statuses))
        args.extend(statuses)
    if trigger_type:
        where += " AND r.trigger_type = ?"
        args.append(trigger_type)
    if date_from:
        where += " AND r.created_at >= ?"
        args.append(date_from)
    if date_to:
        where += " AND r.created_at <= ?"
        args.append(date_to + " 23:59:59" if len(date_to) == 10 else date_to)
    total = conn.execute(f"SELECT COUNT(*) {base}{where}", args).fetchone()[0]
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    rows = conn.execute(
        f"SELECT r.*, COALESCE(s.name, '') AS schedule_name {base}{where} "
        "ORDER BY r.created_at DESC, r.rowid DESC LIMIT ? OFFSET ?",
        args + [page_size, (page - 1) * page_size],
    ).fetchall()
    return {"items": [_row_to_dict(r) for r in rows], "total": total, "page": page, "page_size": page_size}