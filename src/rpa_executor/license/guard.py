"""激活守卫：维护 install_id/安装码，校验并保存 license.json。"""

from __future__ import annotations

from pathlib import Path

from ..util import atomic_write_json, now_iso, read_json
from .fingerprint import machine_fingerprint
from .install_code import compute_install_code, load_or_create_install_id
from .verify import LicenseError, load_public_key, verify_license_code


class LicenseGuard:
    def __init__(self, data_root: str | Path, public_key_file: str | Path):
        self.data_root = Path(data_root)
        self.install_id = load_or_create_install_id(self.data_root)
        self.fingerprint = machine_fingerprint()
        self.install_code = compute_install_code(self.install_id, self.fingerprint)
        self._public_key = load_public_key(public_key_file)

    @property
    def license_path(self) -> Path:
        return self.data_root / "license.json"

    def status(self) -> dict:
        base = {
            "activated": False,
            "install_code": self.install_code,
            "customer": "",
            "issued_at": "",
            "activated_at": "",
            "reason": "",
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
            activated=True,
            customer=str(payload.get("customer", "")),
            issued_at=str(payload.get("iat", "")),
            activated_at=str(doc.get("activated_at", "")),
        )
        return base

    def activate(self, code: str) -> dict:
        payload = verify_license_code(code, self._public_key)
        if payload.get("code") != self.install_code:
            raise LicenseError("激活码与本机安装码不匹配")
        ts = now_iso()
        atomic_write_json(
            self.license_path,
            {"code": "".join(code.split()), "payload": payload, "activated_at": ts},
        )
        return self.status()