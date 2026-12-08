"""套餐与空间订阅（P13）：收费基础设施的单点实现。

约束：
- 套餐目录以 `plans` 为准，空间订阅以 `workspace_subscriptions` 为准；
- 空间没有订阅记录时回退 `free` 套餐，存量空间由 P13 迁移回填 `legacy`；
- 席位用量按「空间内各团队 status=active 成员的 user_id 去重」统计，一人多团队只占 1 席；
- 权益只做读取与判定，不在此层改变任何业务行为。
"""
from datetime import datetime, timezone
from typing import Optional

from .. import db

DEFAULT_PLAN_CODE = "free"

PLAN_STATUSES = ("active", "inactive")
SUB_STATUSES = ("active", "trial", "expired", "suspended")
SUB_SOURCES = ("offline", "manual", "trial")

# 权益编码：套餐 features 数组里的取值，供后续按能力放行
FEATURE_CODES = (
    "teams", "members", "templates", "entries", "tasks", "notifications",
    "analysis", "compare", "export", "audit", "banners", "api",
)


def _parse_iso(value) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def list_plans(conn, include_inactive: bool = False) -> list:
    sql = "SELECT * FROM `plans`"
    if not include_inactive:
        sql += " WHERE `status` = 'active'"
    sql += " ORDER BY `sort` ASC, `code` ASC"
    return db.rows_to_dicts(db.query(conn, sql), "plans")


def get_plan(conn, code: Optional[str]) -> Optional[dict]:
    if not code:
        return None
    return db.get_doc_by_field(conn, "plans", "code", code)


def get_subscription(conn, workspace_id: Optional[str]) -> Optional[dict]:
    if not workspace_id:
        return None
    return db.get_doc_by_field(conn, "workspace_subscriptions", "workspace_id", workspace_id)


def resolve_status(sub: Optional[dict], now: Optional[datetime] = None) -> str:
    """把存储状态与到期时间合成实际状态：过期时间为空表示长期有效。"""
    if not sub:
        return "active"
    status = str(sub.get("status") or "active")
    if status in ("expired", "suspended"):
        return status
    moment = now or datetime.now(timezone.utc)
    deadline = None
    if status == "trial":
        deadline = _parse_iso(sub.get("trial_ends_at")) or _parse_iso(sub.get("expires_at"))
    else:
        deadline = _parse_iso(sub.get("expires_at"))
    if deadline and moment > deadline:
        return "expired"
    return status


def effective_seat_limit(sub: Optional[dict], plan: Optional[dict]) -> Optional[int]:
    """空间覆盖优先，其次套餐默认；两者都为空表示不限席位。"""
    override = (sub or {}).get("seat_limit")
    if override is not None:
        return int(override)
    plan_limit = (plan or {}).get("seat_limit")
    return int(plan_limit) if plan_limit is not None else None


def plan_features(plan: Optional[dict]) -> list:
    features = (plan or {}).get("features")
    return list(features) if isinstance(features, list) else []


def seats_used(conn, workspace_id: str) -> int:
    """空间内活跃成员去重后的席位数（一人多团队只算一次）。"""
    row = db.one(
        conn,
        "SELECT COUNT(DISTINCT m.user_id) AS c FROM `members` m "
        "JOIN `teams` t ON t.team_id = m.team_id "
        "WHERE t.workspace_id = %s AND m.status = 'active' AND m.left_at IS NULL",
        (workspace_id,),
    )
    return int((row or {}).get("c") or 0)


def _user_has_seat(conn, workspace_id: str, uid: Optional[str]) -> bool:
    if not uid:
        return False
    row = db.one(
        conn,
        "SELECT m.id FROM `members` m JOIN `teams` t ON t.team_id = m.team_id "
        "WHERE t.workspace_id = %s AND m.user_id = %s "
        "AND m.status = 'active' AND m.left_at IS NULL LIMIT 1",
        (workspace_id, uid),
    )
    return bool(row)


def _resolved(conn, workspace_id: str):
    sub = get_subscription(conn, workspace_id)
    plan = get_plan(conn, (sub or {}).get("plan_code") or DEFAULT_PLAN_CODE)
    if plan is None:
        plan = get_plan(conn, DEFAULT_PLAN_CODE)
    return sub, plan


def seat_error(conn, workspace_id: Optional[str], uid: Optional[str] = None) -> Optional[str]:
    """席位校验：已占席的用户直接放行；无上限返回 None；否则返回可展示的错误文案。"""
    if not workspace_id:
        return None
    sub, plan = _resolved(conn, workspace_id)
    limit = effective_seat_limit(sub, plan)
    if limit is None:
        return None
    if _user_has_seat(conn, workspace_id, uid):
        return None
    used = seats_used(conn, workspace_id)
    if used >= limit:
        plan_name = (plan or {}).get("name") or "当前套餐"
        return "席位已用尽（%s %d/%d），请联系空间管理员升级套餐" % (plan_name, used, limit)
    return None


def has_feature(conn, workspace_id: Optional[str], feature: str) -> bool:
    if not workspace_id:
        return False
    _, plan = _resolved(conn, workspace_id)
    return feature in plan_features(plan)


def workspace_billing(conn, workspace_id: str) -> dict:
    """管理端读取视图：套餐、订阅、实际状态、席位用量与权益。"""
    sub, plan = _resolved(conn, workspace_id)
    status = resolve_status(sub)
    limit = effective_seat_limit(sub, plan)
    used = seats_used(conn, workspace_id)
    features = plan_features(plan)
    return {
        "workspaceId": workspace_id,
        "plan": {
            "code": plan.get("code"),
            "name": plan.get("name"),
            "seatLimit": plan.get("seat_limit"),
            "features": features,
            "priceMonth": float(plan.get("price_month") or 0),
            "status": plan.get("status"),
        } if plan else None,
        "subscription": {
            "status": (sub or {}).get("status"),
            "source": (sub or {}).get("source"),
            "seatLimit": (sub or {}).get("seat_limit"),
            "startedAt": (sub or {}).get("started_at"),
            "expiresAt": (sub or {}).get("expires_at"),
            "trialEndsAt": (sub or {}).get("trial_ends_at"),
            "note": (sub or {}).get("note"),
            "updatedAt": (sub or {}).get("updated_at"),
        } if sub else None,
        "status": status,
        "seatLimit": limit,
        "seatsUsed": used,
        "seatRemaining": None if limit is None else max(limit - used, 0),
        "features": features,
        "expired": status == "expired",
    }


def save_subscription(conn, workspace_id: str, values: dict, actor: Optional[str]) -> Optional[dict]:
    """按 workspace_id 幂等写入订阅（存在更新，不存在插入）。"""
    now = db.now_iso()
    payload = dict(values)
    payload["updated_at"] = now
    existing = get_subscription(conn, workspace_id)
    if existing:
        db.update(conn, "workspace_subscriptions", existing["id"], payload)
    else:
        payload.update({
            "workspace_id": workspace_id,
            "created_by": actor,
            "created_at": now,
        })
        db.insert(conn, "workspace_subscriptions", payload)
    return get_subscription(conn, workspace_id)
