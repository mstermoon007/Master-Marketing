"""套餐与席位（P13）。

action：getWorkspaceBilling / saveWorkspaceBilling

权限：
- 读取：空间 owner/admin，或空间内团队 owner/manager（与 Web 后台准入边界一致）；
- 写入：仅空间 owner/admin，手动分配套餐、席位覆盖与到期时间，并写审计；
- 不接线上支付，`source` 用于区分线下签约（offline）、手动分配（manual）与试用（trial）。
"""
import re

from .. import db
from ..services import billing, org
from .common import BusinessError, audit, require_workspace_role
from .web import managed_workspaces

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$")
_MAX_NOTE = 255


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


HANDLERS = {
    "getWorkspaceBilling": get_workspace_billing,
    "saveWorkspaceBilling": save_workspace_billing,
}
