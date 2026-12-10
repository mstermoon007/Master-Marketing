"""P16 微信小程序虚拟支付订单、幂等发货与退款权益重算。

本地订单只有 pending → delivered → refunded、pending → closed 两条路径。
平台状态 2/3/4 才发货，6 才关闭，8 且整单退款才回收；前端支付成功不参与发货。
外部微信 HTTP 均放在订单/空间行锁事务之外。
"""
import calendar
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

from .. import config, db
from ..handlers.common import BusinessError, audit
from . import billing, wechat

logger = logging.getLogger("jinribao.billing")

ORDER_STATUSES = ("pending", "delivered", "refunded", "closed")
ALLOWED_MONTHS = (1, 3, 6, 12)
DELIVERABLE_STATUSES = (2, 3, 4)
SOURCE = "wechat_virtual"
QUERY_INTERVAL_SECONDS = 300


def _format(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z")


def _parse_iso(value) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _from_timestamp(value) -> Optional[str]:
    try:
        seconds = int(value or 0)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return _format(datetime.fromtimestamp(seconds, timezone.utc))


def _add_months(moment: datetime, months: int) -> datetime:
    year = moment.year + (moment.month - 1 + months) // 12
    month = (moment.month - 1 + months) % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def _next_query() -> str:
    return _format(datetime.now(timezone.utc) + timedelta(seconds=QUERY_INTERVAL_SECONDS))


def price_fen(plan: dict) -> int:
    try:
        value = Decimal(str(plan.get("price_month") or 0)) * 100
    except InvalidOperation:
        raise BusinessError("套餐月费格式不正确")
    if value <= 0 or value != value.to_integral_value():
        raise BusinessError("套餐月费必须为大于 0 的整数分金额")
    return int(value)


def product_id(plan_code: str) -> str:
    value = str(config.PAY_PRODUCT_MAP.get(plan_code) or "").strip()
    if not value:
        raise BusinessError("该套餐尚未配置已发布的月付道具")
    return value


def gen_order_no() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return "BO" + stamp + secrets.token_hex(3).upper()


def get_order(conn, order_id: str) -> Optional[dict]:
    return db.get_doc(conn, "billing_orders", order_id)


def _reload_order(conn, order_id: str) -> dict:
    order = get_order(conn, order_id)
    if order is None:  # pragma: no cover
        raise RuntimeError("订单更新后读取失败")
    return order


def get_order_by_no(conn, order_no: str) -> Optional[dict]:
    return db.get_doc_by_field(conn, "billing_orders", "order_no", order_no)


def serialize(row: dict) -> dict:
    fields = (
        "paid_at", "delivered_at", "refunded_at", "closed_at", "last_query_at",
        "next_query_at", "provider_notified_at", "refund_processing_at",
    )
    out = {
        "id": row.get("id"),
        "orderNo": row.get("order_no"),
        "workspaceId": row.get("workspace_id"),
        "workspaceCode": row.get("workspace_code"),
        "workspaceName": row.get("workspace_name"),
        "planCode": row.get("plan_code"),
        "planName": row.get("plan_name"),
        "productId": row.get("product_id"),
        "months": int(row.get("months") or 0),
        "unitPriceFen": int(row.get("unit_price_fen") or 0),
        "totalAmountFen": int(row.get("total_amount_fen") or 0),
        "paidAmountFen": row.get("paid_amount_fen"),
        "refundAmountFen": row.get("refund_amount_fen"),
        "status": row.get("status"),
        "providerStatus": row.get("provider_status"),
        "orderType": row.get("order_type"),
        "wxOrderId": row.get("wx_order_id"),
        "refundException": row.get("refund_exception"),
        "syncError": row.get("sync_error"),
        "createdBy": row.get("created_by"),
        "createdAt": row.get("created_at"),
        "updatedAt": row.get("updated_at"),
    }
    for snake in fields:
        camel = snake.split("_")[0] + "".join(x.title() for x in snake.split("_")[1:])
        out[camel] = row.get(snake)
    return out


def create_order(conn, workspace_id: str, plan: dict, months: int, actor: str) -> dict:
    unit_price = price_fen(plan)
    order_no = gen_order_no()
    now = db.now_iso()
    order_id = db.insert(conn, "billing_orders", {
        "id": db.gen_id(),
        "order_no": order_no,
        "workspace_id": workspace_id,
        "plan_code": plan.get("code"),
        "plan_name": plan.get("name"),
        "product_id": product_id(str(plan.get("code") or "")),
        "months": months,
        "unit_price_fen": unit_price,
        "total_amount_fen": unit_price * months,
        "paid_amount_fen": None,
        "refund_amount_fen": None,
        "status": "pending",
        "attach": workspace_id + ":" + order_no,
        "env": 0,
        "provider_status": None,
        "order_type": None,
        "wx_order_id": None,
        "next_query_at": now,
        "created_by": actor,
        "created_at": now,
        "updated_at": now,
    })
    order = get_order(conn, order_id)
    if order is None:  # pragma: no cover
        raise RuntimeError("订单创建后读取失败")
    return order


def list_orders(conn, workspace_id: Optional[str] = None,
                status: Optional[str] = None, keyword: str = "",
                page: int = 0, size: int = 20) -> dict:
    sql = ("SELECT o.*, w.name AS workspace_name, w.workspace_code "
           "FROM `billing_orders` o JOIN `workspaces` w ON w.id = o.workspace_id")
    clauses, args = [], []
    if workspace_id:
        clauses.append("o.`workspace_id` = %s")
        args.append(workspace_id)
    if status:
        clauses.append("o.`status` = %s")
        args.append(status)
    text = str(keyword or "").strip()
    if text:
        like = "%" + text + "%"
        clauses.append("(o.`order_no` LIKE %s OR o.`wx_order_id` LIKE %s "
                       "OR o.`plan_name` LIKE %s OR w.`name` LIKE %s "
                       "OR w.`workspace_code` LIKE %s)")
        args.extend([like] * 5)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY o.`created_at` DESC, o.`id` DESC"
    items = [serialize(row) for row in db.query(conn, sql, tuple(args))]
    start = page * size
    return {"items": items[start:start + size], "total": len(items),
            "page": page, "pageSize": size}


def _baseline_values(sub: Optional[dict]) -> Optional[dict]:
    if not sub:
        return None
    return {key: sub.get(key) for key in (
        "plan_code", "status", "seat_limit", "started_at", "expires_at",
        "trial_ends_at", "source", "note",
    )}


def _ensure_baseline(conn, workspace_id: str) -> None:
    snapshot = _baseline_values(billing.get_subscription(conn, workspace_id, for_update=True))
    db.execute(
        conn,
        "INSERT IGNORE INTO `billing_subscription_baselines` "
        "(`id`, `workspace_id`, `snapshot`, `created_at`) VALUES (%s, %s, %s, %s)",
        (db.gen_id(), workspace_id, db.jdump(snapshot), db.now_iso()),
    )


def _apply_paid_order(current: Optional[dict], order: dict) -> dict:
    paid_at = _parse_iso(order.get("paid_at"))
    if paid_at is None:
        raise BusinessError("平台订单缺少有效支付时间")
    current_status = billing.resolve_status(current, paid_at)
    active = bool(current and current_status in ("active", "trial"))
    deadline = _parse_iso(billing.subscription_deadline(current)) if active else None
    base = deadline if deadline and deadline > paid_at else paid_at
    seat_limit = None
    started_at = _format(paid_at)
    if current is not None and active:
        started_at = current.get("started_at") or started_at
        if current.get("plan_code") == order.get("plan_code"):
            seat_limit = current.get("seat_limit")
    months = int(order.get("months") or 0)
    return {
        "plan_code": order.get("plan_code"),
        "status": "active",
        "seat_limit": seat_limit,
        "started_at": started_at,
        "expires_at": _format(_add_months(base, months)),
        "trial_ends_at": None,
        "source": SOURCE,
        "note": "订单 %s 开通 %d 个月" % (order.get("order_no"), months),
    }


def recalculate_subscription(conn, workspace_id: str) -> Optional[dict]:
    """调用方必须已锁工作空间行；按支付时间重放全部未退款已发货订单。"""
    # 并发事务可能已等待另一事务提交；必须使用当前读，不能沿用等待前的一致性快照。
    baseline = db.row_to_dict(db.one(
        conn, "SELECT * FROM `billing_subscription_baselines` "
        "WHERE `workspace_id` = %s FOR UPDATE", (workspace_id,),
    ), "billing_subscription_baselines")
    if baseline is None:
        raise RuntimeError("缺少首次虚拟支付前的订阅基线")
    orders = db.query(
        conn,
        "SELECT * FROM `billing_orders` WHERE `workspace_id` = %s "
        "AND `status` = 'delivered' AND `paid_at` IS NOT NULL "
        "ORDER BY `paid_at` ASC, `order_no` ASC FOR UPDATE",
        (workspace_id,),
    )
    current = baseline.get("snapshot")
    if not orders:
        if current:
            return billing.save_subscription(conn, workspace_id, current, SOURCE)
        existing = billing.get_subscription(conn, workspace_id, for_update=True)
        if existing:
            db.remove(conn, "workspace_subscriptions", existing["id"])
        return None
    for order in orders:
        current = _apply_paid_order(current, order)
    assert current is not None
    return billing.save_subscription(conn, workspace_id, current, SOURCE)


def _locked_order(conn, order_no: str) -> dict:
    row = db.one(conn, "SELECT * FROM `billing_orders` WHERE `order_no` = %s FOR UPDATE",
                 (order_no,))
    if not row:
        raise BusinessError("订单不存在")
    return row


def _lock_workspace(conn, workspace_id: str) -> None:
    if not db.one(conn, "SELECT `id` FROM `workspaces` WHERE `id` = %s FOR UPDATE",
                  (workspace_id,)):
        raise BusinessError("工作空间不存在")


def _check_wx_order(conn, order: dict, wx_order_id: Optional[str]) -> None:
    if not wx_order_id:
        return
    existing = db.one(
        conn,
        "SELECT `order_no` FROM `billing_orders` WHERE `wx_order_id` = %s "
        "AND `order_no` <> %s LIMIT 1",
        (wx_order_id, order.get("order_no")),
    )
    if existing or (order.get("wx_order_id") and order.get("wx_order_id") != wx_order_id):
        audit(conn, SOURCE, None, "billing_order_conflict", "billing_orders", order.get("id"),
              {"orderNo": order.get("order_no")}, workspace_id=order.get("workspace_id"))
        raise BusinessError("平台单号与订单不匹配")


def _check_identity(conn, order: dict, provider: dict) -> None:
    if provider.get("openid") != order.get("created_by"):
        raise BusinessError("支付用户与下单用户不一致")
    if provider.get("env") != 0 or int(order.get("env") or 0) != 0:
        raise BusinessError("支付环境不一致")
    _check_wx_order(conn, order, provider.get("wx_order_id"))


def _check_goods(order: dict, provider: dict) -> None:
    expected = (
        (provider.get("product_id"), order.get("product_id"), "道具"),
        (provider.get("attach"), order.get("attach"), "透传数据"),
        (int(provider.get("quantity") or 0), int(order.get("months") or 0), "购买数量"),
        (int(provider.get("unit_price_fen") or 0), int(order.get("unit_price_fen") or 0), "道具单价"),
        (int(provider.get("total_amount_fen") or 0), int(order.get("total_amount_fen") or 0), "实付金额"),
    )
    if any(actual != wanted for actual, wanted, _ in expected):
        raise BusinessError("支付商品、数量或金额与订单不一致")
    order_amount = provider.get("order_amount_fen")
    if order_amount is not None and int(order_amount) != int(order.get("total_amount_fen") or 0):
        raise BusinessError("平台订单金额与本地订单不一致")


def _provider_patch(provider: dict) -> dict:
    return {key: provider.get(key) for key in (
        "provider_status", "order_type", "wx_order_id", "channel_order_id", "wxpay_order_id",
    ) if key in provider}


def deliver_order(conn, order_no: str, provider: dict) -> dict:
    order = _locked_order(conn, order_no)
    _check_identity(conn, order, provider)
    _check_goods(order, provider)
    if not provider.get("wx_order_id") or not provider.get("paid_at"):
        raise BusinessError("平台订单缺少平台单号或支付时间")
    if order.get("status") in ("delivered", "refunded"):
        patch = _provider_patch(provider)
        patch.update({"last_query_at": provider.get("last_query_at"),
                      "next_query_at": None, "refund_processing_at": None,
                      "sync_error": None, "updated_at": db.now_iso()})
        if provider.get("provider_status") == 4 and not order.get("provider_notified_at"):
            patch["provider_notified_at"] = provider.get("provide_at") or db.now_iso()
        db.update(conn, "billing_orders", order["id"], patch)
        return _reload_order(conn, order["id"])
    if order.get("status") != "pending":
        raise BusinessError("已关闭订单不能发货")

    _lock_workspace(conn, order["workspace_id"])
    _ensure_baseline(conn, order["workspace_id"])
    now = db.now_iso()
    db.update(conn, "billing_orders", order["id"], dict(
        _provider_patch(provider),
        status="delivered",
        paid_amount_fen=int(provider.get("total_amount_fen") or 0),
        paid_at=provider.get("paid_at"),
        delivered_at=now,
        provider_notified_at=(provider.get("provide_at") or now)
            if provider.get("provider_status") == 4 else None,
        last_query_at=provider.get("last_query_at"),
        next_query_at=None,
        sync_error=None,
        updated_at=now,
    ))
    recalculate_subscription(conn, order["workspace_id"])
    audit(conn, SOURCE, None, "billing_order_delivered", "billing_orders", order["id"],
          {"orderNo": order_no, "plan": order.get("plan_code"),
           "months": order.get("months"), "amountFen": order.get("total_amount_fen")},
          workspace_id=order["workspace_id"])
    return _reload_order(conn, order["id"])


def close_order(conn, order_no: str, provider: dict) -> dict:
    order = _locked_order(conn, order_no)
    _check_identity(conn, order, provider)
    if order.get("status") == "pending":
        now = db.now_iso()
        db.update(conn, "billing_orders", order["id"], dict(
            _provider_patch(provider), status="closed", closed_at=now,
            last_query_at=provider.get("last_query_at"), next_query_at=None,
            sync_error=None, updated_at=now,
        ))
        audit(conn, SOURCE, None, "billing_order_closed", "billing_orders", order["id"],
              {"orderNo": order_no}, workspace_id=order["workspace_id"])
    elif order.get("status") == "delivered":
        message = "平台订单已关闭但本地已发货，需人工核对"
        db.update(conn, "billing_orders", order["id"], {
            "provider_status": 6, "sync_error": message, "next_query_at": None,
            "last_query_at": provider.get("last_query_at"), "updated_at": db.now_iso(),
        })
        logger.error("virtual payment close conflict order_no=%s", order_no)
    return _reload_order(conn, order["id"])


def refund_order(conn, order_no: str, provider: dict, completed: bool) -> dict:
    order = _locked_order(conn, order_no)
    _check_identity(conn, order, provider)
    now = db.now_iso()
    if not completed:
        if order.get("status") == "delivered":
            db.update(conn, "billing_orders", order["id"], {
                "provider_status": 5, "refund_processing_at": now,
                "last_query_at": provider.get("last_query_at"),
                "next_query_at": _next_query(), "updated_at": now,
            })
        return _reload_order(conn, order["id"])
    if order.get("status") == "refunded":
        return order

    refund_fee = int(provider.get("refund_fee") or 0)
    paid_fee = int(order.get("paid_amount_fen") or order.get("total_amount_fen") or 0)
    if order.get("status") != "delivered" or refund_fee != paid_fee:
        message = "部分退款或退款金额不一致，需人工核对"
        db.update(conn, "billing_orders", order["id"], {
            "provider_status": 8, "refund_amount_fen": refund_fee,
            "refund_exception": message, "last_query_at": provider.get("last_query_at"),
            "next_query_at": None, "updated_at": now,
        })
        audit(conn, SOURCE, None, "billing_refund_exception", "billing_orders", order["id"],
              {"orderNo": order_no, "refundFen": refund_fee, "paidFen": paid_fee},
              workspace_id=order["workspace_id"])
        logger.error("billing refund exception order_no=%s refund_fee=%s paid_fee=%s",
                     order_no, refund_fee, paid_fee)
        return _reload_order(conn, order["id"])

    _lock_workspace(conn, order["workspace_id"])
    db.update(conn, "billing_orders", order["id"], dict(
        _provider_patch(provider), status="refunded", provider_status=8,
        refund_amount_fen=refund_fee, refunded_at=provider.get("paid_at") or now,
        refund_processing_at=None, refund_exception=None,
        last_query_at=provider.get("last_query_at"), next_query_at=None,
        sync_error=None, updated_at=now,
    ))
    recalculate_subscription(conn, order["workspace_id"])
    audit(conn, SOURCE, None, "billing_order_refunded", "billing_orders", order["id"],
          {"orderNo": order_no, "refundFen": refund_fee},
          workspace_id=order["workspace_id"])
    return _reload_order(conn, order["id"])


def apply_provider_order(conn, order_no: str, provider: dict) -> dict:
    status = int(provider.get("provider_status") or 0)
    if status in DELIVERABLE_STATUSES:
        return deliver_order(conn, order_no, provider)
    if status == 6:
        return close_order(conn, order_no, provider)
    if status == 5:
        return refund_order(conn, order_no, provider, completed=False)
    if status == 8:
        return refund_order(conn, order_no, provider, completed=True)
    order = _locked_order(conn, order_no)
    _check_identity(conn, order, provider)
    db.update(conn, "billing_orders", order["id"], dict(
        _provider_patch(provider), last_query_at=provider.get("last_query_at"),
        next_query_at=_next_query(), sync_error=None, updated_at=db.now_iso(),
    ))
    return _reload_order(conn, order["id"])


def provider_from_query(order_no: str, openid: str, result: dict) -> dict:
    raw = result.get("order") or {}
    if raw.get("order_id") != order_no:
        raise BusinessError("平台返回订单号不一致")
    meta = raw.get("biz_meta") or {}
    if isinstance(meta, str):
        try:
            meta = json.loads(meta) if meta else {}
        except ValueError:
            raise BusinessError("平台订单透传信息无法解析")
    env_type = raw.get("env_type")
    env = 0 if env_type == 1 else 1 if env_type == 2 else None
    return {
        "openid": openid,
        "env": env,
        "provider_status": raw.get("status"),
        "order_type": raw.get("order_type"),
        "wx_order_id": raw.get("wx_order_id"),
        "channel_order_id": raw.get("channel_order_id"),
        "wxpay_order_id": raw.get("wxpay_order_id"),
        "product_id": meta.get("productId"),
        "quantity": meta.get("buyQuantity"),
        "unit_price_fen": meta.get("goodsPrice"),
        "attach": meta.get("attach"),
        "total_amount_fen": raw.get("paid_fee"),
        "order_amount_fen": raw.get("order_fee"),
        "refund_fee": raw.get("refund_fee"),
        "paid_at": _from_timestamp(raw.get("paid_time")),
        "provide_at": _from_timestamp(raw.get("provide_time")),
        "last_query_at": db.now_iso(),
    }


def provider_from_delivery_event(event: dict) -> dict:
    pay = event.get("WeChatPayInfo") or {}
    goods = event.get("GoodsInfo") or {}
    env_value = event.get("Env")
    if env_value is None:
        raise BusinessError("发货推送字段格式不正确")
    try:
        quantity = int(goods.get("Quantity") or 0)
        original = int(goods.get("OrigPrice") or 0)
        actual = int(goods.get("ActualPrice") or 0)
        env = int(env_value)
    except (TypeError, ValueError):
        raise BusinessError("发货推送字段格式不正确")
    return {
        "openid": event.get("OpenId"),
        "env": env,
        "provider_status": 2,
        "order_type": 0 if pay else 7,
        "wx_order_id": pay.get("MchOrderNo"),
        "wxpay_order_id": pay.get("TransactionId"),
        "product_id": goods.get("ProductId"),
        "quantity": quantity,
        "unit_price_fen": original,
        "attach": goods.get("Attach"),
        "total_amount_fen": actual,
        "order_amount_fen": original * quantity,
        "paid_at": _from_timestamp(pay.get("PaidTime")),
    }


def _notify_if_needed(order: dict) -> bool:
    if not (order.get("status") == "delivered"
            and order.get("provider_status") in (2, 3)
            and not order.get("provider_notified_at")):
        return False
    try:
        wechat.notify_provide_goods(order["order_no"], order.get("wx_order_id"))
    except BusinessError:
        logger.warning("notify_provide_goods failed order_no=%s", order.get("order_no"))
        _record_sync_error(order["order_no"], "平台发货回执失败，将自动重试")
        return False
    with db.connection() as conn:
        now = db.now_iso()
        db.execute(conn, "UPDATE `billing_orders` SET `provider_notified_at` = %s, "
                   "`next_query_at` = NULL, `sync_error` = NULL, `updated_at` = %s "
                   "WHERE `id` = %s AND `status` = 'delivered'",
                   (now, now, order["id"]))
    return True


def _record_sync_error(order_no: str, message: str) -> None:
    with db.connection() as conn:
        db.execute(conn, "UPDATE `billing_orders` SET `last_query_at` = %s, "
                   "`next_query_at` = %s, `sync_error` = %s, `updated_at` = %s "
                   "WHERE `order_no` = %s",
                   (db.now_iso(), _next_query(), message[:255], db.now_iso(), order_no))


def _query_and_apply(order_no: str) -> dict:
    with db.connection() as conn:
        order = get_order_by_no(conn, order_no)
        if not order:
            raise BusinessError("订单不存在")
        openid = order["created_by"]
    try:
        result = wechat.query_order(openid, order_no)
        provider = provider_from_query(order_no, openid, result)
    except BusinessError as exc:
        _record_sync_error(order_no, str(exc))
        raise
    try:
        with db.connection() as conn:
            updated = apply_provider_order(conn, order_no, provider)
    except BusinessError as exc:
        _record_sync_error(order_no, str(exc))
        raise
    _notify_if_needed(updated)
    return updated


def handle_notification(event: dict) -> dict:
    """处理已验签解密的事件；返回是否应让微信重试。"""
    name = str(event.get("Event") or "")
    order_no = str(event.get("OutTradeNo") or "").strip()
    if name not in ("xpay_goods_deliver_notify", "xpay_refund_notify",
                    "xpay_subscribe_ios_refund_query_notify"):
        return {"retry": False}
    if not order_no:
        raise BusinessError("支付推送缺少业务订单号")
    if name == "xpay_subscribe_ios_refund_query_notify":
        with db.connection() as conn:
            order = get_order_by_no(conn, order_no)
            if order:
                audit(conn, SOURCE, None, "billing_refund_inquiry", "billing_orders", order["id"],
                      {"orderNo": order_no}, workspace_id=order["workspace_id"])
        return {"retry": False}
    if name == "xpay_refund_notify":
        _query_and_apply(order_no)  # 退款推送只触发查单，不直接按推送回收
        return {"retry": False}

    provider = provider_from_delivery_event(event)
    if not provider.get("wx_order_id") or not provider.get("paid_at"):
        _query_and_apply(order_no)  # iOS 等非微信渠道先查单补齐，失败让平台重试
        return {"retry": False}
    try:
        with db.connection() as conn:
            order = deliver_order(conn, order_no, provider)
    except BusinessError as exc:
        _record_sync_error(order_no, str(exc))
        raise
    _notify_if_needed(order)
    return {"retry": False}


def sync_due_orders(conn) -> dict:
    """每 5 分钟查单；网络失败只延后重试，绝不在本地强关订单。"""
    now = db.now_iso()
    rows = db.query(
        conn,
        "SELECT `order_no` FROM `billing_orders` WHERE "
        "(`next_query_at` IS NOT NULL AND `next_query_at` <= %s "
        "AND `status` IN ('pending', 'delivered')) OR "
        "(`status` = 'delivered' AND `provider_status` IN (2, 3) "
        "AND `provider_notified_at` IS NULL) "
        "ORDER BY `created_at` ASC, `order_no` ASC LIMIT %s",
        (now, config.PAY_QUERY_BATCH_SIZE),
    )
    summary = {"checked": 0, "delivered": 0, "closed": 0,
               "refunded": 0, "failed": 0}
    for row in rows:
        summary["checked"] += 1
        try:
            order = _query_and_apply(row["order_no"])
            if order.get("status") in summary:
                summary[order["status"]] += 1
        except Exception as exc:
            summary["failed"] += 1
            logger.warning("virtual payment query failed order_no=%s: %s",
                           row.get("order_no"), str(exc)[:160])
    return summary
