"""过期数据清理：按 settings 中的 日志保留天数 / 录屏保留天数 删除超期文件并清空对应路径。"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

from ..db import repo_runs, repo_settings

logger = logging.getLogger(__name__)


def _cutoff(days: int, now: datetime) -> str:
    return (now - timedelta(days=int(days))).strftime("%Y-%m-%d %H:%M:%S")


def cleanup_expired(db, data_root: str | Path, now: datetime | None = None) -> dict:
    data_root = Path(data_root)
    now = now or datetime.now()
    with db.read() as conn:
        settings = repo_settings.get_all(conn)
        rows = conn.execute(
            "SELECT id, created_at, log_path, video_path FROM runs WHERE log_path IS NOT NULL OR video_path IS NOT NULL"
        ).fetchall()

    log_days = int(settings.get("log_retention_days", 30) or 0)
    video_days = int(settings.get("video_retention_days", 14) or 0)
    log_cutoff = _cutoff(log_days, now) if log_days > 0 else None
    video_cutoff = _cutoff(video_days, now) if video_days > 0 else None

    removed_logs = 0
    removed_videos = 0
    updates: list[tuple[str, dict]] = []

    for row in rows:
        rid = row["id"]
        created = row["created_at"] or ""
        changed: dict = {}
        rel_log = row["log_path"]
        rel_video = row["video_path"]
        if rel_log and log_cutoff and created < log_cutoff:
            p = data_root / rel_log
            if p.is_file():
                try:
                    p.unlink()
                    removed_logs += 1
                except OSError:
                    logger.exception("delete log failed: %s", p)
            changed["log_path"] = None
        if rel_video and video_cutoff and created < video_cutoff:
            p = data_root / rel_video
            if p.is_file():
                try:
                    p.unlink()
                    removed_videos += 1
                except OSError:
                    logger.exception("delete video failed: %s", p)
            changed["video_path"] = None
            # 清理同目录的录屏辅助文件
            for aux in (p.parent / "ffmpeg.log", p.parent / "ffmpeg.pid"):
                try:
                    if aux.is_file():
                        aux.unlink()
                except OSError:
                    pass
        if changed:
            updates.append((rid, changed))

    if updates:
        with db.tx() as conn:
            for rid, changed in updates:
                repo_runs.update_run(conn, rid, **changed)
    if removed_logs or removed_videos:
        logger.info("retention cleanup: logs=%s videos=%s", removed_logs, removed_videos)
    return {"removed_logs": removed_logs, "removed_videos": removed_videos, "records_updated": len(updates)}