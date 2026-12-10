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
from . import expected, notify

DEFAULT_PLAN_CODE = "free"
EXPIRY_REMIND_DAYS = 7

PLAN_STATUSES = ("active", "inactive")
SUB_STATUSES = ("active", "trial", "expired", "suspended")
SUB_SOURCES = ("offline", "manual", "trial", "wechat_virtual")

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


def get_subscription(conn, workspace_id: Optional[str], for_update: bool = False) -> Optional[dict]:
    if not workspace_id:
        return None
    sql = "SELECT * FROM `workspace_subscriptions` WHERE `workspace_id` = %s LIMIT 1"
    if for_update:
        sql += " FOR UPDATE"
    return db.row_to_dict(db.one(conn, sql, (workspace_id,)), "workspace_subscriptions")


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


def subscription_deadline(sub: Optional[dict]):
    """订阅的实际截止时间：试用看 trial_ends_at，其余看 expires_at。"""
    if not sub:
        return None
    if str(sub.get("status") or "") == "trial":
        return sub.get("trial_ends_at") or sub.get("expires_at")
    return sub.get("expires_at")


def deadline_day(sub: Optional[dict]) -> Optional[str]:
    """把截止时间换算成东八区业务日期，便于做「还剩几天」与提醒去重。"""
    moment = _parse_iso(subscription_deadline(sub))
    if not moment:
        return None
    return moment.astimezone(expected.SHANGHAI).strftime("%Y-%m-%d")


def days_left(sub: Optional[dict], today: Optional[str] = None) -> Optional[int]:
    day = deadline_day(sub)
    if not day:
        return None
    base = today or expected.local_today()
    try:
        return (datetime.strptime(day, "%Y-%m-%d")
                - datetime.strptime(base, "%Y-%m-%d")).days
    except ValueError:
        return None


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
    remain_days = days_left(sub)
    expiring_soon = bool(
        status in ("active", "trial") and remain_days is not None
        and 0 <= remain_days <= EXPIRY_REMIND_DAYS
    )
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
        "expiresInDays": remain_days,
        "expiringSoon": expiring_soon,
    }


def manager_uids(conn, workspace_id: str) -> list:
    """到期提醒收件人：空间 owner_uid + 状态正常的 owner/admin 空间成员。"""
    workspace = db.get_doc(conn, "workspaces", workspace_id)
    rows = db.query(
        conn,
        "SELECT `user_id` FROM `workspace_members` "
        "WHERE `workspace_id` = %s AND `status` = 'active' "
        "AND `role` IN ('owner', 'admin')",
        (workspace_id,),
    )
    uids = [workspace.get("owner_uid")] if workspace else []
    uids.extend(row.get("user_id") for row in rows)
    out = []
    for uid in uids:
        if uid and uid not in out:
            out.append(uid)
    return out


def list_expiring(conn, days: int = EXPIRY_REMIND_DAYS,
                  today: Optional[str] = None) -> list:
    """返回未来 N 天内到期（含当天）且仍生效的订阅。"""
    base = today or expected.local_today()
    status_now = None
    if today:
        # 显式业务日期用于回放或测试时，状态与剩余天数必须共用同一时点。
        status_now = datetime.strptime(today, "%Y-%m-%d").replace(
            tzinfo=expected.SHANGHAI,
        ).astimezone(timezone.utc)
    rows = db.query(
        conn,
        "SELECT s.*, w.name AS workspace_name, w.workspace_code "
        "FROM `workspace_subscriptions` s "
        "JOIN `workspaces` w ON w.id = s.workspace_id "
        "ORDER BY s.workspace_id ASC",
    )
    out = []
    for row in rows:
        status = resolve_status(row, status_now)
        if status not in ("active", "trial"):
            continue
        remain = days_left(row, base)
        if remain is None or remain < 0 or remain > days:
            continue
        day = deadline_day(row)
        out.append({
            "workspaceId": row.get("workspace_id"),
            "workspaceCode": row.get("workspace_code"),
            "workspaceName": row.get("workspace_name"),
            "planCode": row.get("plan_code"),
            "status": status,
            "expiresAt": subscription_deadline(row),
            "deadlineDay": day,
            "daysLeft": remain,
        })
    return out


def run_expiry_reminders(conn, today: Optional[str] = None,
                         days: int = EXPIRY_REMIND_DAYS) -> dict:
    """每日本调度：对 N 天内到期的空间，给 owner/admin 发套餐到期提醒。

    去重键为 (user, subscription_expiry, workspace, 截止日期)：
    即使调度当天失败、次日重跑，同一截止日只会成功入队一次。
    """
    summary = {"checked": 0, "sent": 0, "skipped": 0,
               "duplicate": 0, "failed": 0}
    for item in list_expiring(conn, days, today):
        summary["checked"] += 1
        period_key = "sub_" + str(item.get("deadlineDay") or "")
        for uid in manager_uids(conn, item["workspaceId"]):
            result = notify.notify_user(
                conn, uid, notify.SUBSCRIPTION_EXPIRY, period_key,
                item.get("workspaceName") or "", "套餐即将到期",
                item.get("deadlineDay") or "", count=item.get("daysLeft"),
                workspace_id=item["workspaceId"],
            )
            status = result.get("status")
            if status in summary:
                summary[status] += 1
    return summary


def save_subscription(conn, workspace_id: str, values: dict, actor: Optional[str]) -> Optional[dict]:
    """按 workspace_id 幂等写入订阅（存在更新，不存在插入）。"""
    now = db.now_iso()
    payload = dict(values)
    payload["updated_at"] = now
    existing = get_subscription(conn, workspace_id, for_update=True)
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
