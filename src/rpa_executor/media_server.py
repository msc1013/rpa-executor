"""本地媒体服务：仅监听 127.0.0.1 随机端口，带随机令牌，用于在 WebView 中播放录屏 mp4。

路由：GET /media/<token>/<run_id>/screen.mp4
仅允许访问 data\\records\\<run_id>\\screen.mp4，支持 Range（206）以便拖动进度条。
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

_RUN_ID_RE = re.compile(r"^[0-9A-Za-z-]{8,64}$")
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


class MediaServer:
    def __init__(self, data_root: str | Path):
        self.data_root = Path(data_root)
        self.token = secrets.token_hex(8)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int | None = None

    def start(self) -> None:
        if self._server is not None:
            return
        records_dir = (self.data_root / "records").resolve()
        token = self.token

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):  # noqa: A003
                pass

            def do_GET(self):  # noqa: N802
                self._serve(body=True)

            def do_HEAD(self):  # noqa: N802
                self._serve(body=False)

            def _serve(self, body: bool) -> None:
                path = urlparse(self.path).path
                prefix = f"/media/{token}/"
                if not path.startswith(prefix):
                    self.send_error(404)
                    return
                rest = path[len(prefix):]
                parts = rest.split("/")
                if len(parts) != 2 or parts[1] != "screen.mp4" or not _RUN_ID_RE.match(parts[0]):
                    self.send_error(404)
                    return
                file_path = (records_dir / parts[0] / "screen.mp4").resolve()
                try:
                    file_path.relative_to(records_dir)
                except ValueError:
                    self.send_error(404)
                    return
                if not file_path.is_file():
                    self.send_error(404)
                    return

                size = file_path.stat().st_size
                start, end = 0, max(0, size - 1)
                status = 200
                range_header = self.headers.get("Range")
                if range_header:
                    m = _RANGE_RE.match(range_header.strip())
                    if m:
                        if m.group(1) == "" and m.group(2):
                            length = int(m.group(2))
                            start = max(0, size - length)
                            end = max(0, size - 1)
                        else:
                            start = int(m.group(1)) if m.group(1) else 0
                            end = int(m.group(2)) if m.group(2) else max(0, size - 1)
                        end = min(end, max(0, size - 1))
                        if start < 0 or start > end or start >= size:
                            self.send_response(416)
                            self.send_header("Content-Range", f"bytes */{size}")
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                            return
                        status = 206
                length = (end - start + 1) if size > 0 else 0
                self.send_response(status)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(length))
                self.send_header("Cache-Control", "no-store")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.end_headers()
                if not body or length <= 0:
                    return
                try:
                    with open(file_path, "rb") as fh:
                        fh.seek(start)
                        remaining = length
                        while remaining > 0:
                            chunk = fh.read(min(64 * 1024, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        self._server = server
        self.port = int(server.server_address[1])
        self._thread = threading.Thread(target=server.serve_forever, name="rpa-media-server", daemon=True)
        self._thread.start()
        logger.info("media server started on 127.0.0.1:%s", self.port)

    def stop(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:  # noqa: BLE001
                pass
        logger.info("media server stopped")

    def url_for(self, run_id: str) -> str:
        if self.port is None:
            self.start()
        return f"http://127.0.0.1:{self.port}/media/{self.token}/{run_id}/screen.mp4"