"""事件总线：Python -> 前端（window.evaluate_js 推送到 window.__rpaEvents）。"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)


class EventBus:
    def __init__(self) -> None:
        self._window = None

    def bind(self, window) -> None:
        self._window = window

    def emit(self, event: str, data=None) -> None:
        if self._window is None:
            return
        try:
            event_js = json.dumps(event, ensure_ascii=False)
            data_js = json.dumps(data, ensure_ascii=False, default=str)
            self._window.evaluate_js(
                f"window.__rpaEvents && window.__rpaEvents.emit({event_js}, {data_js})"
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("emit %s failed: %s", event, exc)