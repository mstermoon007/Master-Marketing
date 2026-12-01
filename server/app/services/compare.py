"""横向对比（B1）：多团队汇总。

约束：
- 指标与应提交口径一律复用 services.engine / services.expected，不另起口径；
- 权限范围由 services.org 统一判定：空间 owner/admin 可对比全空间（可按部门筛选），
  部门负责人只能对比本人负责的部门子树；团队管理员/普通成员无横向对比权限；
- 逐团队调用 engine.run，保持单团队分析任务原有幂等键不变；
- 空分母返回 null，不补零；团队顺序按名称/ID 确定性排序；
- 幂等键 = (workspace_id, scope_hash, period_start, period_end, rule_version)。
"""
import hashlib
import logging

from .. import db
from . import engine, org

logger = logging.getLogger("jinribao.compare")

MAX_COMPARE_TEAMS = 20
_STATUS_TEXT = {
    "running": "执行中",
    "success": "已完成",
    "partial": "部分失败",
    "failed": "失败",
}


class CompareError(Exception):
    """可安全展示给客户端的对比业务错误。"""


def _rate_text(rate):
    return "数据不足" if rate is None else "%.1f%%" % (rate * 100)


def _team_order(team):
    return (str(team.get("name") or ""), str(team.get("team_id") or ""))


def _department_subtree(departments, root_ids):
    roots = {r for r in root_ids if r}
    if not roots:
        return set()
    return {
        row["id"] for row in departments
        if roots & set(org.ancestor_ids(departments, row["id"]))
    }


def _scope_context(conn, uid, workspace_id):
    workspace_id = str(workspace_id or "").strip()
    if not workspace_id:
        raise CompareError("参数错误：workspaceId 缺失")
    workspace = org.get_workspace(conn, workspace_id)
    if not workspace:
        raise CompareError("工作空间不存在")

    ws_role = org.workspace_role(conn, uid, workspace_id)
    departments = org.departments_of(conn, workspace_id)
    teams = org.teams_in_workspace(conn, workspace_id)

    if org.is_workspace_manager(ws_role):
        return {
            "workspace": workspace,
            "workspace_role": ws_role,
            "departments": departments,
            "teams": teams,
            "allowed_departments": None,
            "source": "workspace",
        }

    led_roots = [
        d["id"] for d in departments
        if d.get("leader_uid") == uid and d.get("status", "active") == "active"
    ]
    if not led_roots:
        raise CompareError("横向对比需要空间管理员或部门负责人权限")
    return {
        "workspace": workspace,
        "workspace_role": ws_role,
        "departments": departments,
        "teams": teams,
        "allowed_departments": _department_subtree(departments, led_roots),
        "source": "department",
    }


def _allowed_teams(ctx, department_id=None):
    teams = list(ctx["teams"])
    allowed = ctx.get("allowed_departments")
    if department_id:
        exists = any(d["id"] == department_id for d in ctx["departments"])
        if not exists:
            raise CompareError("部门不存在")
        if allowed is not None and department_id not in allowed:
            raise CompareError("无权对比该部门")
        allowed = _department_subtree(ctx["departments"], [department_id])
    if allowed is not None:
        teams = [t for t in teams if t.get("department_id") in allowed]
    return teams


def resolve_scope(conn, uid, workspace_id, department_id=None, team_ids=None):
    """解析可对比团队：空间管理员全空间、部门负责人仅本部门子树。

    team_ids 只作为筛选条件，必须落在权限集合内；最终不足 2 个团队直接拒绝。
    """
    ctx = _scope_context(conn, uid, workspace_id)
    teams = _allowed_teams(ctx, department_id)

    requested = []
    for raw in team_ids or []:
        tid = str(raw or "").strip()
        if tid and tid not in requested:
            requested.append(tid)
    if requested:
        by_id = {t["team_id"]: t for t in teams}
        unknown = [tid for tid in requested if tid not in by_id]
        if unknown:
            raise CompareError("所选团队超出可对比范围")
        teams = [by_id[tid] for tid in requested]

    if len(teams) < 2:
        raise CompareError("横向对比至少需要 2 个团队")
    if len(teams) > MAX_COMPARE_TEAMS:
        raise CompareError("单次最多对比 %d 个团队" % MAX_COMPARE_TEAMS)

    teams.sort(key=_team_order)
    return {
        "workspace": ctx["workspace"],
        "workspace_role": ctx["workspace_role"],
        "department_id": department_id or None,
        "teams": teams,
    }


def resolve_ranking_scope(conn, uid, workspace_id, department_id=None):
    """导出排行用的团队范围：允许 1 个团队，其余权限判定与横向对比一致。"""
    ctx = _scope_context(conn, uid, workspace_id)
    teams = _allowed_teams(ctx, department_id)
    if not teams:
        raise CompareError("没有可导出的团队")
    teams.sort(key=_team_order)
    return {
        "workspace": ctx["workspace"],
        "workspace_role": ctx["workspace_role"],
        "department_id": department_id or None,
        "teams": teams,
    }


def scope_hash(workspace_id, department_id, team_ids):
    """团队顺序不影响幂等键：先排序再哈希。"""
    raw = "|".join([
        str(workspace_id or ""),
        str(department_id or ""),
        ",".join(sorted(str(t) for t in team_ids or [])),
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _find(conn, workspace_id, shash, from_day, to_day, rule_version):
    row = db.one(
        conn,
        "SELECT * FROM `analysis_comparisons` WHERE workspace_id = %s "
        "AND scope_hash = %s AND period_start = %s AND period_end = %s "
        "AND rule_version = %s LIMIT 1",
        (workspace_id, shash, from_day, to_day, rule_version),
    )
    return db.row_to_dict(row, "analysis_comparisons")


def _team_result(team, view):
    result = view.get("result") or {}
    summary = result.get("summary") or {}
    overall = summary.get("overall") or {}
    counts = {"critical": 0, "warning": 0, "info": 0}
    for finding in view.get("findings") or []:
        level = finding.get("level")
        if level in counts:
            counts[level] += 1
    rate = overall.get("submitRate")
    return {
        "teamId": team.get("team_id"),
        "teamName": team.get("name") or team.get("team_id"),
        "departmentId": team.get("department_id"),
        "taskId": (view.get("task") or {}).get("id"),
        "status": "success",
        "expectedCount": int(overall.get("expectedCount") or 0),
        "submittedCount": int(overall.get("submittedCount") or 0),
        "submitRate": rate,
        "submitRateText": overall.get("submitRateText") or _rate_text(rate),
        "findings": counts,
        "errorMessage": "",
    }


def _failed_result(team, message):
    return {
        "teamId": team.get("team_id"),
        "teamName": team.get("name") or team.get("team_id"),
        "departmentId": team.get("department_id"),
        "taskId": None,
        "status": "failed",
        "expectedCount": None,
        "submittedCount": None,
        "submitRate": None,
        "submitRateText": "执行失败",
        "findings": {"critical": 0, "warning": 0, "info": 0},
        "errorMessage": str(message)[:200],
    }


def _build_summary(teams, team_rows, metric_version, rule_version, from_day, to_day):
    ok_rows = [r for r in team_rows if r["status"] == "success"]
    failed_rows = [r for r in team_rows if r["status"] != "success"]
    expected = sum(int(r["expectedCount"] or 0) for r in ok_rows)
    submitted = sum(int(r["submittedCount"] or 0) for r in ok_rows)
    rate = (submitted / expected) if expected else None
    return {
        "period": {"from": from_day, "to": to_day},
        "totals": {
            "teamCount": len(teams),
            "succeededCount": len(ok_rows),
            "failedCount": len(failed_rows),
            "expectedCount": expected,
            "submittedCount": submitted,
            "submitRate": None if rate is None else round(rate, 4),
            "submitRateText": _rate_text(rate),
        },
        "teams": team_rows,
        "metricVersion": metric_version,
        "ruleVersion": rule_version,
    }


def _view(row, reused):
    return {
        "id": row.get("id"),
        "workspaceId": row.get("workspace_id"),
        "departmentId": row.get("department_id"),
        "teamIds": row.get("team_ids") or [],
        "from": row.get("period_start"),
        "to": row.get("period_end"),
        "metricVersion": row.get("metric_version"),
        "ruleVersion": row.get("rule_version"),
        "status": row.get("status"),
        "statusText": _STATUS_TEXT.get(row.get("status"), row.get("status")),
        "summary": row.get("summary"),
        "dataSnapshotTime": row.get("data_snapshot_time"),
        "executionId": row.get("execution_id"),
        "errorMessage": row.get("error_message") or "",
        "createdAt": row.get("created_at"),
        "finishedAt": row.get("finished_at"),
        "reused": reused,
    }


def run(conn, uid, workspace_id, from_day, to_day, department_id=None, team_ids=None):
    """执行横向对比：同范围/周期/规则版本成功记录直接复用。"""
    scope = resolve_scope(conn, uid, workspace_id, department_id, team_ids)
    workspace_id = scope["workspace"]["id"]
    teams = scope["teams"]
    ids = [t["team_id"] for t in teams]
    shash = scope_hash(workspace_id, department_id, ids)

    engine.ensure_registry(conn)
    metric_version, rule_version = engine.runtime_versions(conn)

    row = _find(conn, workspace_id, shash, from_day, to_day, rule_version)
    if row and row.get("status") == "success":
        return _view(row, reused=True)

    now = db.now_iso()
    if row:
        patch = {
            "status": "running",
            "request_by": uid,
            "metric_version": metric_version,
            "rule_version": rule_version,
            "summary": None,
            "data_snapshot_time": None,
            "execution_id": None,
            "error_message": None,
            "finished_at": None,
        }
        db.update(conn, "analysis_comparisons", row["id"], patch)
        row = dict(row, **patch)
    else:
        payload = {
            "workspace_id": workspace_id,
            "department_id": department_id or None,
            "scope_hash": shash,
            "team_ids": ids,
            "period_start": from_day,
            "period_end": to_day,
            "metric_version": metric_version,
            "rule_version": rule_version,
            "status": "running",
            "summary": None,
            "data_snapshot_time": None,
            "execution_id": None,
            "request_by": uid,
            "error_message": None,
            "created_at": now,
            "finished_at": None,
        }
        try:
            row = dict(payload, id=db.insert(conn, "analysis_comparisons", payload))
        except Exception:
            # 并发抢同一幂等键：回读已存在记录，复用其结果
            existing = _find(conn, workspace_id, shash, from_day, to_day, rule_version)
            if not existing:
                raise
            if existing.get("status") == "success":
                return _view(existing, reused=True)
            db.update(conn, "analysis_comparisons", existing["id"], {
                "status": "running",
                "request_by": uid,
                "error_message": None,
            })
            row = dict(existing, status="running")

    team_rows = []
    snapshots = []
    errors = []
    for team in teams:
        try:
            view = engine.run(conn, team["team_id"], from_day, to_day, uid)
            team_rows.append(_team_result(team, view))
            snapshot = (view.get("result") or {}).get("dataSnapshotTime")
            if snapshot:
                snapshots.append(snapshot)
        except Exception as exc:  # 单团队失败不阻断其余团队
            logger.exception("compare team failed: %s", team.get("team_id"))
            errors.append("%s: %s" % (team.get("name") or team.get("team_id"), exc))
            team_rows.append(_failed_result(team, exc))

    succeeded = sum(1 for r in team_rows if r["status"] == "success")
    if not errors:
        status = "success"
    elif succeeded:
        status = "partial"
    else:
        status = "failed"

    summary = _build_summary(
        teams, team_rows, metric_version, rule_version, from_day, to_day,
    )
    patch = {
        "status": status,
        "summary": summary,
        "data_snapshot_time": max(snapshots) if snapshots else db.now_iso(),
        "execution_id": db.gen_id(),
        "error_message": "; ".join(errors)[:512] or None,
        "finished_at": db.now_iso(),
    }
    db.update(conn, "analysis_comparisons", row["id"], patch)
    return _view(dict(row, **patch), reused=False)


def _require_row_access(conn, uid, row):
    ctx = _scope_context(conn, uid, row.get("workspace_id"))
    if org.is_workspace_manager(ctx["workspace_role"]):
        return
    allowed = {t["team_id"] for t in _allowed_teams(ctx)}
    if not (set(row.get("team_ids") or []) & allowed):
        raise CompareError("无权查看该对比记录")


def get_view(conn, uid, comparison_id):
    row = db.get_doc(conn, "analysis_comparisons", comparison_id)
    if not row:
        raise CompareError("对比记录不存在")
    _require_row_access(conn, uid, row)
    return _view(row, reused=False)


def list_comparisons(conn, uid, workspace_id, limit=20):
    ctx = _scope_context(conn, uid, workspace_id)
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 20
    limit = min(max(limit, 1), 100)
    rows = db.rows_to_dicts(db.query(
        conn,
        "SELECT * FROM `analysis_comparisons` WHERE workspace_id = %s "
        "ORDER BY created_at DESC, id DESC LIMIT %s",
        (ctx["workspace"]["id"], limit),
    ), "analysis_comparisons")
    if not org.is_workspace_manager(ctx["workspace_role"]):
        allowed = {t["team_id"] for t in _allowed_teams(ctx)}
        rows = [r for r in rows if set(r.get("team_ids") or []) & allowed]
    return [_view(r, reused=False) for r in rows]
