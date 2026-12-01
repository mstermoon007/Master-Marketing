"""横向对比（B1）：runAnalysisCompare / getAnalysisCompare / listAnalysisComparisons。

权限与范围由 services/compare 统一解析：
- 空间 owner/admin：可对比全空间团队，可选部门筛选；
- 部门负责人：仅本人负责的部门子树；
- 团队管理员/普通成员：拒绝（横向对比至少 2 个团队）。
"""
from datetime import date as date_cls

from ..services import compare
from .common import BusinessError, audit, require_date

_MAX_COMPARE_DAYS = 366


def _workspace_id(p):
    workspace_id = str(p.get("workspaceId") or "").strip()
    if not workspace_id:
        raise BusinessError("参数错误：workspaceId 缺失")
    return workspace_id


def _period(p):
    from_day = require_date(p.get("from"), "开始日期")
    to_day = require_date(p.get("to"), "结束日期")
    if to_day < from_day:
        raise BusinessError("结束日期不能早于开始日期")
    span = (date_cls.fromisoformat(to_day) - date_cls.fromisoformat(from_day)).days + 1
    if span > _MAX_COMPARE_DAYS:
        raise BusinessError("对比周期不能超过 %d 天" % _MAX_COMPARE_DAYS)
    return from_day, to_day


def _team_ids(p):
    raw = p.get("teamIds")
    if raw is None or raw == "":
        return None
    if not isinstance(raw, list):
        raise BusinessError("参数错误：teamIds 必须是数组")
    return [str(item) for item in raw if item]


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except compare.CompareError as exc:
        raise BusinessError(str(exc))


def run_analysis_compare(conn, uid, p):
    workspace_id = _workspace_id(p)
    from_day, to_day = _period(p)
    result = _guard(
        compare.run, conn, uid, workspace_id, from_day, to_day,
        p.get("departmentId") or None, _team_ids(p),
    )
    audit(
        conn, uid, None, "analysis_compare", "analysis_comparisons", result["id"],
        {
            "from": from_day,
            "to": to_day,
            "teamIds": result.get("teamIds") or [],
            "reused": result.get("reused"),
        },
        workspace_id=workspace_id,
    )
    return result


def get_analysis_compare(conn, uid, p):
    comparison_id = p.get("id")
    if not comparison_id:
        raise BusinessError("参数错误：id 缺失")
    return _guard(compare.get_view, conn, uid, comparison_id)


def list_analysis_comparisons(conn, uid, p):
    workspace_id = _workspace_id(p)
    return _guard(compare.list_comparisons, conn, uid, workspace_id, p.get("limit") or 20)


HANDLERS = {
    "runAnalysisCompare": run_analysis_compare,
    "getAnalysisCompare": get_analysis_compare,
    "listAnalysisComparisons": list_analysis_comparisons,
}
