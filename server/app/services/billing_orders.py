"""套餐订单（P15）：个人微信收款码 + 人工审核开通。

约束：
- 没有微信支付商户号，不做官方支付回调与 JSAPI，渠道固定 `wechat_personal`；
- 订单状态机：pending（待支付）→ reviewing（待审核）→ approved / rejected，
  待支付超过 `PAY_ORDER_TTL_MINUTES` 的订单由调度改为 expired；
- 审核通过只在这里写入 `workspace_subscriptions`，续期口径：
  当前订阅仍生效则从原到期时间顺延，已过期或无订阅则从审核通过时间起算；
- 所有状态跃迁都用条件更新（WHERE status=...），重复点击不会重复开通或重复顺延。
"""
import calendar
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from .. import config, db
from . import billing

ORDER_STATUSES = ("pending", "reviewing", "approved", "rejected", "expired")
ORDER_CHANNEL = "wechat_personal"
ALLOWED_MONTHS = (1, 3, 6, 12)
SOURCE_TEXT = {
    "offline": "线下签约",
    "manual": "手动分配",
    "trial": "试用",
    "wechat_personal": "微信收款",
}


def _parse_iso(value) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _format(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z")


def _add_months(moment: datetime, months: int) -> datetime:
    """按自然月顺延，月末不足时取目标月最后一天。"""
    year = moment.year + (moment.month - 1 + months) // 12
    month = (moment.month - 1 + months) % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def gen_order_no() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return "BO" + stamp + secrets.token_hex(3).upper()


def get_order(conn, order_id: str) -> Optional[dict]:
    return db.get_doc(conn, "billing_orders", order_id)


def serialize(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "orderNo": row.get("order_no"),
        "workspaceId": row.get("workspace_id"),
        "workspaceCode": row.get("workspace_code"),
        "workspaceName": row.get("workspace_name"),
        "planCode": row.get("plan_code"),
        "planName": row.get("plan_name"),
        "months": int(row.get("months") or 0),
        "amount": float(row.get("amount") or 0),
        "status": row.get("status"),
        "channel": row.get("channel"),
        "proofText": row.get("proof_text"),
        "proofNote": row.get("proof_note"),
        "submittedAt": row.get("submitted_at"),
        "reviewedBy": row.get("reviewed_by"),
        "reviewedAt": row.get("reviewed_at"),
        "reviewNote": row.get("review_note"),
        "createdBy": row.get("created_by"),
        "createdAt": row.get("created_at"),
        "updatedAt": row.get("updated_at"),
        "expiresAt": row.get("expires_at"),
    }


def create_order(conn, workspace_id: str, plan: dict, months: int, actor: str) -> dict:
    """创建待支付订单；金额由套餐月费 × 月数计算，避免前端篡改。"""
    now = datetime.now(timezone.utc)
    amount = round(float(plan.get("price_month") or 0) * months, 2)
    order_id = db.insert(conn, "billing_orders", {
        "order_no": gen_order_no(),
        "workspace_id": workspace_id,
        "plan_code": plan.get("code"),
        "plan_name": plan.get("name"),
        "months": months,
        "amount": amount,
        "status": "pending",
        "channel": ORDER_CHANNEL,
        "created_by": actor,
        "created_at": _format(now),
        "updated_at": _format(now),
        "expires_at": _format(now + timedelta(minutes=config.PAY_ORDER_TTL_MINUTES)),
    })
    order = get_order(conn, order_id)
    if order is None:  # pragma: no cover - 刚插入的行必然可读
        raise RuntimeError("订单创建后读取失败")
    return order


def submit_proof(conn, order_id: str, proof_text: str,
                 proof_note: Optional[str]) -> int:
    """用户提交交易单号：仅 pending 可提交，条件更新防并发重复提交。"""
    now = db.now_iso()
    return db.execute(
        conn,
        "UPDATE `billing_orders` SET `status` = 'reviewing', `proof_text` = %s, "
        "`proof_note` = %s, `submitted_at` = %s, `updated_at` = %s "
        "WHERE `id` = %s AND `status` = 'pending'",
        (proof_text, proof_note, now, now, order_id),
    )


def _subscription_note(order: dict) -> str:
    return "订单 %s 审核通过开通 %d 个月" % (order.get("order_no"), int(order.get("months") or 0))


def _renew_subscription(conn, order: dict, actor: str) -> Optional[dict]:
    """审核通过后写入订阅：未过期顺延原到期时间，已过期/无订阅从当前时间起算。"""
    now = datetime.now(timezone.utc)
    current = billing.get_subscription(conn, order["workspace_id"])
    status = billing.resolve_status(current)

    base = now
    started_at = db.now_iso()
    seat_limit = None
    if current and status in ("active", "trial"):
        deadline = _parse_iso(billing.subscription_deadline(current))
        if deadline and deadline > now:
            base = deadline
        started_at = current.get("started_at") or started_at
        # 同套餐续费保留已设置的席位覆盖，换套餐则回到新套餐默认席位
        if current.get("plan_code") == order.get("plan_code"):
            seat_limit = current.get("seat_limit")

    return billing.save_subscription(conn, order["workspace_id"], {
        "plan_code": order.get("plan_code"),
        "status": "active",
        "seat_limit": seat_limit,
        "started_at": started_at,
        "expires_at": _format(_add_months(base, int(order.get("months") or 0))),
        "trial_ends_at": None,
        "source": ORDER_CHANNEL,
        "note": _subscription_note(order),
    }, actor)


def approve_order(conn, order: dict, actor: str, review_note: Optional[str]) -> Optional[dict]:
    """审核通过：先条件抢占订单，再写入订阅；返回订阅，抢占失败返回 None。"""
    now = db.now_iso()
    claimed = db.execute(
        conn,
        "UPDATE `billing_orders` SET `status` = 'approved', `reviewed_by` = %s, "
        "`reviewed_at` = %s, `review_note` = %s, `updated_at` = %s "
        "WHERE `id` = %s AND `status` = 'reviewing'",
        (actor, now, review_note, now, order["id"]),
    )
    if claimed == 0:
        return None
    return _renew_subscription(conn, order, actor)


def reject_order(conn, order_id: str, actor: str, review_note: Optional[str]) -> int:
    now = db.now_iso()
    return db.execute(
        conn,
        "UPDATE `billing_orders` SET `status` = 'rejected', `reviewed_by` = %s, "
        "`reviewed_at` = %s, `review_note` = %s, `updated_at` = %s "
        "WHERE `id` = %s AND `status` = 'reviewing'",
        (actor, now, review_note, now, order_id),
    )


def list_orders(conn, workspace_id: Optional[str] = None,
                status: Optional[str] = None, keyword: str = "",
                page: int = 0, size: int = 20) -> dict:
    """订单分页：传 workspace_id 为空间级，留空为平台级（需管理员权限）。"""
    sql = ("SELECT o.*, w.name AS workspace_name, w.workspace_code "
           "FROM `billing_orders` o JOIN `workspaces` w ON w.id = o.workspace_id")
    clauses = []
    args = []
    if workspace_id:
        clauses.append("o.`workspace_id` = %s")
        args.append(workspace_id)
    if status:
        clauses.append("o.`status` = %s")
        args.append(status)
    text = str(keyword or "").strip()
    if text:
        like = "%" + text + "%"
        clauses.append("(o.`order_no` LIKE %s OR o.`plan_name` LIKE %s "
                       "OR w.`name` LIKE %s OR w.`workspace_code` LIKE %s)")
        args.extend([like, like, like, like])
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY o.`created_at` DESC, o.`id` DESC"

    items = [serialize(row) for row in db.query(conn, sql, tuple(args))]
    total = len(items)
    start = page * size
    return {
        "items": items[start:start + size],
        "total": total,
        "page": page,
        "pageSize": size,
    }


def expire_orders(conn) -> dict:
    """调度作业：把超过支付时限仍待支付的订单关闭。"""
    now = db.now_iso()
    count = db.execute(
        conn,
        "UPDATE `billing_orders` SET `status` = 'expired', `updated_at` = %s "
        "WHERE `status` = 'pending' AND `expires_at` IS NOT NULL AND `expires_at` <= %s",
        (now, now),
    )
    return {"expired": count}
