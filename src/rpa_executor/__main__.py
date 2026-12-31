"""RPA执行器入口。

启动顺序：参数/环境变量 -> 单实例 -> 数据目录与写权限 -> 日志 -> DB 迁移
-> 激活守卫（install_id/安装码）-> 创建窗口（激活拦截在前端完成）-> webview 事件循环
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import logging
import logging.handlers
import os
import shutil
import sys
from pathlib import Path

from . import APP_NAME, APP_VERSION
from . import paths
from .api import Api
from .db import Database, init_db
from .events import EventBus
from .license import LicenseGuard
from .license_notifier import LicenseNotificationService
from .media_server import MediaServer
from .runner.manager import RunManager
from .scheduler.service import ScheduleService

logger = logging.getLogger("rpa_executor")

_ERROR_ALREADY_EXISTS = 183
_mutex_handle = None


def _message_box(title: str, text: str, error: bool = True) -> None:
    try:
        flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)
    except Exception:  # noqa: BLE001
        print(f"{title}: {text}", file=sys.stderr)


def _center_on_screen(width: int, height: int) -> tuple[int, int] | None:
    """按当前主屏工作区计算窗口居中坐标（自动避开任务栏）。"""
    try:
        class _Rect(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        rect = _Rect()
        # SPI_GETWORKAREA = 0x0030
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            work_w = max(0, rect.right - rect.left)
            work_h = max(0, rect.bottom - rect.top)
            return (
                rect.left + max(0, (work_w - width) // 2),
                rect.top + max(0, (work_h - height) // 2),
            )
        screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        screen_h = ctypes.windll.user32.GetSystemMetrics(1)
        return max(0, (screen_w - width) // 2), max(0, (screen_h - height) // 2)
    except Exception:  # noqa: BLE001
        return None


def _acquire_single_instance() -> bool:
    """命名互斥量实现单实例（Local\\ 命名空间，无需管理员）。"""
    global _mutex_handle
    try:
        handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\RPAExecutor_SingleInstance")
        if not handle:
            return True
        if ctypes.windll.kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            return False
        _mutex_handle = handle
        return True
    except Exception:  # noqa: BLE001
        return True


def _setup_logging(log_dir: Path, debug: bool) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(
            log_dir / "app.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
    ]
    if debug or sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )


def _sync_web_cache(data_root: Path) -> None:
    """前端构建变化时清理 WebView2 缓存/配置目录，避免旧版 index.html 被磁盘缓存复用。"""
    try:
        index = paths.web_index()
        if not index.is_file():
            return
        digest_builder = hashlib.sha256()
        for page in (index, paths.web_activation()):
            if page.is_file():
                digest_builder.update(page.name.encode("utf-8"))
                digest_builder.update(b"\0")
                digest_builder.update(page.read_bytes())
        digest = digest_builder.hexdigest()
        marker = Path(data_root) / "web_fingerprint.txt"
        try:
            old = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
        except OSError:
            old = ""
        if old != digest:
            wv_dir = paths.webview2_data_dir(data_root)
            if wv_dir.exists():
                shutil.rmtree(wv_dir, ignore_errors=True)
                logger.info("web resources changed, cleared WebView2 cache/profile: %s", wv_dir)
            wv_dir.mkdir(parents=True, exist_ok=True)
            marker.write_text(digest, encoding="utf-8")
    except Exception:  # noqa: BLE001
        logger.exception("sync web cache failed")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="RPA执行器")
    parser.add_argument("--data-dir", help="数据目录（默认 安装目录\\data）")
    parser.add_argument("--install-dir", help="安装目录（默认 exe 所在目录/项目根目录）")
    parser.add_argument("--dev-url", help="前端开发服务器地址，如 http://localhost:5173")
    parser.add_argument("--start-view", help="启动后直接进入的页面（调试用），如 settings")
    parser.add_argument("--debug", action="store_true", help="调试模式")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.install_dir:
        os.environ["RPA_EXECUTOR_INSTALL_DIR"] = args.install_dir
    if args.data_dir:
        os.environ["RPA_EXECUTOR_DATA_DIR"] = args.data_dir
    debug = bool(args.debug or os.environ.get("RPA_EXECUTOR_DEBUG"))
    dev_url = args.dev_url or os.environ.get("RPA_EXECUTOR_DEV_URL")

    if not _acquire_single_instance():
        _message_box(APP_NAME, "RPA执行器已在运行。", error=False)
        return 0

    data_root = paths.data_dir()
    ok, reason = paths.check_writable(data_root)
    if not ok:
        _message_box(APP_NAME, reason, error=True)
        return 1
    paths.ensure_data_dirs(data_root)
    _setup_logging(paths.logs_dir(data_root), debug)
    logger.info("%s %s starting, install_dir=%s data_dir=%s", APP_NAME, APP_VERSION, paths.install_dir(), data_root)
    _sync_web_cache(data_root)

    db = Database(paths.db_path(data_root))
    version = init_db(db)
    logger.info("database ready (schema v%s): %s", version, db.path)

    guard = LicenseGuard(data_root, paths.public_key_path())
    events = EventBus()
    runner = RunManager(db, events, data_root)
    scheduler = ScheduleService(db, runner, events, license_check=lambda: bool(guard.status().get("activated")))
    media = MediaServer(data_root)
    api = Api(db, guard, events, data_root, runner, scheduler, media, manage_services=True)
    license_notifier = LicenseNotificationService(guard, db, data_root)
    license_notifier.start()
    activated = api._is_activated()
    if activated:
        api._start_services()
    else:
        logger.info("application not activated: services stay stopped, loading activation page")

    # WebView2 Fixed Version：存在随包运行时则强制使用它，不依赖系统运行时
    runtime_dir = paths.runtime_webview2_dir()
    if runtime_dir.is_dir():
        os.environ["WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"] = str(runtime_dir)
        logger.info("using bundled WebView2 runtime: %s", runtime_dir)

    import webview  # 延迟导入，避免影响 --help/单元测试

    if runtime_dir.is_dir():
        try:
            webview.settings["WEBVIEW2_RUNTIME_PATH"] = str(runtime_dir)
        except Exception:  # noqa: BLE001
            logger.exception("set WEBVIEW2_RUNTIME_PATH failed")

    if dev_url:
        url = dev_url if activated else f"{dev_url.rstrip('/')}/activation.html"
    else:
        target = paths.web_index() if activated else paths.web_activation()
        if not target.exists():
            msg = f"前端资源缺失：{target}\n请先构建前端（web：npm run build 并拷贝到 resources\\web）。"
            logger.error(msg)
            _message_box(APP_NAME, msg, error=True)
            return 1
        url = str(target)
    if args.start_view and activated:
        url = f"{url}#{args.start_view}"

    win_width, win_height = 1360, 860
    pos = _center_on_screen(win_width, win_height)
    window = webview.create_window(
        APP_NAME,
        url,
        js_api=api,
        width=win_width,
        height=win_height,
        x=pos[0] if pos else None,
        y=pos[1] if pos else None,
        min_size=(1120, 700),
        resizable=True,
        background_color="#F5F7FA",
        text_select=True,
    )
    api.bind_window(window)
    events.bind(window)

    logger.info("starting window: %s (status activated=%s)", url, activated)
    try:
        icon = paths.app_icon()
        webview.start(
            debug=debug,
            private_mode=False,
            storage_path=str(paths.webview2_data_dir(data_root)),
            icon=str(icon) if icon.is_file() else None,
        )
    finally:
        license_notifier.stop()
        media.stop()
        scheduler.stop()
        runner.shutdown()
    logger.info("window closed, exit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())