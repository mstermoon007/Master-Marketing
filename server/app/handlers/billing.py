"""套餐、席位与订单（P13 / P15）。

action：getWorkspaceBilling / saveWorkspaceBilling / listBillingPlans /
        saveBillingPlan / listWorkspaceSubscriptions /
        listBillingOrders / createBillingOrder / submitBillingProof / reviewBillingOrder

权限：
- 读取：空间 owner/admin，或空间内团队 owner/manager（与 Web 后台准入边界一致）；
- 写入：仅空间 owner/admin，手动分配套餐、席位覆盖与到期时间，并写审计；
- 订单：空间 owner/admin 可下单与提交凭证；仅平台管理员可审核开通；
- 不接线上支付，个人收款码 + 人工审核，`source=wechat_personal` 标记订单开通。
"""
import re

from .. import config, db
from ..services import billing, billing_orders, org
from .common import (
    BusinessError,
    audit,
    is_platform_admin,
    require_platform_admin,
    require_workspace_role,
)
from .web import managed_workspaces

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$")
_PLAN_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
_MAX_NOTE = 255
_MAX_PRICE = 999999.99
_MAX_PROOF = 128


def _payment_info() -> dict:
    """个人微信收款码配置；未配置二维码时前端提示联系管理员。"""
    return {
        "channel": billing_orders.ORDER_CHANNEL,
        "personalQrUrl": config.PAY_PERSONAL_QR_URL,
        "payee": config.PAY_PERSONAL_ACCOUNT_NAME,
        "orderTtlMinutes": config.PAY_ORDER_TTL_MINUTES,
        "enabled": bool(config.PAY_PERSONAL_QR_URL),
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


def _iso_or_none(value, field):
    text = str(value or "").strip()
    if not text:
        return None
    if not _ISO_RE.fullmatch(text):
        raise BusinessError(field + "需为 ISO8601 UTC 时间")
    return text


def _plan_public(plan: dict) -> dict:
    return {
        "code": plan.get("code"),
        "name": plan.get("name"),
        "seatLimit": plan.get("seat_limit"),
        "features": billing.plan_features(plan),
        "priceMonth": float(plan.get("price_month") or 0),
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


def save_workspace_billing(conn, uid, p):
    workspace_id = _require_workspace_id(p)
    _, me = require_workspace_role(conn, uid, workspace_id)

    plan_code = str(p.get("planCode") or "").strip()
    plan = billing.get_plan(conn, plan_code)
    if not plan or plan.get("status") != "active":
        raise BusinessError("套餐不存在或已停用")

    status = str(p.get("status") or "active").strip()
    if status not in billing.SUB_STATUSES:
        raise BusinessError("订阅状态不合法")

    source = str(p.get("source") or "manual").strip()
    if source not in billing.SUB_SOURCES:
        raise BusinessError("订阅来源不合法")

    raw_limit = p.get("seatLimit")
    if raw_limit in (None, ""):
        seat_limit = None
    else:
        try:
            seat_limit = int(raw_limit)
        except (TypeError, ValueError):
            raise BusinessError("席位上限必须为正整数或留空")
        if seat_limit < 1:
            raise BusinessError("席位上限必须为正整数或留空")

    started_at = _iso_or_none(p.get("startedAt"), "开始时间") or db.now_iso()
    expires_at = _iso_or_none(p.get("expiresAt"), "到期时间")
    trial_ends_at = _iso_or_none(p.get("trialEndsAt"), "试用结束时间")
    if expires_at and expires_at < started_at:
        raise BusinessError("到期时间不能早于开始时间")
    if status == "trial" and not trial_ends_at:
        raise BusinessError("试用状态需填写试用结束时间")

    note = str(p.get("note") or "").strip()
    if len(note) > _MAX_NOTE:
        raise BusinessError("备注不能超过 %d 个字符" % _MAX_NOTE)

    saved = billing.save_subscription(conn, workspace_id, {
        "plan_code": plan_code,
        "status": status,
        "seat_limit": seat_limit,
        "started_at": started_at,
        "expires_at": expires_at,
        "trial_ends_at": trial_ends_at,
        "source": source,
        "note": note or None,
    }, uid)

    audit(conn, uid, None, "workspace_billing_update", "workspace_subscriptions",
          workspace_id,
          {"plan": plan_code, "status": status, "seatLimit": seat_limit,
           "expiresAt": expires_at, "by": me.get("role")},
          workspace_id=workspace_id)

    return {"billing": billing.workspace_billing(conn, workspace_id),
            "subscription": saved}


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


def save_billing_plan(conn, uid, p):
    require_platform_admin(uid)

    code = str(p.get("code") or "").strip().lower()
    if not _PLAN_CODE_RE.fullmatch(code):
        raise BusinessError("套餐编码需以小写字母开头，仅含小写字母、数字与下划线，长度 2-32")

    name = str(p.get("name") or "").strip()
    if not name:
        raise BusinessError("请输入套餐名称")
    if len(name) > 64:
        raise BusinessError("套餐名称不能超过 64 个字符")

    raw_limit = p.get("seatLimit")
    if raw_limit in (None, ""):
        seat_limit = None
    else:
        try:
            seat_limit = int(raw_limit)
        except (TypeError, ValueError):
            raise BusinessError("席位上限必须为正整数或留空")
        if seat_limit < 1:
            raise BusinessError("席位上限必须为正整数或留空")

    incoming = p.get("features")
    if incoming is None:
        incoming = []
    if not isinstance(incoming, list):
        raise BusinessError("权益列表格式不正确")
    features = []
    for item in incoming:
        feature = str(item or "").strip()
        if feature not in billing.FEATURE_CODES:
            raise BusinessError("未知权益：" + feature)
        if feature not in features:
            features.append(feature)

    try:
        price = round(float(p.get("priceMonth") or 0), 2)
    except (TypeError, ValueError):
        raise BusinessError("月费格式不正确")
    if not 0 <= price <= _MAX_PRICE:
        raise BusinessError("月费需在 0..%s 之间" % _MAX_PRICE)

    status = str(p.get("status") or "active").strip()
    if status not in billing.PLAN_STATUSES:
        raise BusinessError("套餐状态不合法")

    try:
        sort = int(p.get("sort") or 0)
    except (TypeError, ValueError):
        raise BusinessError("排序必须是整数")
    if not -9999 <= sort <= 9999:
        raise BusinessError("排序需在 -9999..9999 之间")

    existing = billing.get_plan(conn, code)
    if existing and status == "inactive":
        row = db.one(
            conn,
            "SELECT COUNT(*) AS c FROM `workspace_subscriptions` "
            "WHERE `plan_code` = %s AND `status` IN ('active', 'trial')",
            (code,),
        )
        if int((row or {}).get("c") or 0) > 0:
            raise BusinessError("该套餐仍有未结束的空间订阅，不能停用")

    now = db.now_iso()
    values = {
        "name": name,
        "seat_limit": seat_limit,
        "features": features,
        "price_month": price,
        "status": status,
        "sort": sort,
        "updated_at": now,
    }
    if existing:
        db.update(conn, "plans", existing["id"], values)
        plan_id = existing["id"]
    else:
        plan_id = db.insert(conn, "plans", dict(values, code=code, created_at=now))

    audit(conn, uid, None, "billing_plan_save", "plans", plan_id,
          {"code": code, "status": status, "seatLimit": seat_limit,
           "features": features})
    return {"plan": _plan_admin(billing.get_plan(conn, code), _plan_usage(conn))}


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
    return {
        "items": items[start:start + size],
        "total": len(items),
        "page": page,
        "pageSize": size,
    }


def _require_order_reader(conn, uid, workspace_id, platform_admin):
    """平台管理员可看任意空间订单；否则仅空间 owner/admin。"""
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
    result = billing_orders.list_orders(
        conn, workspace_id or None, status_filter or None,
        str(p.get("keyword") or "").strip(), page, size,
    )
    return result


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

    if round(float(plan.get("price_month") or 0) * months, 2) <= 0:
        raise BusinessError("该套餐未设置月费，暂不支持在线下单")

    order = billing_orders.create_order(conn, workspace_id, plan, months, uid)
    audit(conn, uid, None, "billing_order_create", "billing_orders", order["id"],
          {"plan": plan_code, "months": months,
           "amount": float(order.get("amount") or 0)},
          workspace_id=workspace_id)
    return {"order": billing_orders.serialize(order), "payment": _payment_info()}


def submit_billing_proof(conn, uid, p):
    order_id = str(p.get("orderId") or "").strip()
    if not order_id:
        raise BusinessError("缺少订单")
    order = billing_orders.get_order(conn, order_id)
    if not order:
        raise BusinessError("订单不存在")
    _require_order_reader(conn, uid, order["workspace_id"], is_platform_admin(uid))

    proof_text = str(p.get("proofText") or "").strip()
    if not proof_text:
        raise BusinessError("请输入微信交易单号")
    if len(proof_text) > _MAX_PROOF:
        raise BusinessError("交易单号不能超过 %d 个字符" % _MAX_PROOF)
    proof_note = str(p.get("proofNote") or "").strip()
    if len(proof_note) > _MAX_NOTE:
        raise BusinessError("备注不能超过 %d 个字符" % _MAX_NOTE)
    if order.get("status") != "pending":
        raise BusinessError("当前订单状态不可提交支付凭证")

    updated = billing_orders.submit_proof(conn, order_id, proof_text, proof_note or None)
    if updated == 0:
        raise BusinessError("订单状态已变化，请刷新后重试")

    audit(conn, uid, None, "billing_order_submit", "billing_orders", order_id,
          {"proof": proof_text}, workspace_id=order["workspace_id"])
    return {"order": billing_orders.serialize(billing_orders.get_order(conn, order_id))}


def review_billing_order(conn, uid, p):
    require_platform_admin(uid)

    order_id = str(p.get("orderId") or "").strip()
    if not order_id:
        raise BusinessError("缺少订单")
    order = billing_orders.get_order(conn, order_id)
    if not order:
        raise BusinessError("订单不存在")
    if order.get("status") != "reviewing":
        raise BusinessError("该订单不在待审核状态")

    review_note = str(p.get("reviewNote") or "").strip()
    if len(review_note) > _MAX_NOTE:
        raise BusinessError("审核备注不能超过 %d 个字符" % _MAX_NOTE)

    approve = bool(p.get("approve"))
    if approve:
        subscription = billing_orders.approve_order(
            conn, order, uid, review_note or None)
        if subscription is None:
            raise BusinessError("订单状态已变化，请刷新后重试")
        audit(conn, uid, None, "billing_order_approve", "billing_orders", order_id,
              {"plan": order.get("plan_code"), "months": order.get("months")},
              workspace_id=order["workspace_id"])
        return {
            "order": billing_orders.serialize(billing_orders.get_order(conn, order_id)),
            "billing": billing.workspace_billing(conn, order["workspace_id"]),
        }

    if not review_note:
        raise BusinessError("驳回时请填写原因")
    updated = billing_orders.reject_order(conn, order_id, uid, review_note)
    if updated == 0:
        raise BusinessError("订单状态已变化，请刷新后重试")
    audit(conn, uid, None, "billing_order_reject", "billing_orders", order_id,
          {"note": review_note}, workspace_id=order["workspace_id"])
    return {"order": billing_orders.serialize(billing_orders.get_order(conn, order_id))}


HANDLERS = {
    "getWorkspaceBilling": get_workspace_billing,
    "saveWorkspaceBilling": save_workspace_billing,
    "listBillingPlans": list_billing_plans,
    "saveBillingPlan": save_billing_plan,
    "listWorkspaceSubscriptions": list_workspace_subscriptions,
    "listBillingOrders": list_billing_orders,
    "createBillingOrder": create_billing_order,
    "submitBillingProof": submit_billing_proof,
    "reviewBillingOrder": review_billing_order,
}
