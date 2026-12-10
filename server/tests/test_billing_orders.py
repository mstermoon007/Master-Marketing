"""P16 虚拟支付：整数分、签名、幂等发货、权益重放与权限反例。"""
import base64
import hashlib
import hmac
import struct

import pytest
from Crypto.Cipher import AES

from app.handlers import BusinessError
from app.handlers import billing as handler
from app.services import billing_orders as bo
from app.services import wechat

PRO_PLAN = {"code": "pro", "name": "专业版", "price_month": "199.00",
            "status": "active", "seat_limit": 50}
PAID_AT = "2026-01-10T00:00:00.000Z"


def _patch_create(monkeypatch, plan=PRO_PLAN, months=3):
    captured = {}
    monkeypatch.setattr(bo.config, "PAY_PRODUCT_MAP", {"pro": "pro_month"})

    def fake_insert(conn, table, data):
        captured.update(data)
        captured["table"] = table
        return data["id"]

    monkeypatch.setattr(bo.db, "insert", fake_insert)
    monkeypatch.setattr(bo, "get_order", lambda conn, oid: dict(captured, id=oid))
    return bo.create_order(None, "W1", plan, months, "openid-owner")


def test_create_order_uses_integer_fen_and_virtual_product(monkeypatch):
    order = _patch_create(monkeypatch)
    assert order["table"] == "billing_orders"
    assert order["product_id"] == "pro_month"
    assert order["unit_price_fen"] == 19900
    assert order["total_amount_fen"] == 59700
    assert order["status"] == "pending"
    assert order["env"] == 0
    assert order["attach"].endswith(order["order_no"])
    assert "expires_at" not in order
    assert "amount" not in order


def test_price_must_be_positive_whole_fen():
    with pytest.raises(BusinessError, match="整数分"):
        bo.price_fen(dict(PRO_PLAN, price_month="0.001"))
    with pytest.raises(BusinessError, match="整数分"):
        bo.price_fen(dict(PRO_PLAN, price_month=0))


def test_serialize_exposes_readonly_provider_fields():
    row = {"id": "o1", "order_no": "BO1", "workspace_id": "W1",
           "plan_code": "pro", "plan_name": "专业版", "months": 1,
           "unit_price_fen": 19900, "total_amount_fen": 19900,
           "status": "delivered", "wx_order_id": "WX1", "provider_status": 4,
           "paid_at": PAID_AT, "created_at": PAID_AT}
    data = bo.serialize(row)
    assert data["orderNo"] == "BO1"
    assert data["totalAmountFen"] == 19900
    assert data["wxOrderId"] == "WX1"
    assert data["paidAt"] == PAID_AT
    assert data["status"] == "delivered"


def test_order_no_shape():
    number = bo.gen_order_no()
    assert number.startswith("BO") and len(number) == 22


def test_apply_paid_order_extends_valid_same_plan_and_keeps_seats():
    current = {"plan_code": "pro", "status": "active", "seat_limit": 20,
               "started_at": "2025-12-01T00:00:00.000Z",
               "expires_at": "2026-01-31T00:00:00.000Z"}
    order = {"plan_code": "pro", "months": 1, "paid_at": PAID_AT, "order_no": "BO-A"}
    saved = bo._apply_paid_order(current, order)
    assert saved["expires_at"] == "2026-02-28T00:00:00.000Z"
    assert saved["started_at"] == current["started_at"]
    assert saved["seat_limit"] == 20
    assert saved["source"] == "wechat_virtual"


def test_apply_paid_order_restarts_expired_at_original_payment_time():
    current = {"plan_code": "pro", "status": "active", "seat_limit": 20,
               "started_at": "2025-01-01T00:00:00.000Z",
               "expires_at": "2025-02-01T00:00:00.000Z"}
    saved = bo._apply_paid_order(current, {
        "plan_code": "enterprise", "months": 3, "paid_at": PAID_AT, "order_no": "BO-B",
    })
    assert saved["started_at"] == PAID_AT
    assert saved["expires_at"] == "2026-04-10T00:00:00.000Z"
    assert saved["seat_limit"] is None


def test_replay_after_middle_order_refund_keeps_later_payment_time(monkeypatch):
    baseline = {"plan_code": "pro", "status": "active", "seat_limit": 20,
                "started_at": "2025-12-01T00:00:00.000Z",
                "expires_at": "2026-01-31T00:00:00.000Z",
                "trial_ends_at": None, "source": "manual", "note": "原订阅"}
    orders = [
        {"order_no": "BO-A", "plan_code": "pro", "months": 1, "paid_at": PAID_AT},
        # BO-B 已退款，不出现在重放集合；BO-C 仍按 2 月 15 日的支付时间计算。
        {"order_no": "BO-C", "plan_code": "pro", "months": 1,
         "paid_at": "2026-02-15T00:00:00.000Z"},
    ]
    monkeypatch.setattr(bo.db, "one", lambda *a: {"snapshot": baseline})
    monkeypatch.setattr(bo.db, "query", lambda *a: orders)
    saved = {}
    monkeypatch.setattr(bo.billing, "save_subscription",
                        lambda conn, ws, values, actor: saved.update(values) or values)
    bo.recalculate_subscription(None, "W1")
    assert saved["expires_at"] == "2026-03-28T00:00:00.000Z"
    assert saved["started_at"] == "2025-12-01T00:00:00.000Z"
    assert saved["seat_limit"] == 20


def test_replay_restores_null_baseline_by_removing_subscription(monkeypatch):
    monkeypatch.setattr(bo.db, "one", lambda *a: {"snapshot": None})
    monkeypatch.setattr(bo.db, "query", lambda *a: [])
    monkeypatch.setattr(bo.billing, "get_subscription", lambda *a, **k: {"id": "sub-1"})
    removed = []
    monkeypatch.setattr(bo.db, "remove", lambda conn, table, oid: removed.append((table, oid)))
    assert bo.recalculate_subscription(None, "W1") is None
    assert removed == [("workspace_subscriptions", "sub-1")]


def test_goods_validation_rejects_tampering():
    order = {"product_id": "pro_month", "attach": "W1:BO1", "months": 3,
             "unit_price_fen": 19900, "total_amount_fen": 59700}
    provider = {"product_id": "pro_month", "attach": "W1:BO1", "quantity": 3,
                "unit_price_fen": 19900, "total_amount_fen": 19900}
    with pytest.raises(BusinessError, match="金额"):
        bo._check_goods(order, provider)


def test_provider_from_query_parses_signed_metadata_and_prod_env():
    raw = {"order": {
        "order_id": "BO1", "status": 2, "order_type": 0, "env_type": 1,
        "wx_order_id": "WX1", "paid_fee": 59700, "order_fee": 59700,
        "paid_time": 1767225600,
        "biz_meta": '{"productId":"pro_month","buyQuantity":3,"goodsPrice":19900,"attach":"W1:BO1"}',
    }}
    provider = bo.provider_from_query("BO1", "u1", raw)
    assert provider["env"] == 0 and provider["quantity"] == 3
    assert provider["wx_order_id"] == "WX1"
    assert provider["paid_at"] is not None


def test_delivery_event_requires_complete_goods_and_handles_ios_missing_pay_info():
    event = {"OpenId": "u1", "Env": "0", "GoodsInfo": {
        "ProductId": "pro_month", "Quantity": 3, "OrigPrice": 19900,
        "ActualPrice": 59700, "Attach": "W1:BO1",
    }}
    provider = bo.provider_from_delivery_event(event)
    assert provider["order_type"] == 7
    assert provider["wx_order_id"] is None
    # 缺平台单号时必须查单补齐，不能伪造后直接发货。
    assert not provider.get("wx_order_id") or not provider.get("paid_at")


def test_scheduler_worker_includes_virtual_payment_sync():
    from app import scheduler_worker
    jobs = scheduler_worker._build_scheduler().get_jobs()
    assert "p16_virtual_payment_sync" in [job.id for job in jobs]


# ---------------------------------------------------------------- 下单与本人轮询

def _stub_create(monkeypatch, openid="u1"):
    monkeypatch.setattr(handler, "require_workspace_role",
                        lambda conn, uid, ws: ({"id": ws}, {"role": "owner"}))
    monkeypatch.setattr(handler.billing, "get_plan", lambda conn, code: PRO_PLAN)
    monkeypatch.setattr(handler.wechat, "require_payment_config", lambda: None)
    monkeypatch.setattr(handler.billing_orders.config, "PAY_PRODUCT_MAP", {"pro": "pro_month"})
    monkeypatch.setattr(handler.auth, "code2session",
                        lambda code, include_session_key=False: {
                            "openid": openid, "session_key": "session-secret",
                        })
    monkeypatch.setattr(handler, "audit", lambda *a, **k: None)


def test_create_order_requires_login_code_and_matching_openid(monkeypatch):
    _stub_create(monkeypatch, openid="someone-else")
    monkeypatch.setattr(handler.billing_orders, "create_order",
                        lambda *a: pytest.fail("身份不符不得创建订单"))
    with pytest.raises(BusinessError, match="不一致"):
        handler.create_billing_order(None, "u1", {
            "workspaceId": "W1", "planCode": "pro", "months": 1, "loginCode": "code",
        })


def test_create_order_returns_pay_data_without_persisting_session_key(monkeypatch):
    _stub_create(monkeypatch)
    order = _patch_create(monkeypatch, months=1)
    monkeypatch.setattr(handler.billing_orders, "create_order", lambda *a: order)
    captured = {}

    def fake_sign(row, session_key):
        captured["sessionKey"] = session_key
        return {"signData": "signed", "paySig": "pay", "signature": "user",
                "mode": "short_series_goods"}

    monkeypatch.setattr(handler.wechat, "build_payment_data", fake_sign)
    result = handler.create_billing_order(None, "u1", {
        "workspaceId": "W1", "planCode": "pro", "months": 1, "loginCode": "code",
    })
    assert result["payData"]["mode"] == "short_series_goods"
    assert captured["sessionKey"] == "session-secret"
    assert "session_key" not in order and "sessionKey" not in result


def test_get_order_only_allows_creator(monkeypatch):
    monkeypatch.setattr(handler.billing_orders, "get_order",
                        lambda conn, oid: {"id": oid, "created_by": "owner"})
    with pytest.raises(BusinessError, match="本人"):
        handler.get_billing_order(None, "platform-admin-but-not-creator", {"orderId": "o1"})


# ---------------------------------------------------------------- 微信协议与推送加密

def test_payment_signatures_match_official_hmac_rules(monkeypatch):
    monkeypatch.setattr(wechat.config, "PAY_APP_KEY", "app-key")
    body = '{"offerId":"123","buyQuantity":1}'
    expected_pay = hmac.new(b"app-key", b"requestVirtualPayment&" + body.encode(),
                            hashlib.sha256).hexdigest()
    expected_user = hmac.new(b"session-key", body.encode(), hashlib.sha256).hexdigest()
    assert wechat.calc_pay_sig("requestVirtualPayment", body) == expected_pay
    assert wechat.calc_signature(body, "session-key") == expected_user


def _encrypted_event(monkeypatch, appid="wx-app"):
    key = bytes(range(32))
    monkeypatch.setattr(wechat.config, "PAY_NOTIFY_TOKEN", "token")
    monkeypatch.setattr(wechat.config, "PAY_NOTIFY_AES_KEY",
                        base64.b64encode(key).decode().rstrip("="))
    monkeypatch.setattr(wechat.config, "WX_APPID", "wx-app")
    message = b"<xml><Event>xpay_goods_deliver_notify</Event><OutTradeNo>BO1</OutTradeNo></xml>"
    plain = b"0123456789abcdef" + struct.pack("!I", len(message)) + message + appid.encode()
    pad = 32 - len(plain) % 32
    plain += bytes([pad]) * pad
    encrypted = base64.b64encode(AES.new(key, AES.MODE_CBC, key[:16]).encrypt(plain)).decode()
    raw = ("<xml><Encrypt>" + encrypted + "</Encrypt></xml>").encode()
    signature = wechat._message_signature("token", "123", "nonce", encrypted)
    return raw, signature


def test_decrypt_notification_checks_signature_xml_and_appid(monkeypatch):
    raw, signature = _encrypted_event(monkeypatch)
    event = wechat.decrypt_notification(raw, signature, "123", "nonce")
    assert event["Event"] == "xpay_goods_deliver_notify"
    assert event["OutTradeNo"] == "BO1"
    with pytest.raises(BusinessError, match="验签"):
        wechat.decrypt_notification(raw, "bad", "123", "nonce")


def test_decrypt_notification_rejects_wrong_appid(monkeypatch):
    raw, signature = _encrypted_event(monkeypatch, appid="other-app")
    with pytest.raises(BusinessError, match="AppID"):
        wechat.decrypt_notification(raw, signature, "123", "nonce")


def test_ios_delivery_without_pay_info_queries_provider(monkeypatch):
    calls = []
    monkeypatch.setattr(bo, "_query_and_apply", lambda order_no: calls.append(order_no))
    event = {"Event": "xpay_goods_deliver_notify", "OutTradeNo": "BO1",
             "OpenId": "u1", "Env": 0, "GoodsInfo": {
                 "ProductId": "pro_month", "Quantity": 1, "OrigPrice": 19900,
                 "ActualPrice": 19900, "Attach": "W1:BO1",
             }}
    assert bo.handle_notification(event) == {"retry": False}
    assert calls == ["BO1"]


# ---------------------------------------------------------------- HTTP 路由与 Web 令牌反例

def test_payment_notify_routes_return_wechat_xml(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setattr(main.wechat, "verify_notify_echo", lambda *a: "echo-ok")
    monkeypatch.setattr(main.wechat, "decrypt_notification",
                        lambda *a: {"Event": "xpay_goods_deliver_notify"})
    monkeypatch.setattr(main.billing_orders, "handle_notification", lambda event: {"retry": False})
    client = TestClient(main.app)
    assert client.get("/pay/wechat/notify").text == "echo-ok"
    response = client.post("/pay/wechat/notify", content=b"<xml />")
    assert response.status_code == 200
    assert "<ErrCode>0</ErrCode>" in response.text
    assert "application/xml" in response.headers["content-type"]


def test_payment_notify_rejection_is_retryable_xml(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    def reject(*_args):
        raise BusinessError("bad signature")

    monkeypatch.setattr(main.wechat, "decrypt_notification", reject)
    response = TestClient(main.app).post("/pay/wechat/notify", content=b"<xml />")
    assert response.status_code == 200
    assert "<ErrCode>-1</ErrCode>" in response.text


def test_web_token_cannot_create_or_poll_virtual_order(monkeypatch):
    from fastapi.testclient import TestClient

    from app import auth, config, main

    monkeypatch.setattr(config, "JWT_SECRET", "unit-test-secret-0123456789abcdef")
    token = auth.issue_web_token("u1")
    client = TestClient(main.app)
    for action in ("createBillingOrder", "getBillingOrder"):
        response = client.post("/api", json={"action": action},
                               headers={"Authorization": "Bearer " + token})
        assert response.json() == {"ok": False, "message": "Web 端无权调用该操作"}
