"""P13 套餐与席位：状态推导、席位上限与空间订阅视图。"""
from datetime import datetime, timezone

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
