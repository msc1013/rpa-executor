"""数据库结构与版本迁移（基于 PRAGMA user_version）。"""

from __future__ import annotations

import sqlite3

from .connection import Database

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flows (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,
    description  TEXT NOT NULL DEFAULT '',
    python_path  TEXT NOT NULL,
    script_path  TEXT NOT NULL,
    work_dir     TEXT NOT NULL,
    args_schema  TEXT NOT NULL DEFAULT '[]',
    args_source  TEXT NOT NULL DEFAULT 'none',
    default_args TEXT NOT NULL DEFAULT '{}',
    record_video INTEGER NOT NULL DEFAULT 0,
    timeout_sec  INTEGER NOT NULL DEFAULT 0,
    enabled      INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schedules (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    flow_id       INTEGER NOT NULL REFERENCES flows(id) ON DELETE CASCADE,
    name          TEXT NOT NULL DEFAULT '',
    rule_type     TEXT NOT NULL,
    rule_json     TEXT NOT NULL,
    args_override TEXT NOT NULL DEFAULT '{}',
    enabled       INTEGER NOT NULL DEFAULT 1,
    last_run_at   TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedules_flow ON schedules(flow_id);

CREATE TABLE IF NOT EXISTS runs (
    id            TEXT PRIMARY KEY,
    flow_id       INTEGER NOT NULL,
    flow_name     TEXT NOT NULL,
    schedule_id   INTEGER,
    trigger_type  TEXT NOT NULL,
    status        TEXT NOT NULL,
    params_json   TEXT NOT NULL DEFAULT '{}',
    command_json  TEXT NOT NULL DEFAULT '[]',
    cwd           TEXT NOT NULL DEFAULT '',
    exit_code     INTEGER,
    created_at    TEXT NOT NULL,
    start_time    TEXT,
    end_time      TEXT,
    duration_ms   INTEGER,
    log_path      TEXT,
    video_path    TEXT,
    error_message TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_flow_time ON runs(flow_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status);
CREATE INDEX IF NOT EXISTS idx_runs_start ON runs(start_time);

CREATE TABLE IF NOT EXISTS activation (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    install_code  TEXT NOT NULL,
    license_code  TEXT NOT NULL,
    customer      TEXT,
    issued_at     TEXT,
    activated_at  TEXT NOT NULL
);
"""

MIGRATIONS: dict[int, str] = {1: SCHEMA_V1}


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def apply_migrations(conn: sqlite3.Connection) -> int:
    ver = schema_version(conn)
    for target in sorted(MIGRATIONS):
        if target > ver:
            conn.executescript(MIGRATIONS[target])
            conn.execute(f"PRAGMA user_version = {int(target)}")
            conn.commit()
            ver = target
    return ver


def init_db(db: Database) -> int:
    with db.tx() as conn:
        ver = apply_migrations(conn)
    from . import repo_settings

    with db.tx() as conn:
        repo_settings.init_defaults(conn)
    return ver