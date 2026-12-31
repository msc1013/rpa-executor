"""授权有效期、时钟回退与飞书到期通知测试。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from helpers import PUB_KEY, issue_license
from rpa_executor import feishu, license_notifier
from rpa_executor.const import DEFAULT_SETTINGS
from rpa_executor.db import Database, init_db, repo_settings
from rpa_executor.events import EventBus
from rpa_executor.license import LicenseError, LicenseGuard
from rpa_executor.license_notifier import (
    LicenseNotificationService,
    build_expired_card,
    build_test_card,
    build_warning_card,
    send_test_notification,
)
from rpa_executor.scheduler.service import ScheduleService


def _utc(y, mo, d, h=0, mi=0, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc)


def _local_dt(naive_local: datetime) -> datetime:
    tz = datetime.now().astimezone().tzinfo
    return naive_local.replace(tzinfo=tz).astimezone(timezone.utc)


def _exp_from_local(naive_local: datetime) -> str:
    return _local_dt(naive_local).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_limited_and_permanent_activation(tmp_path):
    guard = LicenseGuard(tmp_path, PUB_KEY)
    exp = "2027-01-02T15:59:59Z"
    code = issue_license(guard.install_code, customer="限时客户", exp=exp)["license_code"]
    st = guard.activate(code, now=_utc(2026, 12, 31, 0, 0, 0))
    assert st["activated"] is True
    assert st["permanent"] is False
    assert st["expires_at"] == exp
    assert st["expired"] is False
    assert st["days_left"] >= 1

    # 到期后失效
    expired = guard.status(now=datetime(2027, 1, 2, 16, 0, 1, tzinfo=timezone.utc))
    assert expired["activated"] is False
    assert expired["expired"] is True
    assert "到期" in expired["reason"]

    # 永久激活码
    g2 = LicenseGuard(tmp_path / "perm", PUB_KEY)
    code2 = issue_license(g2.install_code)["license_code"]
    st2 = g2.activate(code2)
    assert st2["activated"] is True
    assert st2["permanent"] is True
    assert st2["expires_at"] == ""


def test_expired_code_cannot_activate(tmp_path):
    guard = LicenseGuard(tmp_path, PUB_KEY)
    exp = "2026-01-01T00:00:00Z"
    code = issue_license(guard.install_code, exp=exp)["license_code"]
    with pytest.raises(LicenseError):
        guard.activate(code, now=_utc(2026, 12, 31, 0, 0, 0))


def test_old_rpa1_code_rejected(tmp_path):
    guard = LicenseGuard(tmp_path, PUB_KEY)
    with pytest.raises(LicenseError):
        guard.activate("RPA1.abc.def")


def test_clock_rollback_cannot_extend_license(tmp_path):
    guard = LicenseGuard(tmp_path, PUB_KEY)
    exp = "2027-01-02T00:00:00Z"
    code = issue_license(guard.install_code, exp=exp)["license_code"]
    guard.activate(code, now=_utc(2026, 12, 31, 0, 0, 0))
    # 先见到 1 月 2 日 01:00（已过期）
    expired = guard.status(now=_utc(2027, 1, 2, 1, 0, 0))
    assert expired["expired"] is True
    # 系统时间回拨到 12 月 31 日，仍然判定过期且标记 clock_rollback
    rolled = guard.status(now=_utc(2026, 12, 31, 12, 0, 0))
    assert rolled["expired"] is True
    assert rolled["clock_rollback"] is True
    assert rolled["activated"] is False
    # 重新创建 guard（模拟重启）仍受最大时间保护
    guard2 = LicenseGuard(tmp_path, PUB_KEY)
    rolled2 = guard2.status(now=_utc(2026, 12, 31, 12, 0, 0))
    assert rolled2["expired"] is True
    assert rolled2["clock_rollback"] is True


def _make_notify_env(tmp_path):
    db = Database(tmp_path / "rpa.db")
    init_db(db)
    with db.tx() as conn:
        repo_settings.set_many(
            conn,
            {
                "feishu_enabled": True,
                "feishu_mode": "app",
                "feishu_app_id": "cli_test",
                "feishu_app_secret": "secret_test",
                "feishu_chat_id": "oc_test",
            },
        )
    guard = LicenseGuard(tmp_path, PUB_KEY)
    return db, guard


def test_warning_daily_after_noon_and_expired_once(tmp_path, monkeypatch):
    db, guard = _make_notify_env(tmp_path)
    exp_local = datetime(2027, 1, 4, 23, 59, 59)
    exp = _exp_from_local(exp_local)
    code = issue_license(guard.install_code, customer="提醒客户", exp=exp)["license_code"]
    guard.activate(code, now=_local_dt(datetime(2026, 12, 31, 10, 0, 0)))

    sent = []
    monkeypatch.setattr(license_notifier, "send_card", lambda cfg, card: sent.append((cfg, card)) or {"code": 0})
    service = LicenseNotificationService(guard, db, tmp_path)

    # 1 月 2 日 11:30 还未到 12 点：不发
    service.check_once(_local_dt(datetime(2027, 1, 2, 11, 30, 0)))
    assert sent == []
    # 1 月 2 日 12:00 后：发预警
    service.check_once(_local_dt(datetime(2027, 1, 2, 12, 0, 0)))
    assert len(sent) == 1
    card = sent[0][1]
    assert card["header"]["title"]["content"] == "⏰ RPA执行器授权即将到期"
    assert any("<at id=all></at>" in json.dumps(el, ensure_ascii=False) for el in card["elements"])
    # 同一天再次检查不重复
    service.check_once(_local_dt(datetime(2027, 1, 2, 15, 0, 0)))
    assert len(sent) == 1
    # 第二天 12 点再发一次
    service.check_once(_local_dt(datetime(2027, 1, 3, 12, 0, 0)))
    assert len(sent) == 2
    # 过期后立即发一次过期通知
    service.check_once(_local_dt(datetime(2027, 1, 5, 0, 1, 0)))
    assert len(sent) == 3
    expired_card = sent[2][1]
    assert expired_card["header"]["title"]["content"] == "🔴 RPA执行器授权已过期"
    assert any("<at id=all></at>" in json.dumps(el, ensure_ascii=False) for el in expired_card["elements"])
    # 再次检查不重复发过期通知
    service.check_once(_local_dt(datetime(2027, 1, 5, 8, 0, 0)))
    assert len(sent) == 3


def test_notification_failure_not_marked_and_retries(tmp_path, monkeypatch):
    db, guard = _make_notify_env(tmp_path)
    exp = _exp_from_local(datetime(2027, 1, 4, 23, 59, 59))
    code = issue_license(guard.install_code, exp=exp)["license_code"]
    guard.activate(code, now=_local_dt(datetime(2026, 12, 31, 10, 0, 0)))
    calls = []

    def flaky(cfg, card):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("network down")
        return {"code": 0}

    monkeypatch.setattr(license_notifier, "send_card", flaky)
    service = LicenseNotificationService(guard, db, tmp_path)
    now = _local_dt(datetime(2027, 1, 2, 12, 0, 0))
    service.check_once(now)
    assert len(calls) == 1
    # 30 分钟内不重试
    service.check_once(now + timedelta(minutes=10))
    assert len(calls) == 1
    # 超过 30 分钟重试成功
    service.check_once(now + timedelta(minutes=31))
    assert len(calls) == 2


def test_test_card_has_at_all_and_config_validation():
    card = build_test_card(
        {"customer": "测试", "install_code": "RPA-AAAA-BBBB-CCCC-DDDD", "expires_at_local": "永久有效", "permanent": True, "activated": True},
        _utc(2026, 12, 31, 4, 0, 0),
    )
    dumped = json.dumps(card, ensure_ascii=False)
    assert "<at id=all></at>" in dumped
    assert "RPA执行器飞书通知测试" in dumped
    bad = send_test_notification({"feishu_mode": "app", "feishu_app_id": "", "feishu_app_secret": ""}, None)
    assert bad["ok"] is False and "AppID" in bad["message"]


def test_webhook_send_payload_and_sign(monkeypatch):
    captured = {}

    def fake_http(method, url, payload=None, headers=None):
        captured["method"] = method
        captured["url"] = url
        captured["payload"] = payload
        return {"StatusCode": 0, "StatusMessage": "success"}

    monkeypatch.setattr(feishu, "_http_json", fake_http)
    card = build_warning_card(
        {
            "customer": "客户",
            "install_code": "RPA-AAAA-BBBB-CCCC-DDDD",
            "expires_at_local": "2027-01-02 23:59:59",
            "remaining_seconds": 2 * 86400 + 3600,
            "activated": True,
        },
        _utc(2026, 12, 31, 4, 0, 0),
    )
    res = feishu.send_webhook_card("https://example.com/hook", card, secret="mysecret")
    assert res["StatusCode"] == 0
    assert captured["payload"]["msg_type"] == "interactive"
    assert captured["payload"]["card"]["header"]["title"]["content"] == "⏰ RPA执行器授权即将到期"
    assert "timestamp" in captured["payload"] and captured["payload"]["sign"]
    dumped = json.dumps(captured["payload"], ensure_ascii=False)
    assert "<at id=all></at>" in dumped


def test_list_chats_paginates(monkeypatch):
    monkeypatch.setattr(feishu, "get_tenant_access_token", lambda app_id, app_secret, force=False: "token")
    calls = []

    def fake_http(method, url, payload=None, headers=None):
        calls.append(url)
        if "page_token=p2" in url:
            return {"code": 0, "data": {"items": [{"chat_id": "oc_2", "name": "群2"}], "has_more": False}}
        return {"code": 0, "data": {"items": [{"chat_id": "oc_1", "name": "群1"}], "has_more": True, "page_token": "p2"}}

    monkeypatch.setattr(feishu, "_http_json", fake_http)
    chats = feishu.list_chats("cli_x", "secret")
    assert chats == [
        {"chat_id": "oc_1", "name": "群1", "description": "", "external": False},
        {"chat_id": "oc_2", "name": "群2", "description": "", "external": False},
    ]
    assert len(calls) == 2


def test_expired_card_builder():
    card = build_expired_card(
        {
            "customer": "客户",
            "install_code": "RPA-AAAA-BBBB-CCCC-DDDD",
            "expires_at_local": "2027-01-02 23:59:59",
            "expires_at": "2027-01-02T15:59:59Z",
            "expired": True,
        },
        _utc(2027, 1, 3, 0, 0, 0),
    )
    assert card["header"]["template"] == "red"
    assert any("<at id=all></at>" in json.dumps(el, ensure_ascii=False) for el in card["elements"])
