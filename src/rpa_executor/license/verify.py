"""激活码验签（Ed25519）。

激活码格式：
RPA2.<base64url(payload_json)>.<base64url(signature)>
payload 示例：
  限时：{"v":2,"code":"RPA-XXXX-...","customer":"XX公司","iat":"2026-12-31","exp":"2027-01-30T15:59:59Z"}
  永久：{"v":2,"code":"RPA-XXXX-...","customer":"XX公司","iat":"2026-12-31"}
签名对象为 payload_json 的 UTF-8 字节（键排序、紧凑分隔）。
"""

from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..const import LICENSE_PREFIX


class LicenseError(Exception):
    """激活码校验失败。"""


def b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def b64u_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def payload_to_bytes(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def parse_exp_to_utc(value: str) -> datetime:
    text = str(value or "").strip()
    if not text:
        raise ValueError("到期时间为空")
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("到期时间缺少时区")
    return dt.astimezone(timezone.utc)


def load_public_key(path: str | Path) -> Ed25519PublicKey:
    raw = base64.b64decode(Path(path).read_text(encoding="utf-8").strip())
    return Ed25519PublicKey.from_public_bytes(raw)


def verify_license_code(code: str, public_key: Ed25519PublicKey) -> dict:
    if not isinstance(code, str) or not code.strip():
        raise LicenseError("请输入激活码")
    text = "".join(code.split())
    parts = text.split(".")
    if len(parts) != 3 or parts[0] != LICENSE_PREFIX:
        raise LicenseError("激活码无效，请重新激活")
    try:
        payload_bytes = b64u_decode(parts[1])
        signature = b64u_decode(parts[2])
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise LicenseError("激活码格式不正确") from exc
    try:
        public_key.verify(signature, payload_bytes)
    except Exception as exc:  # noqa: BLE001
        raise LicenseError("激活码无效") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("code"), str):
        raise LicenseError("激活码无效")
    if payload.get("v") != 2:
        raise LicenseError("激活码无效")
    exp = payload.get("exp")
    if exp not in (None, ""):
        try:
            parse_exp_to_utc(exp)
        except Exception as exc:  # noqa: BLE001
            raise LicenseError("激活码有效期格式不正确") from exc
    return payload
