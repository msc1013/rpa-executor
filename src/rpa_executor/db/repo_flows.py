"""flows 表读写。"""

from __future__ import annotations

import json
import sqlite3

from ..util import now_iso

_COLUMNS = (
    "name",
    "description",
    "python_path",
    "script_path",
    "work_dir",
    "args_schema",
    "args_source",
    "default_args",
    "record_video",
    "timeout_sec",
    "enabled",
)


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["args_schema"] = json.loads(d.get("args_schema") or "[]")
    d["default_args"] = json.loads(d.get("default_args") or "{}")
    d["record_video"] = bool(d.get("record_video"))
    d["enabled"] = bool(d.get("enabled"))
    return d


def _encode(data: dict) -> dict:
    out = dict(data)
    if "args_schema" in out:
        out["args_schema"] = json.dumps(out["args_schema"], ensure_ascii=False)
    if "default_args" in out:
        out["default_args"] = json.dumps(out["default_args"], ensure_ascii=False)
    if "record_video" in out:
        out["record_video"] = 1 if out["record_video"] else 0
    if "enabled" in out:
        out["enabled"] = 1 if out["enabled"] else 0
    return out


def list_flows(conn: sqlite3.Connection, keyword: str | None = None, enabled: bool | None = None) -> list[dict]:
    sql = "SELECT * FROM flows WHERE 1=1"
    args: list = []
    if keyword:
        sql += " AND (name LIKE ? OR description LIKE ?)"
        like = f"%{keyword}%"
        args += [like, like]
    if enabled is not None:
        sql += " AND enabled = ?"
        args.append(1 if enabled else 0)
    sql += " ORDER BY id DESC"
    return [_row_to_dict(r) for r in conn.execute(sql, args).fetchall()]


def get_flow(conn: sqlite3.Connection, flow_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM flows WHERE id = ?", (flow_id,)).fetchone()
    return _row_to_dict(row) if row else None


def create_flow(conn: sqlite3.Connection, data: dict) -> dict:
    ts = now_iso()
    record = {
        "name": data.get("name", "").strip(),
        "description": data.get("description", "") or "",
        "python_path": data.get("python_path", ""),
        "script_path": data.get("script_path", ""),
        "work_dir": data.get("work_dir", ""),
        "args_schema": data.get("args_schema", []),
        "args_source": data.get("args_source", "none"),
        "default_args": data.get("default_args", {}),
        "record_video": data.get("record_video", False),
        "timeout_sec": int(data.get("timeout_sec", 0) or 0),
        "enabled": data.get("enabled", True),
    }
    encoded = _encode(record)
    cols = ", ".join(_COLUMNS + ("created_at", "updated_at"))
    marks = ", ".join(["?"] * (len(_COLUMNS) + 2))
    values = [encoded[c] for c in _COLUMNS] + [ts, ts]
    cur = conn.execute(f"INSERT INTO flows ({cols}) VALUES ({marks})", values)
    return get_flow(conn, cur.lastrowid)  # type: ignore[return-value]


def update_flow(conn: sqlite3.Connection, flow_id: int, data: dict) -> dict | None:
    allowed = {k: v for k, v in data.items() if k in _COLUMNS}
    if not allowed:
        return get_flow(conn, flow_id)
    if "name" in allowed:
        allowed["name"] = (allowed["name"] or "").strip()
    if "timeout_sec" in allowed:
        allowed["timeout_sec"] = int(allowed["timeout_sec"] or 0)
    encoded = _encode(allowed)
    sets = ", ".join(f"{k} = ?" for k in encoded) + ", updated_at = ?"
    conn.execute(f"UPDATE flows SET {sets} WHERE id = ?", list(encoded.values()) + [now_iso(), flow_id])
    return get_flow(conn, flow_id)


def delete_flow(conn: sqlite3.Connection, flow_id: int) -> bool:
    cur = conn.execute("DELETE FROM flows WHERE id = ?", (flow_id,))
    return cur.rowcount > 0


def set_enabled(conn: sqlite3.Connection, flow_id: int, enabled: bool) -> dict | None:
    conn.execute(
        "UPDATE flows SET enabled = ?, updated_at = ? WHERE id = ?",
        (1 if enabled else 0, now_iso(), flow_id),
    )
    return get_flow(conn, flow_id)