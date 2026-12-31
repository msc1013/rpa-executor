"""settings 表读写。值以 JSON 存储，读出时解码为 Python 类型。"""

from __future__ import annotations

import json
import sqlite3

from ..const import DEFAULT_SETTINGS


def init_defaults(conn: sqlite3.Connection) -> None:
    for key, value in DEFAULT_SETTINGS.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def get_all(conn: sqlite3.Connection) -> dict:
    result = dict(DEFAULT_SETTINGS)
    for row in conn.execute("SELECT key, value FROM settings").fetchall():
        if row["key"] in DEFAULT_SETTINGS:
            try:
                result[row["key"]] = json.loads(row["value"])
            except ValueError:
                pass
    return result


def set_many(conn: sqlite3.Connection, patch: dict) -> dict:
    """只接受已定义的 key；值按默认值类型做基础校验。"""
    for key, value in patch.items():
        if key not in DEFAULT_SETTINGS:
            continue
        default = DEFAULT_SETTINGS[key]
        if isinstance(default, bool):
            value = bool(value)
        elif isinstance(default, int):
            try:
                value = int(value)
            except (TypeError, ValueError):
                continue
        elif isinstance(default, str):
            value = "" if value is None else str(value)
        if key == "feishu_mode" and value not in ("app", "webhook"):
            value = "app"
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )
    return get_all(conn)