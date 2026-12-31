"""飞书通知发送（独立实现，不依赖 msc-rpa 包）。

支持两种方式：
- app：飞书自建应用机器人（app_id + app_secret + chat_id）
- webhook：飞书群自定义机器人 Webhook（可选加签密钥）
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

FEISHU_API_BASE = "https://open.feishu.cn/open-apis"
HTTP_TIMEOUT = 20
AT_ALL = '<at id=all></at>'
_TOKEN_LOCK = threading.Lock()
_TOKEN_CACHE: dict[tuple[str, str], tuple[str, float]] = {}


def clear_token_cache() -> None:
    with _TOKEN_LOCK:
        _TOKEN_CACHE.clear()


def value_text(value, default="/"):
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def field(label, value, short=True):
    text = " ".join(value_text(value).split()) if short else value_text(value)
    return {
        "is_short": short,
        "text": {"tag": "lark_md", "content": f"**{label}：**{text}"},
    }


def md(content):
    return {"tag": "div", "text": {"tag": "lark_md", "content": str(content)}}


def build_card(title, template="blue", summary=None, fields=None, sections=None, note=None):
    elements = []
    if summary:
        elements.append(md(summary))
    if fields:
        for i in range(0, len(fields), 6):
            elements.append({"tag": "div", "fields": fields[i : i + 6]})
    for section in sections or []:
        elements.append(md(section) if isinstance(section, str) else section)
    if note:
        elements.append({"tag": "note", "elements": [{"tag": "plain_text", "content": str(note)}]})
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "template": template,
            "title": {"tag": "plain_text", "content": title},
        },
        "elements": elements or [md(" ")],
    }


def _http_json(method: str, url: str, payload: dict | None = None, headers: dict | None = None) -> dict:
    data = None
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json; charset=utf-8")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"飞书接口 HTTP {exc.code}：{body[:300]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接飞书接口：{exc.reason}") from exc
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"请求飞书接口失败：{exc}") from exc
    try:
        result = json.loads(body)
    except ValueError as exc:
        raise RuntimeError(f"飞书接口返回非 JSON：{body[:300]}") from exc
    if not isinstance(result, dict):
        raise RuntimeError(f"飞书接口返回格式异常：{body[:300]}")
    return result


def _error_message(result: dict) -> str:
    for key in ("msg", "message", "StatusMessage", "error"):
        val = result.get(key)
        if val:
            return str(val)
    return str(result)


def get_tenant_access_token(app_id: str, app_secret: str, force: bool = False) -> str:
    app_id = str(app_id or "").strip()
    app_secret = str(app_secret or "").strip()
    if not app_id or not app_secret:
        raise RuntimeError("请先填写飞书 AppID 和 AppSecret")
    now = time.time()
    cache_key = (app_id, app_secret)
    with _TOKEN_LOCK:
        cached = _TOKEN_CACHE.get(cache_key)
        if not force and cached and cached[1] > now + 60:
            return cached[0]
    result = _http_json(
        "POST",
        f"{FEISHU_API_BASE}/auth/v3/tenant_access_token/internal",
        payload={"app_id": app_id, "app_secret": app_secret},
    )
    if result.get("code") != 0 or not result.get("tenant_access_token"):
        raise RuntimeError(f"获取飞书 tenant_access_token 失败：{_error_message(result)}")
    token = result["tenant_access_token"]
    expire = int(result.get("expire", 7200) or 7200)
    with _TOKEN_LOCK:
        _TOKEN_CACHE[cache_key] = (token, now + expire)
    return token


def list_chats(app_id: str, app_secret: str) -> list[dict]:
    """读取应用机器人已加入的群列表（分页）。"""
    token = get_tenant_access_token(app_id, app_secret)
    chats: list[dict] = []
    page_token = ""
    seen_tokens: set[str] = set()
    for _ in range(50):
        params = {"page_size": 100}
        if page_token:
            params["page_token"] = page_token
        url = f"{FEISHU_API_BASE}/im/v1/chats?{urllib.parse.urlencode(params)}"
        result = _http_json("GET", url, headers={"Authorization": f"Bearer {token}"})
        if result.get("code") != 0:
            raise RuntimeError(f"获取群列表失败：{_error_message(result)}")
        data = result.get("data") or {}
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            chat_id = str(item.get("chat_id") or "").strip()
            if not chat_id:
                continue
            chats.append(
                {
                    "chat_id": chat_id,
                    "name": str(item.get("name") or "").strip(),
                    "description": str(item.get("description") or "").strip(),
                    "external": bool(item.get("external", False)),
                }
            )
        if not data.get("has_more"):
            break
        next_token = str(data.get("page_token") or "").strip()
        if not next_token or next_token in seen_tokens:
            break
        seen_tokens.add(next_token)
        page_token = next_token
    return chats


def send_app_card(app_id: str, app_secret: str, chat_id: str, card: dict) -> dict:
    chat_id = str(chat_id or "").strip()
    if not chat_id:
        raise RuntimeError("请先选择或填写通知群 chat_id")
    token = get_tenant_access_token(app_id, app_secret)
    body = {
        "receive_id": chat_id,
        "msg_type": "interactive",
        "content": json.dumps(card, ensure_ascii=False),
    }
    url = f"{FEISHU_API_BASE}/im/v1/messages?{urllib.parse.urlencode({'receive_id_type': 'chat_id'})}"
    result = _http_json(
        "POST",
        url,
        payload=body,
        headers={"Authorization": f"Bearer {token}"},
    )
    if result.get("code") != 0:
        raise RuntimeError(f"飞书机器人发送消息失败：{_error_message(result)}")
    return result


def _webhook_sign(secret: str, timestamp: str) -> str:
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def send_webhook_card(webhook_url: str, card: dict, secret: str = "") -> dict:
    url = str(webhook_url or "").strip()
    if not url:
        raise RuntimeError("请先填写 Webhook 地址")
    payload: dict = {"msg_type": "interactive", "card": card}
    secret = str(secret or "").strip()
    if secret:
        timestamp = str(int(time.time()))
        payload["timestamp"] = timestamp
        payload["sign"] = _webhook_sign(secret, timestamp)
    result = _http_json("POST", url, payload=payload)
    status_code = result.get("StatusCode", result.get("code"))
    if status_code not in (0, "0", None):
        raise RuntimeError(f"Webhook 发送失败：{_error_message(result)}")
    if status_code is None and result.get("status") not in ("success", "ok"):
        # 部分响应没有 code 字段，只要 HTTP 成功且没有 error 信息则视为成功
        if any(k in result for k in ("msg", "message", "error")):
            raise RuntimeError(f"Webhook 发送失败：{_error_message(result)}")
    return result


def send_card(config: dict, card: dict) -> dict:
    """按本地飞书配置发送卡片（config 字段与 settings 中 feishu_* 对应）。"""
    mode = str(config.get("mode") or "app").strip().lower()
    if mode == "webhook":
        return send_webhook_card(
            config.get("webhook_url", ""),
            card,
            secret=config.get("webhook_secret", ""),
        )
    return send_app_card(
        config.get("app_id", ""),
        config.get("app_secret", ""),
        config.get("chat_id", ""),
        card,
    )
