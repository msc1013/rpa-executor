"""测试专用 Ed25519 密钥对与激活码签发（随机临时密钥，不依赖真实激活器/私钥）。"""

from __future__ import annotations

import base64
import json
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from rpa_executor.license.verify import b64u_encode

_PRIVATE_KEY = Ed25519PrivateKey.generate()
_PUBLIC_RAW = _PRIVATE_KEY.public_key().public_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PublicFormat.Raw,
)

# 测试用公钥文件（写入临时目录，供 LicenseGuard 验签使用）
_TMP_DIR = Path(tempfile.mkdtemp(prefix="rpa_executor_test_keys_"))
PUB_KEY = _TMP_DIR / "public_key.b64"
PUB_KEY.write_text(base64.b64encode(_PUBLIC_RAW).decode("ascii"), encoding="utf-8")


def issue_license(install_code: str, customer: str = "", iat: str = "2026-12-29", exp: str | None = None) -> dict:
    code = "".join(str(install_code).split()).upper()
    payload = {"v": 2, "code": code, "customer": customer, "iat": iat}
    if exp:
        payload["exp"] = exp
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = _PRIVATE_KEY.sign(data)
    license_code = f"RPA2.{b64u_encode(data)}.{b64u_encode(signature)}"
    return {"payload": payload, "license_code": license_code}
