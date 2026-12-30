"""机器指纹：普通权限可读的系统信息，不依赖 wmic。"""

from __future__ import annotations

import hashlib
import os
import platform
import uuid


def _machine_guid() -> str:
    """HKLM\\SOFTWARE\\Microsoft\\Cryptography\\MachineGuid（普通权限可读）。"""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
        return str(value).strip()
    except OSError:
        return ""


def _volume_serial() -> str:
    """系统盘卷序列号（GetVolumeInformationW，普通权限可读）。"""
    try:
        import ctypes
        from ctypes import wintypes

        root = (os.environ.get("SystemDrive") or "C:") + "\\"
        serial = wintypes.DWORD(0)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root), None, 0, ctypes.byref(serial), None, None, None, 0
        )
        if not ok:
            return ""
        return f"{serial.value:08X}"
    except Exception:
        return ""


def machine_fingerprint() -> str:
    parts = [_machine_guid(), _volume_serial()]
    if not any(parts):
        # 非 Windows 或读取失败时的兜底
        parts = [platform.node(), f"{uuid.getnode():012X}"]
    raw = "|".join(parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()