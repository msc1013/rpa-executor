"""屏幕录制：任务开始时拉起随软件携带的精简 ffmpeg（gdigrab + libx264 + mp4），结束时优雅停止。

- 录屏失败不影响任务本身（由调用方写入 run.log）
- 运行期间在任务目录写 ffmpeg.pid，启动时据此清理异常退出遗留的录屏进程
"""

from __future__ import annotations

import ctypes
import logging
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from .. import paths

logger = logging.getLogger(__name__)

_CREATE_NO_WINDOW = 0x08000000


def build_record_command(ffmpeg: str | Path, output: str | Path, fps: int = 10) -> list[str]:
    """录屏命令：主屏整屏，h264 极速预设，分片 mp4（异常中断也可播放）。"""
    try:
        fps = max(1, min(30, int(fps)))
    except (TypeError, ValueError):
        fps = 10
    return [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "gdigrab",
        "-framerate",
        str(fps),
        "-i",
        "desktop",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+frag_keyframe+empty_moov",
        str(output),
    ]


class ScreenRecorder:
    def __init__(self, output: str | Path, fps: int = 10, ffmpeg: str | Path | None = None):
        self.output = Path(output)
        self.fps = int(fps or 10)
        self.ffmpeg = Path(ffmpeg) if ffmpeg else paths.ffmpeg_path()
        self.proc: subprocess.Popen | None = None
        self._err_file = None
        self.pid_file = self.output.parent / "ffmpeg.pid"

    def start(self) -> bool:
        if not self.ffmpeg or not self.ffmpeg.is_file():
            raise RuntimeError("未找到录屏组件 tools\\ffmpeg.exe")
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self._err_file = open(self.output.parent / "ffmpeg.log", "wb")
        self.proc = subprocess.Popen(
            build_record_command(self.ffmpeg, self.output, self.fps),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=self._err_file,
            creationflags=_CREATE_NO_WINDOW,
        )
        try:
            self.pid_file.write_text(str(self.proc.pid), encoding="utf-8")
        except OSError:
            pass
        return True

    def is_running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self, timeout: float = 6.0) -> int | None:
        proc = self.proc
        try:
            if proc is not None and proc.poll() is None:
                try:
                    if proc.stdin:
                        proc.stdin.write(b"q\n")
                        proc.stdin.flush()
                        proc.stdin.close()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            pass
            elif proc is not None:
                try:
                    proc.wait(timeout=1)
                except Exception:  # noqa: BLE001
                    pass
        finally:
            try:
                if self._err_file:
                    self._err_file.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                self.pid_file.unlink()
            except OSError:
                pass
        return proc.returncode if proc is not None else None


def _process_image_name(pid: int) -> str:
    """查询 PID 对应进程的可执行文件全路径（普通权限）。"""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    except Exception:  # noqa: BLE001
        return ""
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _terminate_pid(pid: int) -> bool:
    PROCESS_TERMINATE = 0x0001
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
    if not handle:
        return False
    try:
        return bool(ctypes.windll.kernel32.TerminateProcess(handle, 1))
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _is_our_ffmpeg(image: str) -> bool:
    if not image:
        return False
    p = Path(image)
    return p.name.lower() == "ffmpeg.exe" and any(part.lower() == "tools" for part in p.parts)


def cleanup_orphans(data_root: str | Path) -> int:
    """启动时清理异常退出遗留的录屏进程：只处理安装目录 tools\\ffmpeg.exe 且留有 pid 文件的进程。"""
    records = Path(data_root) / "records"
    if not records.is_dir():
        return 0
    cleaned = 0
    for pid_file in records.glob("*/ffmpeg.pid"):
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            image = _process_image_name(pid)
            if image and _is_our_ffmpeg(image):
                if _terminate_pid(pid):
                    cleaned += 1
                    time.sleep(0.15)
            try:
                pid_file.unlink()
            except OSError:
                pass
        except Exception:  # noqa: BLE001
            try:
                pid_file.unlink()
            except OSError:
                pass
    if cleaned:
        logger.info("cleaned %s orphan ffmpeg process(es)", cleaned)
    return cleaned