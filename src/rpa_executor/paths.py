"""路径解析。

约定：所有运行数据保存在安装目录的 data\\ 下；资源从包内 resources\\ 读取。
冻结（Nuitka）后 install_dir 为 exe 所在目录；源码运行时为项目根目录。
可用环境变量覆盖，便于测试与开发：
  RPA_EXECUTOR_INSTALL_DIR
  RPA_EXECUTOR_DATA_DIR
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def project_root() -> Path:
    # src/rpa_executor/paths.py -> 项目根目录
    return Path(__file__).resolve().parents[2]


def install_dir() -> Path:
    env = os.environ.get("RPA_EXECUTOR_INSTALL_DIR")
    if env:
        return Path(env).resolve()
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return project_root()


def data_dir() -> Path:
    env = os.environ.get("RPA_EXECUTOR_DATA_DIR")
    if env:
        return Path(env).resolve()
    return install_dir() / "data"


def resources_dir() -> Path:
    """资源目录：冻结后优先 exe 同级 resources\\（Nuitka 数据目录），源码运行用包内 resources\\。"""
    if is_frozen():
        exe_resources = Path(sys.executable).resolve().parent / "resources"
        if exe_resources.is_dir():
            return exe_resources
    return Path(__file__).resolve().parent / "resources"


def public_key_path() -> Path:
    return resources_dir() / "public_key.b64"


def app_icon() -> Path:
    """窗口标题栏/任务栏图标（机器人图标），源码运行与打包版共用。"""
    return resources_dir() / "icons" / "app.ico"


def web_dir() -> Path:
    return resources_dir() / "web"


def web_index() -> Path:
    return web_dir() / "index.html"


def web_activation() -> Path:
    """未激活时加载的独立激活页（不包含主界面代码）。"""
    return web_dir() / "activation.html"


def runtime_webview2_dir() -> Path:
    """随软件携带的 WebView2 Fixed Version 运行时目录（打包后存在）。"""
    return install_dir() / "runtime" / "WebView2"


def tools_dir() -> Path:
    return install_dir() / "tools"


def ffmpeg_path() -> Path | None:
    """录屏组件路径：优先环境变量，其次 安装目录\\tools\\ffmpeg.exe。"""
    env = os.environ.get("RPA_EXECUTOR_FFMPEG")
    if env and Path(env).is_file():
        return Path(env)
    candidate = tools_dir() / "ffmpeg.exe"
    return candidate if candidate.is_file() else None


def logs_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "logs"


def records_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "records"


def webview2_data_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "webview2"


def db_path(root: Path | None = None) -> Path:
    return (root or data_dir()) / "rpa.db"


def ensure_data_dirs(root: Path | None = None) -> None:
    base = root or data_dir()
    for p in (base, logs_dir(base), records_dir(base), webview2_data_dir(base)):
        p.mkdir(parents=True, exist_ok=True)


def check_writable(root: Path | None = None) -> tuple[bool, str]:
    """启动时写权限探测：失败时返回 (False, 原因)。"""
    base = root or data_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True, ""
    except OSError as exc:
        return False, f"数据目录不可写：{base}（{exc}）"