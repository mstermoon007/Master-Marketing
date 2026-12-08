"""P13 套餐与席位：状态推导、席位上限与空间订阅视图。"""
from datetime import datetime, timezone

import pytest

from app.services import billing

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
FREE_PLAN = {
    "code": "free", "name": "免费版", "seat_limit": 10,
    "features": ["teams", "members"], "price_month": 0,
}


def _patch_plan(monkeypatch, sub, plan):
    monkeypatch.setattr(billing, "get_subscription", lambda conn, ws: sub)
    monkeypatch.setattr(
        billing, "get_plan",
        lambda conn, code: plan if code == (plan or {}).get("code") else None,
    )


def test_resolve_status_marks_expired_by_expires_at():
    sub = {"status": "active", "expires_at": "2026-12-01T00:00:00.000Z"}
    assert billing.resolve_status(sub, NOW) == "expired"
    assert billing.resolve_status({"status": "active", "expires_at": None}, NOW) == "active"
    assert billing.resolve_status(None, NOW) == "active"


def test_resolve_status_trial_uses_trial_end():
    sub = {"status": "trial", "trial_ends_at": "2026-12-01T00:00:00.000Z"}
    assert billing.resolve_status(sub, NOW) == "expired"
    sub = {"status": "trial", "trial_ends_at": "2026-12-31T00:00:00.000Z"}
    assert billing.resolve_status(sub, NOW) == "trial"


def test_resolve_status_keeps_suspended():
    assert billing.resolve_status({"status": "suspended"}, NOW) == "suspended"


def test_effective_seat_limit_override_and_default():
    assert billing.effective_seat_limit({"seat_limit": 5}, {"seat_limit": 50}) == 5
    assert billing.effective_seat_limit({"seat_limit": None}, {"seat_limit": 50}) == 50
    assert billing.effective_seat_limit({}, {"seat_limit": None}) is None
    assert billing.effective_seat_limit(None, None) is None


def test_seat_error_allows_unlimited_plan(monkeypatch):
    _patch_plan(monkeypatch, {"plan_code": "legacy"},
                {"code": "legacy", "name": "存量套餐", "seat_limit": None})
    monkeypatch.setattr(billing, "seats_used", lambda conn, ws: 999)
    assert billing.seat_error(None, "W1", "u-new") is None


def test_seat_error_blocks_when_full(monkeypatch):
    _patch_plan(monkeypatch, {"plan_code": "free"}, FREE_PLAN)
    monkeypatch.setattr(billing, "_user_has_seat", lambda conn, ws, uid: False)
    monkeypatch.setattr(billing, "seats_used", lambda conn, ws: 10)
    message = billing.seat_error(None, "W1", "u-new")
    assert message and "席位已用尽" in message
    assert "10/10" in message


def test_seat_error_allows_existing_seat(monkeypatch):
    _patch_plan(monkeypatch, {"plan_code": "free"}, FREE_PLAN)
    monkeypatch.setattr(billing, "_user_has_seat", lambda conn, ws, uid: True)
    monkeypatch.setattr(billing, "seats_used", lambda conn, ws: 10)
    assert billing.seat_error(None, "W1", "u-existing") is None


def test_workspace_billing_falls_back_to_free(monkeypatch):
    _patch_plan(monkeypatch, None, FREE_PLAN)
    monkeypatch.setattr(billing, "seats_used", lambda conn, ws: 3)
    view = billing.workspace_billing(None, "W1")
    assert view["plan"]["code"] == "free"
    assert view["subscription"] is None
    assert view["status"] == "active"
    assert view["seatLimit"] == 10
    assert view["seatsUsed"] == 3
    assert view["seatRemaining"] == 7
    assert view["features"] == ["teams", "members"]
    assert view["expired"] is False


def test_workspace_billing_marks_expired_subscription(monkeypatch):
    sub = {"plan_code": "pro", "status": "active", "seat_limit": 20,
           "expires_at": "2026-12-01T00:00:00.000Z", "source": "offline"}
    plan = {"code": "pro", "name": "专业版", "seat_limit": 50,
            "features": ["teams"], "price_month": 199}
    _patch_plan(monkeypatch, sub, plan)
    monkeypatch.setattr(billing, "seats_used", lambda conn, ws: 4)
    view = billing.workspace_billing(None, "W1")
    assert view["status"] == "expired"
    assert view["expired"] is True
    assert view["seatLimit"] == 20
    assert view["plan"]["seatLimit"] == 50


# ---------------------------------------------------------------- P14 到期提醒

def test_days_left_and_expiring_soon(monkeypatch):
    monkeypatch.setattr(billing.expected, "local_today", lambda: "2026-12-08")
    sub = {"plan_code": "free", "status": "active", "seat_limit": None,
           "expires_at": "2026-12-11T00:00:00.000Z"}
    _patch_plan(monkeypatch, sub, FREE_PLAN)
    monkeypatch.setattr(billing, "seats_used", lambda conn, ws: 1)

    view = billing.workspace_billing(None, "W1")
    assert view["expiresInDays"] == 3
    assert view["expiringSoon"] is True


def test_days_left_uses_trial_end():
    sub = {"status": "trial", "trial_ends_at": "2026-12-15T00:00:00.000Z"}
    assert billing.deadline_day(sub) == "2026-12-15"
    assert billing.days_left(sub, "2026-12-08") == 7


def test_run_expiry_reminders_notifies_managers(monkeypatch):
    item = {"workspaceId": "W1", "workspaceName": "一号空间",
            "deadlineDay": "2026-12-15", "daysLeft": 7}
    monkeypatch.setattr(
        billing, "list_expiring",
        lambda conn, days=billing.EXPIRY_REMIND_DAYS, today=None: [item],
    )
    monkeypatch.setattr(billing, "manager_uids", lambda conn, ws: ["u1", "u2"])
    calls = []

    def fake_notify(conn, uid, notify_type, period_key, team_name, title, day,
                    count=None, team_id=None, workspace_id=None):
        calls.append((uid, notify_type, period_key, workspace_id, count))
        return {"status": "sent"}

    monkeypatch.setattr(billing.notify, "notify_user", fake_notify)

    summary = billing.run_expiry_reminders(None, "2026-12-08")
    assert summary == {"checked": 1, "sent": 2, "skipped": 0,
                       "duplicate": 0, "failed": 0}
    assert calls[0] == ("u1", "subscription_expiry", "sub_2026-12-15", "W1", 7)
    assert calls[1][0] == "u2"


def test_list_expiring_skips_expired_and_far_future(monkeypatch):
    rows = [
        {"workspace_id": "W1", "plan_code": "free", "status": "active",
         "expires_at": "2026-12-10T00:00:00.000Z"},
        {"workspace_id": "W2", "plan_code": "free", "status": "active",
         "expires_at": "2026-12-20T00:00:00.000Z"},
        {"workspace_id": "W3", "plan_code": "free", "status": "suspended",
         "expires_at": "2026-12-10T00:00:00.000Z"},
    ]
    monkeypatch.setattr(billing.db, "query", lambda conn, sql, args=None: rows)

    out = billing.list_expiring(None, 7, "2026-12-08")
    assert [item["workspaceId"] for item in out] == ["W1"]


def test_platform_admin_whitelist(monkeypatch):
    from app.handlers import billing as handler
    from app.handlers import common

    monkeypatch.setattr(common.config, "PLATFORM_ADMIN_UIDS", ("u-admin",))
    assert common.is_platform_admin("u-admin") is True
    assert common.is_platform_admin("u-other") is False
    with pytest.raises(common.BusinessError, match="平台管理员"):
        common.require_platform_admin("u-other")

    monkeypatch.setattr(handler, "require_platform_admin", lambda uid: None)
    with pytest.raises(handler.BusinessError, match="未知权益"):
        handler.save_billing_plan(None, "u-admin", {
            "code": "pro2", "name": "专业版2", "features": ["not_exist"],
        })


def test_scheduler_worker_includes_subscription_reminder():
    """独立调度容器的作业表必须包含套餐到期提醒（P14）。"""
    from app import scheduler_worker

    jobs = scheduler_worker._build_scheduler().get_jobs()
    assert "p13_subscription_remind" in [job.id for job in jobs]


def test_save_plan_blocks_inactive_in_use(monkeypatch):
    from app.handlers import billing as handler

    monkeypatch.setattr(handler, "require_platform_admin", lambda uid: None)
    monkeypatch.setattr(handler.billing, "get_plan",
                        lambda conn, code: {"id": "p1", "code": code})
    monkeypatch.setattr(handler.db, "one", lambda *a, **k: {"c": 1})

    with pytest.raises(handler.BusinessError, match="不能停用"):
        handler.save_billing_plan(None, "u-admin", {
            "code": "pro", "name": "专业版", "seatLimit": 10,
            "features": ["teams"], "status": "inactive",
        })
