"""安装标识与安装码。

install_id：首次启动生成的随机 UUID，存 data\\install.json。
安装码 = RPA-XXXX-XXXX-XXXX-XXXX，由 install_id 与机器指纹摘要后 Base32 编码得到。
卸载删除安装目录后 install_id 重新生成，旧激活码自动失效。
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import uuid
from pathlib import Path

from ..const import INSTALL_CODE_PREFIX
from ..util import atomic_write_json, now_iso, read_json

_CODE_RE = re.compile(r"^RPA-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{4}$")


def new_install_id() -> str:
    return uuid.uuid4().hex


def load_or_create_install_id(data_root: str | Path) -> str:
    path = Path(data_root) / "install.json"
    doc = read_json(path, None)
    if isinstance(doc, dict) and isinstance(doc.get("install_id"), str) and len(doc["install_id"]) >= 16:
        return doc["install_id"]
    install_id = new_install_id()
    atomic_write_json(path, {"install_id": install_id, "created_at": now_iso()})
    return install_id


def compute_install_code(install_id: str, fingerprint: str) -> str:
    digest = hashlib.sha256(f"{install_id}|{fingerprint}".encode("utf-8")).digest()[:10]
    encoded = base64.b32encode(digest).decode("ascii").rstrip("=")
    groups = [encoded[i : i + 4] for i in range(0, len(encoded), 4)]
    return f"{INSTALL_CODE_PREFIX}-" + "-".join(groups)


def normalize_install_code(code: str) -> str:
    text = "".join(str(code).split()).upper()
    if not _CODE_RE.match(text):
        raise ValueError("安装码格式不正确")
    return text