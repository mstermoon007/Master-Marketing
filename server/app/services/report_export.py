"""报表导出（B3）：团队周期、个人统计、空间/部门排行、横向对比。

约束：
- 所有统计口径复用 services.dataset / metrics / personal / compare，导出层不另算；
- 空分母保持 null，Excel 中显示「数据不足」，不补零；
- 仅读取数据，不新增表、不触发分析任务；
- 权限：团队报表/个人统计 require_manager；排行与对比走 compare 的统一范围判定。
"""
from datetime import date as date_cls
from io import BytesIO

from openpyxl import Workbook

from .. import db
from ..handlers.common import BusinessError, require_date, require_manager
from . import compare, dataset, engine, metrics, org, personal

_MAX_DAYS = 180
_MAX_MEMBERS = 5000
_MAX_TEAMS = 200

_ROLE_TEXT = {
    "owner": "负责人",
    "manager": "管理员",
    "member": "成员",
    "viewer": "只读",
}
_METHOD_TEXT = {"sum": "求和", "avg": "均值", "count": "计数"}
_SOURCE_TEXT = {"task": "填报任务", "template": "模板", "none": "无需提交"}


def _team_id(payload):
    team_id = str(payload.get("teamId") or "").strip()
    if not team_id:
        raise BusinessError("请选择团队")
    return team_id


def _workspace_id(payload):
    workspace_id = str(payload.get("workspaceId") or "").strip()
    if not workspace_id:
        raise BusinessError("请选择工作空间")
    return workspace_id


def _period(payload):
    from_day = require_date(payload.get("startDate"), "开始日期")
    to_day = require_date(payload.get("endDate"), "结束日期")
    if to_day < from_day:
        raise BusinessError("结束日期不能早于开始日期")
    span = (date_cls.fromisoformat(to_day) - date_cls.fromisoformat(from_day)).days + 1
    if span > _MAX_DAYS:
        raise BusinessError("导出周期不能超过 %d 天" % _MAX_DAYS)
    return from_day, to_day


def _save(workbook, filename):
    buffer = BytesIO()
    workbook.save(buffer)
    return iter([buffer.getvalue()]), filename


def _department_names(conn, workspace_id):
    return {
        row["id"]: row.get("name") or row["id"]
        for row in org.departments_of(conn, workspace_id)
    }


def _member_sheet(workbook, members):
    sheet = workbook.create_sheet("成员统计")
    sheet.append([
        "成员", "角色", "应提交天数", "已提交天数", "提交率",
        "逾期未交", "补录", "当前连续", "最长连续",
    ])
    for item in members:
        sheet.append([
            item.get("name") or item.get("userId"),
            _ROLE_TEXT.get(item.get("role") or "", item.get("role") or ""),
            item.get("expectedDays"),
            item.get("submittedDays"),
            item.get("submitRateText"),
            item.get("overdueDays"),
            item.get("backfillCount"),
            item.get("currentStreak"),
            item.get("longestStreak"),
        ])
    return sheet


def _field_rows(computed):
    rows = []
    for metric in computed.get("metrics") or []:
        if metric.get("code") not in ("FIELD_SUM", "FIELD_AVG"):
            continue
        for field in metric.get("fields") or []:
            rows.append(field)
    return rows


def _latest_findings(conn, team_id, from_day, to_day):
    task = db.one(
        conn,
        "SELECT * FROM `analysis_tasks` WHERE team_id = %s AND period_start = %s "
        "AND period_end = %s AND status = 'success' "
        "ORDER BY finished_at DESC, id DESC LIMIT 1",
        (team_id, from_day, to_day),
    )
    if not task:
        return None, []
    return task, engine.list_findings(conn, task_id=task["id"], limit=500)


def build_team_report(conn, uid, payload):
    team_id = _team_id(payload)
    from_day, to_day = _period(payload)
    require_manager(conn, uid, team_id)

    team = org.team_context(conn, team_id) or {}
    data = dataset.load_dataset(conn, team_id, from_day, to_day)
    computed = metrics.compute(data)
    overall = computed["overall"]
    members = personal.compute_members_stats(conn, team_id, from_day, to_day)
    if len(members) > _MAX_MEMBERS:
        raise BusinessError("成员超过 %d 人，请缩小范围或联系管理员" % _MAX_MEMBERS)
    task, findings = _latest_findings(conn, team_id, from_day, to_day)

    workbook = Workbook(write_only=True)

    summary = workbook.create_sheet("汇总")
    summary.append(["指标", "值"])
    summary.append(["团队", team.get("name") or team_id])
    summary.append(["周期", "%s ~ %s" % (from_day, to_day)])
    summary.append(["应提交（人次）", overall.get("expectedCount")])
    summary.append(["已提交（人次）", overall.get("submittedCount")])
    summary.append(["提交率", overall.get("submitRateText")])
    summary.append(["异常发现", len(findings)])
    summary.append([
        "分析任务",
        task.get("id") if task else "未执行（请在分析页执行后重新导出）",
    ])
    summary.append(["指标版本", computed.get("metricVersion")])
    summary.append(["数据快照", db.now_iso()])

    daily = workbook.create_sheet("每日")
    daily.append(["日期", "应提交（人次）", "已提交（人次）", "提交率", "口径来源"])
    for day in computed.get("daily") or []:
        daily.append([
            day.get("date"),
            day.get("expectedCount"),
            day.get("submittedCount"),
            day.get("rateText"),
            _SOURCE_TEXT.get(day.get("source") or "", day.get("source") or ""),
        ])

    _member_sheet(workbook, members)

    fields = workbook.create_sheet("字段")
    fields.append(["字段", "统计方式", "单位", "值", "有效样本"])
    for field in _field_rows(computed):
        fields.append([
            field.get("label") or field.get("fieldKey"),
            _METHOD_TEXT.get(field.get("method") or "", field.get("method") or ""),
            field.get("unit") or "",
            field.get("valueText"),
            field.get("samples"),
        ])

    quality = data.get("quality") or {}
    quality_sheet = workbook.create_sheet("数据质量")
    quality_sheet.append(["检查项", "级别", "数量", "说明"])
    for check in quality.get("checks") or []:
        quality_sheet.append([
            check.get("code"),
            check.get("level"),
            check.get("count"),
            check.get("message"),
        ])

    finding_sheet = workbook.create_sheet("异常发现")
    finding_sheet.append(["级别", "规则", "编码", "标题", "明细"])
    if not findings:
        finding_sheet.append([
            "提示", "", "", "暂无分析结果",
            "请先在分析页执行该团队/周期的分析后重新导出",
        ])
    for item in findings:
        finding_sheet.append([
            item.get("levelText") or item.get("level"),
            item.get("ruleCode"),
            item.get("findingCode"),
            item.get("title"),
            item.get("detail"),
        ])

    filename = "team_%s_%s_%s.xlsx" % (team_id, from_day, to_day)
    return _save(workbook, filename)


def build_personal_report(conn, uid, payload):
    team_id = _team_id(payload)
    from_day, to_day = _period(payload)
    require_manager(conn, uid, team_id)

    members = personal.compute_members_stats(conn, team_id, from_day, to_day)
    if len(members) > _MAX_MEMBERS:
        raise BusinessError("成员超过 %d 人，请缩小范围或联系管理员" % _MAX_MEMBERS)

    workbook = Workbook(write_only=True)
    _member_sheet(workbook, members)
    filename = "personal_%s_%s_%s.xlsx" % (team_id, from_day, to_day)
    return _save(workbook, filename)


def build_ranking_report(conn, uid, payload):
    workspace_id = _workspace_id(payload)
    from_day, to_day = _period(payload)
    department_id = str(payload.get("departmentId") or "").strip() or None
    try:
        scope = compare.resolve_ranking_scope(
            conn, uid, workspace_id, department_id,
        )
    except compare.CompareError as exc:
        raise BusinessError(str(exc))

    teams = scope["teams"]
    if len(teams) > _MAX_TEAMS:
        raise BusinessError("团队超过 %d 个，请按部门筛选" % _MAX_TEAMS)
    department_names = _department_names(conn, workspace_id)

    rows = []
    for team in teams:
        computed = metrics.compute(
            dataset.load_dataset(conn, team["team_id"], from_day, to_day),
        )
        overall = computed["overall"]
        rows.append({
            "teamId": team["team_id"],
            "teamName": team.get("name") or team["team_id"],
            "department": department_names.get(team.get("department_id"), ""),
            "expectedCount": overall.get("expectedCount") or 0,
            "submittedCount": overall.get("submittedCount") or 0,
            "submitRate": overall.get("submitRate"),
            "submitRateText": overall.get("submitRateText"),
        })
    rows.sort(key=lambda item: (
        item["submitRate"] is None,
        -(item["submitRate"] or 0),
        -item["submittedCount"],
        item["teamName"],
    ))

    expected = sum(item["expectedCount"] for item in rows)
    submitted = sum(item["submittedCount"] for item in rows)
    rate = (submitted / expected) if expected else None

    workbook = Workbook(write_only=True)
    summary = workbook.create_sheet("汇总")
    summary.append(["指标", "值"])
    summary.append(["工作空间", (scope["workspace"] or {}).get("name") or workspace_id])
    summary.append([
        "部门",
        department_names.get(department_id, department_id) if department_id else "全部",
    ])
    summary.append(["周期", "%s ~ %s" % (from_day, to_day)])
    summary.append(["团队数", len(rows)])
    summary.append(["应提交（人次）", expected])
    summary.append(["已提交（人次）", submitted])
    summary.append(["提交率", "数据不足" if rate is None else "%.1f%%" % (rate * 100)])

    ranking = workbook.create_sheet("团队排行")
    ranking.append(["排名", "团队", "部门", "应提交", "已提交", "提交率"])
    for index, item in enumerate(rows, start=1):
        ranking.append([
            index, item["teamName"], item["department"],
            item["expectedCount"], item["submittedCount"], item["submitRateText"],
        ])

    filename = "ranking_%s_%s_%s.xlsx" % (workspace_id, from_day, to_day)
    return _save(workbook, filename)


def build_compare_report(conn, uid, payload):
    comparison_id = str(payload.get("comparisonId") or "").strip()
    if not comparison_id:
        raise BusinessError("请选择对比记录")
    try:
        view = compare.get_view(conn, uid, comparison_id)
    except compare.CompareError as exc:
        raise BusinessError(str(exc))

    summary_data = view.get("summary") or {}
    totals = summary_data.get("totals") or {}
    teams = summary_data.get("teams") or []
    department_names = _department_names(conn, view.get("workspaceId"))

    workbook = Workbook(write_only=True)
    summary = workbook.create_sheet("汇总")
    summary.append(["指标", "值"])
    summary.append(["对比记录", view.get("id")])
    summary.append(["工作空间", view.get("workspaceId")])
    summary.append([
        "部门",
        department_names.get(view.get("departmentId"), view.get("departmentId"))
        if view.get("departmentId") else "全部",
    ])
    summary.append(["周期", "%s ~ %s" % (view.get("from"), view.get("to"))])
    summary.append(["状态", view.get("statusText")])
    summary.append(["团队数", totals.get("teamCount", 0)])
    summary.append(["成功/失败", "%s/%s" % (
        totals.get("succeededCount", 0), totals.get("failedCount", 0),
    )])
    summary.append(["应提交（人次）", totals.get("expectedCount", 0)])
    summary.append(["已提交（人次）", totals.get("submittedCount", 0)])
    summary.append(["提交率", totals.get("submitRateText") or "数据不足"])
    summary.append(["数据快照", view.get("dataSnapshotTime") or ""])
    summary.append(["指标/规则版本", "%s/%s" % (
        view.get("metricVersion"), view.get("ruleVersion"),
    )])

    detail = workbook.create_sheet("团队明细")
    detail.append([
        "团队", "部门", "状态", "应提交", "已提交", "提交率",
        "严重", "预警", "提示", "备注",
    ])
    for item in teams:
        counts = item.get("findings") or {}
        detail.append([
            item.get("teamName"),
            department_names.get(item.get("departmentId"), item.get("departmentId") or ""),
            "已完成" if item.get("status") == "success" else "失败",
            item.get("expectedCount"),
            item.get("submittedCount"),
            item.get("submitRateText"),
            counts.get("critical", 0),
            counts.get("warning", 0),
            counts.get("info", 0),
            item.get("errorMessage") or "",
        ])
    if view.get("errorMessage"):
        detail.append(["", "", "", "", "", "", "", "", "", view.get("errorMessage")])

    filename = "compare_%s.xlsx" % comparison_id
    return _save(workbook, filename)


_BUILDERS = {
    "team": build_team_report,
    "personal": build_personal_report,
    "ranking": build_ranking_report,
    "compare": build_compare_report,
}


def build_report_export(conn, uid, payload):
    """按 type 分发；返回 (字节流迭代器, 文件名)。"""
    report_type = str(payload.get("type") or "").strip()
    builder = _BUILDERS.get(report_type)
    if not builder:
        raise BusinessError("不支持的报表类型")
    return builder(conn, uid, payload)
