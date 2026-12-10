"""P13/P14 套餐只读视图与 P16 小程序虚拟支付下单。

Web 仅保留套餐、订阅和订单读取；下单与本人订单轮询仅小程序令牌可用。
权益只由支付推送/查单在服务端内部写入，不提供人工分配、套餐编辑或审核入口。
"""
from .. import auth, config, db
from ..services import billing, billing_orders, org, wechat
from .common import (
    BusinessError,
    audit,
    is_platform_admin,
    require_platform_admin,
    require_workspace_role,
)
from .web import managed_workspaces


def _payment_info() -> dict:
    return {
        "mode": "short_series_goods",
        "env": 0,
        "months": list(billing_orders.ALLOWED_MONTHS),
        "enabled": wechat.payment_enabled(),
    }


def _require_reader(conn, uid, workspace_id):
    workspace = org.get_workspace(conn, workspace_id)
    if not workspace:
        raise BusinessError("工作空间不存在")
    if not any(ws.get("id") == workspace_id for ws in managed_workspaces(conn, uid)):
        raise BusinessError("需要空间管理员或团队负责人权限")
    return workspace


def _require_workspace_id(payload) -> str:
    workspace_id = str(payload.get("workspaceId") or "").strip()
    if not workspace_id:
        raise BusinessError("缺少工作空间")
    return workspace_id


def _plan_public(plan: dict) -> dict:
    try:
        price_fen = billing_orders.price_fen(plan)
    except BusinessError:
        price_fen = 0
    return {
        "code": plan.get("code"),
        "name": plan.get("name"),
        "seatLimit": plan.get("seat_limit"),
        "features": billing.plan_features(plan),
        "priceMonth": float(plan.get("price_month") or 0),
        "priceMonthFen": price_fen,
        "productConfigured": bool(config.PAY_PRODUCT_MAP.get(plan.get("code"))),
        "sort": plan.get("sort"),
    }


def get_workspace_billing(conn, uid, p):
    workspace_id = _require_workspace_id(p)
    _require_reader(conn, uid, workspace_id)
    return {
        "billing": billing.workspace_billing(conn, workspace_id),
        "plans": [_plan_public(plan) for plan in billing.list_plans(conn)],
        "platformAdmin": is_platform_admin(uid),
        "payment": _payment_info(),
    }


def _plan_usage(conn) -> dict:
    rows = db.query(
        conn,
        "SELECT `plan_code`, COUNT(*) AS c FROM `workspace_subscriptions` "
        "GROUP BY `plan_code`",
    )
    return {row.get("plan_code"): int(row.get("c") or 0) for row in rows}


def _plan_admin(plan: dict, usage: dict) -> dict:
    out = _plan_public(plan)
    out["status"] = plan.get("status")
    out["usageCount"] = usage.get(plan.get("code"), 0)
    return out


def list_billing_plans(conn, uid, _p):
    require_platform_admin(uid)
    usage = _plan_usage(conn)
    return {
        "plans": [_plan_admin(plan, usage)
                  for plan in billing.list_plans(conn, include_inactive=True)],
        "features": list(billing.FEATURE_CODES),
    }


def _page_params(payload):
    try:
        page = int(payload.get("page") or 0)
    except (TypeError, ValueError):
        page = 0
    try:
        size = int(payload.get("pageSize") or 20)
    except (TypeError, ValueError):
        size = 20
    return max(0, page), max(1, min(size, 100))


def list_workspace_subscriptions(conn, uid, p):
    require_platform_admin(uid)
    status_filter = str(p.get("status") or "").strip()
    if status_filter and status_filter not in billing.SUB_STATUSES:
        raise BusinessError("订阅状态不合法")
    plan_filter = str(p.get("planCode") or "").strip()
    keyword = str(p.get("keyword") or "").strip().lower()
    rows = db.query(
        conn,
        "SELECT w.id AS workspace_id, w.workspace_code, w.name AS workspace_name, "
        "s.id AS subscription_id, s.plan_code, s.status AS sub_status, "
        "s.seat_limit, s.started_at, s.expires_at, s.trial_ends_at, s.source "
        "FROM `workspaces` w "
        "LEFT JOIN `workspace_subscriptions` s ON s.workspace_id = w.id "
        "ORDER BY w.created_at ASC, w.id ASC",
    )
    plans = {plan.get("code"): plan
             for plan in billing.list_plans(conn, include_inactive=True)}
    seat_rows = db.query(
        conn,
        "SELECT t.`workspace_id`, COUNT(DISTINCT m.`user_id`) AS c "
        "FROM `members` m JOIN `teams` t ON t.`team_id` = m.`team_id` "
        "WHERE m.`status` = 'active' AND m.`left_at` IS NULL "
        "GROUP BY t.`workspace_id`",
    )
    seats = {row.get("workspace_id"): int(row.get("c") or 0) for row in seat_rows}
    items = []
    for row in rows:
        workspace_id = row.get("workspace_id")
        name = row.get("workspace_name") or ""
        code = row.get("workspace_code") or ""
        if keyword and keyword not in (name + " " + code).lower():
            continue
        sub = None
        if row.get("subscription_id"):
            sub = {
                "status": row.get("sub_status"),
                "seat_limit": row.get("seat_limit"),
                "expires_at": row.get("expires_at"),
                "trial_ends_at": row.get("trial_ends_at"),
            }
        plan_code = row.get("plan_code") or billing.DEFAULT_PLAN_CODE
        if plan_filter and plan_code != plan_filter:
            continue
        plan = plans.get(plan_code) or plans.get(billing.DEFAULT_PLAN_CODE)
        status = billing.resolve_status(sub)
        if status_filter and status != status_filter:
            continue
        remain = billing.days_left(sub)
        limit = billing.effective_seat_limit(sub, plan)
        items.append({
            "workspaceId": workspace_id,
            "workspaceCode": code,
            "workspaceName": name,
            "planCode": plan_code,
            "planName": (plan or {}).get("name") or plan_code,
            "status": status,
            "source": (sub or {}).get("source"),
            "seatLimit": limit,
            "seatsUsed": seats.get(workspace_id, 0),
            "startedAt": (sub or {}).get("started_at"),
            "expiresAt": billing.subscription_deadline(sub),
            "expiresInDays": remain,
            "expiringSoon": bool(
                status in ("active", "trial") and remain is not None
                and 0 <= remain <= billing.EXPIRY_REMIND_DAYS
            ),
        })
    page, size = _page_params(p)
    start = page * size
    return {"items": items[start:start + size], "total": len(items),
            "page": page, "pageSize": size}


def _require_order_reader(conn, uid, workspace_id, platform_admin):
    if not platform_admin:
        require_workspace_role(conn, uid, workspace_id)
    elif not org.get_workspace(conn, workspace_id):
        raise BusinessError("工作空间不存在")


def list_billing_orders(conn, uid, p):
    workspace_id = str(p.get("workspaceId") or "").strip()
    status_filter = str(p.get("status") or "").strip()
    if status_filter and status_filter not in billing_orders.ORDER_STATUSES:
        raise BusinessError("订单状态不合法")
    if workspace_id:
        _require_order_reader(conn, uid, workspace_id, is_platform_admin(uid))
    else:
        require_platform_admin(uid)
    page, size = _page_params(p)
    return billing_orders.list_orders(
        conn, workspace_id or None, status_filter or None,
        str(p.get("keyword") or "").strip(), page, size,
    )


def create_billing_order(conn, uid, p):
    workspace_id = _require_workspace_id(p)
    require_workspace_role(conn, uid, workspace_id)
    plan_code = str(p.get("planCode") or "").strip()
    plan = billing.get_plan(conn, plan_code)
    if not plan or plan.get("status") != "active":
        raise BusinessError("套餐不存在或已停用")
    try:
        months = int(p.get("months") or 0)
    except (TypeError, ValueError):
        months = 0
    if months not in billing_orders.ALLOWED_MONTHS:
        raise BusinessError("购买月数仅支持 1 / 3 / 6 / 12 个月")
    billing_orders.price_fen(plan)
    billing_orders.product_id(plan_code)
    wechat.require_payment_config()

    login_code = str(p.get("loginCode") or "").strip()
    try:
        identity = auth.code2session(login_code, include_session_key=True)
    except auth.AuthError as exc:
        raise BusinessError(str(exc))
    if identity.get("openid") != uid:
        raise BusinessError("支付登录态与当前账号不一致，请重新登录")
    order = billing_orders.create_order(conn, workspace_id, plan, months, uid)
    pay_data = wechat.build_payment_data(order, identity["session_key"])
    audit(conn, uid, None, "billing_order_create", "billing_orders", order["id"],
          {"plan": plan_code, "months": months,
           "amountFen": order.get("total_amount_fen")}, workspace_id=workspace_id)
    return {"order": billing_orders.serialize(order), "payData": pay_data}


def get_billing_order(conn, uid, p):
    order_id = str(p.get("orderId") or "").strip()
    if not order_id:
        raise BusinessError("缺少订单")
    order = billing_orders.get_order(conn, order_id)
    if not order:
        raise BusinessError("订单不存在")
    if order.get("created_by") != uid:
        raise BusinessError("只能查询本人创建的订单")
    return {"order": billing_orders.serialize(order)}


HANDLERS = {
    "getWorkspaceBilling": get_workspace_billing,
    "listBillingPlans": list_billing_plans,
    "listWorkspaceSubscriptions": list_workspace_subscriptions,
    "listBillingOrders": list_billing_orders,
    "createBillingOrder": create_billing_order,
    "getBillingOrder": get_billing_order,
}
