"""激活守卫：维护 install_id/安装码，校验并保存 license.json，并检查到期时间。"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..util import atomic_write_json, now_iso, read_json
from .fingerprint import machine_fingerprint
from .install_code import compute_install_code, load_or_create_install_id
from .verify import LicenseError, load_public_key, parse_exp_to_utc, verify_license_code

logger = logging.getLogger(__name__)

CLOCK_TOLERANCE_SECONDS = 300
STATE_WRITE_INTERVAL_SECONDS = 30


class LicenseGuard:
    def __init__(self, data_root: str | Path, public_key_file: str | Path):
        self.data_root = Path(data_root)
        self.install_id = load_or_create_install_id(self.data_root)
        self.fingerprint = machine_fingerprint()
        self.install_code = compute_install_code(self.install_id, self.fingerprint)
        self._public_key = load_public_key(public_key_file)
        self.state_path = self.data_root / "license_state.json"
        state = read_json(self.state_path, {})
        self._last_seen_utc: datetime | None = None
        if isinstance(state, dict):
            raw = state.get("last_seen_utc")
            if raw:
                try:
                    self._last_seen_utc = self._parse_utc(raw)
                except Exception:  # noqa: BLE001
                    self._last_seen_utc = None
        self._last_written_utc: datetime | None = self._last_seen_utc
        self._last_write_mono = 0.0

    @property
    def license_path(self) -> Path:
        return self.data_root / "license.json"

    @staticmethod
    def _normalize_now(now: datetime | None) -> datetime:
        if now is None:
            return datetime.now(timezone.utc)
        if now.tzinfo is None:
            return now.astimezone().astimezone(timezone.utc)
        return now.astimezone(timezone.utc)

    @staticmethod
    def _parse_utc(value: str) -> datetime:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("缺少时区")
        return dt.astimezone(timezone.utc)

    @staticmethod
    def _format_local(dt: datetime) -> str:
        return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _format_z(dt: datetime) -> str:
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _compute_effective_now(self, now_utc: datetime) -> tuple[datetime, bool]:
        """结合已记录的最大时间，得到防回退有效时间；并持久化最大时间。"""
        import time

        previous = self._last_seen_utc
        rollback = bool(previous and now_utc < previous - timedelta(seconds=CLOCK_TOLERANCE_SECONDS))
        effective = max(now_utc, previous) if previous else now_utc
        if previous is None or now_utc > previous:
            self._last_seen_utc = now_utc
        should_write = (
            self._last_written_utc is None
            or self._last_seen_utc > self._last_written_utc + timedelta(seconds=STATE_WRITE_INTERVAL_SECONDS)
            or (time.monotonic() - self._last_write_mono) > STATE_WRITE_INTERVAL_SECONDS
        )
        if should_write and self._last_seen_utc is not None:
            try:
                atomic_write_json(self.state_path, {"last_seen_utc": self._format_z(self._last_seen_utc)})
                self._last_written_utc = self._last_seen_utc
                self._last_write_mono = time.monotonic()
            except Exception:  # noqa: BLE001
                logger.exception("write license_state.json failed")
        return effective, rollback

    def effective_now(self, now: datetime | None = None) -> tuple[datetime, bool]:
        return self._compute_effective_now(self._normalize_now(now))

    def status(self, now: datetime | None = None) -> dict:
        now_utc = self._normalize_now(now)
        base = {
            "activated": False,
            "install_code": self.install_code,
            "customer": "",
            "issued_at": "",
            "activated_at": "",
            "reason": "",
            "expires_at": "",
            "expires_at_local": "",
            "permanent": False,
            "expired": False,
            "remaining_seconds": None,
            "days_left": None,
            "hours_left": None,
            "clock_rollback": False,
            "version": 2,
        }
        if not self.license_path.exists():
            base["reason"] = "未激活"
            return base
        doc = read_json(self.license_path, None)
        if not isinstance(doc, dict) or not isinstance(doc.get("code"), str):
            base["reason"] = "授权文件无效"
            return base
        try:
            payload = verify_license_code(doc["code"], self._public_key)
        except LicenseError as exc:
            base["reason"] = str(exc)
            return base
        if payload.get("code") != self.install_code:
            base["reason"] = "激活码与本机安装码不匹配"
            return base
        base.update(
            customer=str(payload.get("customer", "")),
            issued_at=str(payload.get("iat", "")),
            activated_at=str(doc.get("activated_at", "")),
        )
        exp_raw = payload.get("exp")
        if exp_raw not in (None, ""):
            try:
                exp_dt = parse_exp_to_utc(exp_raw)
            except Exception:  # noqa: BLE001
                base["reason"] = "激活码有效期格式不正确"
                return base
            effective, rollback = self._compute_effective_now(now_utc)
            remaining = (exp_dt - effective).total_seconds()
            base.update(
                expires_at=str(exp_raw),
                expires_at_local=self._format_local(exp_dt),
                permanent=False,
                expired=remaining <= 0,
                clock_rollback=rollback,
                remaining_seconds=max(0, int(remaining)),
                days_left=max(0, int(math.ceil(max(0.0, remaining) / 86400.0))),
                hours_left=max(0, int(max(0.0, remaining) // 3600)),
            )
            if remaining <= 0:
                base["activated"] = False
                base["reason"] = f"激活码已于 {base['expires_at_local']} 到期，请重新激活"
                return base
            base["activated"] = True
            return base
        # 没有 exp = 永久激活
        base.update(
            activated=True,
            permanent=True,
            expires_at="",
            expires_at_local="永久有效",
            expired=False,
            remaining_seconds=None,
            days_left=None,
            hours_left=None,
        )
        return base

    def activate(self, code: str, now: datetime | None = None) -> dict:
        now_utc = self._normalize_now(now)
        payload = verify_license_code(code, self._public_key)
        if payload.get("code") != self.install_code:
            raise LicenseError("激活码与本机安装码不匹配")
        exp_raw = payload.get("exp")
        if exp_raw not in (None, ""):
            try:
                exp_dt = parse_exp_to_utc(exp_raw)
            except Exception as exc:  # noqa: BLE001
                raise LicenseError("激活码有效期格式不正确") from exc
            effective, _rollback = self._compute_effective_now(now_utc)
            if effective >= exp_dt:
                local = self._format_local(exp_dt)
                raise LicenseError(f"激活码已过期（到期时间 {local}），请重新签发")
        ts = now_iso()
        atomic_write_json(
            self.license_path,
            {"code": "".join(code.split()), "payload": payload, "activated_at": ts},
        )
        return self.status(now=now_utc)
