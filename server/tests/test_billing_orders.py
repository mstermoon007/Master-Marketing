"""P15 套餐订单：金额计算、状态跃迁、续期口径与调度关闭。"""
from datetime import datetime, timedelta, timezone

import pytest

from app.handlers import BusinessError
from app.handlers import billing as handler
from app.services import billing_orders as bo

PRO_PLAN = {"code": "pro", "name": "专业版", "price_month": 199,
            "status": "active", "seat_limit": 50}


def _patch_create(monkeypatch, plan=PRO_PLAN, months=3):
    captured = {}

    def fake_insert(conn, table, data):
        captured.update(data)
        captured["table"] = table
        return "order-id"

    monkeypatch.setattr(bo.db, "insert", fake_insert)
    monkeypatch.setattr(bo, "get_order", lambda conn, oid: dict(captured, id=oid))
    return bo.create_order(None, "W1", plan, months, "openid-owner")


def test_create_order_calculates_amount_and_ttl(monkeypatch):
    order = _patch_create(monkeypatch, PRO_PLAN, 3)
    assert order["table"] == "billing_orders"
    assert order["plan_code"] == "pro"
    assert order["months"] == 3
    assert order["amount"] == 597.0
    assert order["status"] == "pending"
    assert order["channel"] == "wechat_personal"
    assert order["expires_at"].endswith("Z")


def test_serialize_maps_snake_case_to_camel(monkeypatch):
    row = {
        "id": "o1", "order_no": "BO1", "workspace_id": "W1",
        "plan_code": "pro", "plan_name": "专业版", "months": 1,
        "amount": "199.00", "status": "reviewing", "channel": "wechat_personal",
        "proof_text": "4200001", "created_at": "2026-12-08T00:00:00.000Z",
    }
    data = bo.serialize(row)
    assert data["orderNo"] == "BO1"
    assert data["workspaceId"] == "W1"
    assert data["amount"] == 199.0
    assert data["proofText"] == "4200001"


def test_order_no_shape():
    number = bo.gen_order_no()
    assert number.startswith("BO")
    assert len(number) == 22


def test_submit_proof_only_pending(monkeypatch):
    captured = {}

    def fake_execute(conn, sql, args=None):
        captured["sql"] = sql
        captured["args"] = args
        return 1

    monkeypatch.setattr(bo.db, "execute", fake_execute)
    monkeypatch.setattr(bo.db, "now_iso", lambda: "2026-12-08T00:00:00.000Z")
    assert bo.submit_proof(None, "o1", "4200001", None) == 1
    assert "`status` = 'pending'" in captured["sql"]
    assert captured["args"][0] == "4200001"
    assert captured["args"][-1] == "o1"


def test_approve_extends_existing_unexpired_subscription(monkeypatch):
    now = datetime.now(timezone.utc)
    deadline = bo._format(now.replace(microsecond=0) + timedelta(days=10))
    current = {"plan_code": "pro", "status": "active", "seat_limit": 20,
               "started_at": "2026-06-01T00:00:00.000Z",
               "expires_at": deadline}
    monkeypatch.setattr(bo.db, "execute", lambda *a, **k: 1)
    monkeypatch.setattr(bo.db, "now_iso", lambda: "2026-12-08T00:00:00.000Z")
    monkeypatch.setattr(bo.billing, "get_subscription", lambda conn, ws: current)
    monkeypatch.setattr(bo.billing, "resolve_status", lambda sub: "active")
    monkeypatch.setattr(bo.billing, "subscription_deadline",
                        lambda sub: sub.get("expires_at"))
    saved = {}

    def fake_save(conn, ws, values, actor):
        saved.update(values)
        return values

    monkeypatch.setattr(bo.billing, "save_subscription", fake_save)

    order = {"id": "o1", "order_no": "BO1", "workspace_id": "W1",
             "plan_code": "pro", "months": 1}
    assert bo.approve_order(None, order, "admin", None) is not None
    expected = bo._format(bo._add_months(bo._parse_iso(deadline), 1))
    assert saved["expires_at"] == expected
    assert saved["started_at"] == "2026-06-01T00:00:00.000Z"
    assert saved["seat_limit"] == 20
    assert saved["source"] == "wechat_personal"
    assert saved["status"] == "active"
    assert "BO1" in saved["note"]


def test_approve_restarts_after_expired_subscription(monkeypatch):
    current = {"plan_code": "pro", "status": "active", "seat_limit": 20,
               "started_at": "2025-01-01T00:00:00.000Z",
               "expires_at": "2025-02-01T00:00:00.000Z"}
    monkeypatch.setattr(bo.db, "execute", lambda *a, **k: 1)
    monkeypatch.setattr(bo.db, "now_iso", lambda: "2026-12-08T00:00:00.000Z")
    monkeypatch.setattr(bo.billing, "get_subscription", lambda conn, ws: current)
    monkeypatch.setattr(bo.billing, "resolve_status", lambda sub: "expired")
    monkeypatch.setattr(bo.billing, "subscription_deadline",
                        lambda sub: sub.get("expires_at"))
    saved = {}
    monkeypatch.setattr(bo.billing, "save_subscription",
                        lambda conn, ws, values, actor: saved.update(values) or values)

    order = {"id": "o1", "order_no": "BO2", "workspace_id": "W1",
             "plan_code": "pro", "months": 1}
    bo.approve_order(None, order, "admin", None)
    assert saved["started_at"] == "2026-12-08T00:00:00.000Z"
    # 从审核通过时间（当前时间）起算，日期与运行日相关，只校验格式
    assert saved["expires_at"].endswith("Z")
    expected = bo._format(bo._add_months(datetime.now(timezone.utc), 1))
    assert saved["expires_at"][:10] in (expected[:10],)


def test_approve_without_subscription_uses_now(monkeypatch):
    monkeypatch.setattr(bo.db, "execute", lambda *a, **k: 1)
    monkeypatch.setattr(bo.db, "now_iso", lambda: "2026-12-08T00:00:00.000Z")
    monkeypatch.setattr(bo.billing, "get_subscription", lambda conn, ws: None)
    monkeypatch.setattr(bo.billing, "resolve_status", lambda sub: "active")
    saved = {}
    monkeypatch.setattr(bo.billing, "save_subscription",
                        lambda conn, ws, values, actor: saved.update(values) or values)

    order = {"id": "o1", "order_no": "BO3", "workspace_id": "W1",
             "plan_code": "pro", "months": 3}
    bo.approve_order(None, order, "admin", None)
    expected = bo._format(bo._add_months(datetime.now(timezone.utc), 3))
    assert saved["expires_at"][:10] in (expected[:10],)


def test_approve_returns_none_when_already_claimed(monkeypatch):
    monkeypatch.setattr(bo.db, "execute", lambda *a, **k: 0)
    order = {"id": "o1", "workspace_id": "W1", "plan_code": "pro", "months": 1}
    assert bo.approve_order(None, order, "admin", None) is None


def test_reject_only_reviewing(monkeypatch):
    captured = {}

    def fake_execute(conn, sql, args=None):
        captured["sql"] = sql
        return 1

    monkeypatch.setattr(bo.db, "execute", fake_execute)
    assert bo.reject_order(None, "o1", "admin", "未收到款项") == 1
    assert "`status` = 'reviewing'" in captured["sql"]


def test_expire_orders_closes_ttl_passed(monkeypatch):
    captured = {}

    def fake_execute(conn, sql, args=None):
        captured["sql"] = sql
        captured["args"] = args
        return 2

    monkeypatch.setattr(bo.db, "execute", fake_execute)
    monkeypatch.setattr(bo.db, "now_iso", lambda: "2026-12-08T00:00:00.000Z")
    assert bo.expire_orders(None) == {"expired": 2}
    assert "`status` = 'pending'" in captured["sql"]
    assert captured["args"] == ("2026-12-08T00:00:00.000Z",) * 2


def test_scheduler_worker_includes_order_expire():
    from app import scheduler_worker

    jobs = scheduler_worker._build_scheduler().get_jobs()
    assert "p15_order_expire" in [job.id for job in jobs]


# ---------------------------------------------------------------- handler 校验

def _stub_reader(monkeypatch):
    monkeypatch.setattr(handler, "_require_reader", lambda conn, uid, ws: {"id": ws})
    monkeypatch.setattr(handler.billing, "workspace_billing", lambda conn, ws: {"status": "active"})
    monkeypatch.setattr(handler.billing, "list_plans", lambda conn: [])
    monkeypatch.setattr(handler, "is_platform_admin", lambda uid: False)


def test_get_workspace_billing_includes_payment(monkeypatch):
    _stub_reader(monkeypatch)
    monkeypatch.setattr(handler.config, "PAY_PERSONAL_QR_URL", "https://img/qr.png")
    monkeypatch.setattr(handler.config, "PAY_PERSONAL_ACCOUNT_NAME", "示例收款")
    monkeypatch.setattr(handler.config, "PAY_ORDER_TTL_MINUTES", 1440)

    result = handler.get_workspace_billing(None, "u1", {"workspaceId": "W1"})
    assert result["payment"]["enabled"] is True
    assert result["payment"]["personalQrUrl"] == "https://img/qr.png"
    assert result["payment"]["payee"] == "示例收款"
    assert result["payment"]["orderTtlMinutes"] == 1440


def test_create_order_rejects_unsupported_months(monkeypatch):
    monkeypatch.setattr(handler, "require_workspace_role",
                        lambda conn, uid, ws: ({"id": ws}, {"role": "owner"}))
    monkeypatch.setattr(handler.billing, "get_plan", lambda conn, code: PRO_PLAN)
    with pytest.raises(BusinessError, match="购买月数"):
        handler.create_billing_order(None, "u1", {"workspaceId": "W1",
                                                  "planCode": "pro", "months": 2})


def test_create_order_rejects_free_plan(monkeypatch):
    monkeypatch.setattr(handler, "require_workspace_role",
                        lambda conn, uid, ws: ({"id": ws}, {"role": "owner"}))
    free = dict(PRO_PLAN, price_month=0)
    monkeypatch.setattr(handler.billing, "get_plan", lambda conn, code: free)
    with pytest.raises(BusinessError, match="未设置月费"):
        handler.create_billing_order(None, "u1", {"workspaceId": "W1",
                                                  "planCode": "free", "months": 1})


def test_submit_proof_requires_pending_status(monkeypatch):
    monkeypatch.setattr(handler, "require_workspace_role",
                        lambda conn, uid, ws: ({"id": ws}, {"role": "owner"}))
    monkeypatch.setattr(handler, "is_platform_admin", lambda uid: False)
    monkeypatch.setattr(handler.billing_orders, "get_order",
                        lambda conn, oid: {"id": oid, "workspace_id": "W1",
                                           "status": "reviewing"})
    with pytest.raises(BusinessError, match="不可提交"):
        handler.submit_billing_proof(None, "u1", {"orderId": "o1",
                                                  "proofText": "4200001"})


def test_review_reject_requires_note(monkeypatch):
    monkeypatch.setattr(handler, "require_platform_admin", lambda uid: None)
    monkeypatch.setattr(handler.billing_orders, "get_order",
                        lambda conn, oid: {"id": oid, "workspace_id": "W1",
                                           "status": "reviewing"})
    with pytest.raises(BusinessError, match="驳回时请填写原因"):
        handler.review_billing_order(None, "admin", {"orderId": "o1",
                                                     "approve": False})


def test_review_approve_returns_billing(monkeypatch):
    """审核通过后返回订单与最新订阅视图。"""
    monkeypatch.setattr(handler, "require_platform_admin", lambda uid: None)
    order = {"id": "o1", "workspace_id": "W1", "status": "reviewing",
             "plan_code": "pro", "months": 3}
    monkeypatch.setattr(handler.billing_orders, "get_order",
                        lambda conn, oid: dict(order))
    monkeypatch.setattr(handler.billing_orders, "approve_order",
                        lambda conn, order, actor, note: {"plan_code": "pro"})
    monkeypatch.setattr(handler.billing, "workspace_billing",
                        lambda conn, ws: {"workspaceId": ws, "status": "active"})
    monkeypatch.setattr(handler, "audit", lambda *a, **k: None)

    result = handler.review_billing_order(None, "admin", {
        "orderId": "o1", "approve": True, "reviewNote": "已收款",
    })
    assert result["order"]["id"] == "o1"
    assert result["billing"]["workspaceId"] == "W1"
