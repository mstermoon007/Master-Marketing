"""B3 报表导出：四类报表的权限、口径与 Excel 结构。"""
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.handlers.common import BusinessError
from app.services import report_export


def _load(stream):
    return load_workbook(BytesIO(b"".join(stream)))


def _computed(rate=0.5, expected=2, submitted=1, rate_text="50.0%"):
    return {
        "metricVersion": 1,
        "overall": {
            "expectedCount": expected,
            "submittedCount": submitted,
            "submitRate": rate,
            "submitRateText": rate_text,
        },
        "daily": [
            {"date": "2026-11-10", "expectedCount": 1, "submittedCount": 1,
             "rate": 1.0, "rateText": "100.0%", "source": "task"},
            {"date": "2026-11-11", "expectedCount": 0, "submittedCount": 0,
             "rate": None, "rateText": "数据不足", "source": "none"},
        ],
        "metrics": [
            {"code": "SUBMIT_RATE"},
            {"code": "FIELD_SUM", "fields": [
                {"fieldKey": "visits", "label": "到访", "unit": "次",
                 "method": "sum", "value": 8, "valueText": "8", "samples": 3},
            ]},
            {"code": "FIELD_AVG", "fields": []},
        ],
    }


def _member(uid, name, role="member", expected=4, submitted=3, rate="75.0%"):
    return {
        "userId": uid, "name": name, "role": role,
        "expectedDays": expected, "submittedDays": submitted,
        "submitRateText": rate, "overdueDays": expected - submitted,
        "backfillCount": 1, "currentStreak": 2, "longestStreak": 3,
    }


def _patch_team(monkeypatch, rate_text="50.0%", rate=0.5, expected=2, submitted=1):
    monkeypatch.setattr(report_export, "require_manager",
                        lambda conn, uid, team_id: {"team_id": team_id})
    monkeypatch.setattr(report_export.org, "team_context",
                        lambda conn, team_id: {"team_id": team_id, "name": "测试团队"})
    monkeypatch.setattr(report_export.dataset, "load_dataset",
                        lambda conn, team_id, f, t: {
                            "quality": {"checks": [{
                                "code": "missing_data", "level": "info",
                                "count": 1, "message": "应提交但无提交记录 1 人次",
                            }]},
                        })
    monkeypatch.setattr(report_export.metrics, "compute",
                        lambda data: _computed(rate, expected, submitted, rate_text))
    monkeypatch.setattr(report_export.personal, "compute_members_stats",
                        lambda conn, team_id, f, t: [
                            _member("u1", "张三"), _member("u2", "李四", rate="数据不足"),
                        ])
    monkeypatch.setattr(report_export.db, "one", lambda *a, **k: None)
    monkeypatch.setattr(report_export.engine, "list_findings", lambda *a, **k: [])


def test_team_report_contains_all_sheets(monkeypatch):
    _patch_team(monkeypatch)
    stream, filename = report_export.build_report_export(
        None, "u1", {"type": "team", "teamId": "T1",
                     "startDate": "2026-11-10", "endDate": "2026-11-11"},
    )

    assert filename == "team_T1_2026-11-10_2026-11-11.xlsx"
    workbook = _load(stream)
    assert workbook.sheetnames == ["汇总", "每日", "成员统计", "字段", "数据质量", "异常发现"]

    summary = [[cell.value for cell in row] for row in workbook["汇总"].iter_rows()]
    assert ["团队", "测试团队"] in summary
    assert ["提交率", "50.0%"] in summary

    daily = [[cell.value for cell in row] for row in workbook["每日"].iter_rows()]
    assert daily[1] == ["2026-11-10", 1, 1, "100.0%", "填报任务"]
    assert daily[2] == ["2026-11-11", 0, 0, "数据不足", "无需提交"]

    members = [[cell.value for cell in row] for row in workbook["成员统计"].iter_rows()]
    assert members[1][0] == "张三"
    assert members[2][4] == "数据不足"

    fields = [[cell.value for cell in row] for row in workbook["字段"].iter_rows()]
    assert fields[1] == ["到访", "求和", "次", "8", 3]

    findings = [[cell.value for cell in row] for row in workbook["异常发现"].iter_rows()]
    assert "暂无分析结果" in findings[1]


def test_team_report_requires_manager(monkeypatch):
    def deny(conn, uid, team_id):
        raise BusinessError("你不是该团队管理员")

    monkeypatch.setattr(report_export, "require_manager", deny)
    with pytest.raises(BusinessError, match="管理员"):
        report_export.build_report_export(
            None, "u1", {"type": "team", "teamId": "T2",
                         "startDate": "2026-11-10", "endDate": "2026-11-11"},
        )


def test_personal_report_keeps_null_rate(monkeypatch):
    _patch_team(monkeypatch)
    stream, filename = report_export.build_report_export(
        None, "u1", {"type": "personal", "teamId": "T1",
                     "startDate": "2026-11-10", "endDate": "2026-11-11"},
    )

    assert filename == "personal_T1_2026-11-10_2026-11-11.xlsx"
    workbook = _load(stream)
    rows = [[cell.value for cell in row] for row in workbook["成员统计"].iter_rows()]
    assert rows[0][0] == "成员"
    assert rows[2][4] == "数据不足"


def test_ranking_report_sorts_null_rate_last(monkeypatch):
    monkeypatch.setattr(report_export.compare, "resolve_ranking_scope",
                        lambda conn, uid, ws, dept: {
                            "workspace": {"id": ws, "name": "测试空间"},
                            "teams": [
                                {"team_id": "T1", "name": "甲队", "department_id": "D1"},
                                {"team_id": "T2", "name": "乙队", "department_id": "D2"},
                            ],
                        })
    monkeypatch.setattr(report_export.org, "departments_of",
                        lambda conn, ws: [
                            {"id": "D1", "name": "一部"}, {"id": "D2", "name": "二部"},
                        ])
    monkeypatch.setattr(report_export.dataset, "load_dataset",
                        lambda conn, team_id, f, t: {"team": team_id})

    def fake_compute(data):
        if data["team"] == "T1":
            return _computed(0.5, 2, 1)
        return _computed(None, 0, 0, "数据不足")

    monkeypatch.setattr(report_export.metrics, "compute", fake_compute)

    stream, filename = report_export.build_report_export(
        None, "u1", {"type": "ranking", "workspaceId": "W1",
                     "startDate": "2026-11-10", "endDate": "2026-11-11"},
    )

    assert filename == "ranking_W1_2026-11-10_2026-11-11.xlsx"
    workbook = _load(stream)
    rows = [[cell.value for cell in row] for row in workbook["团队排行"].iter_rows()]
    assert rows[1][1] == "甲队"
    assert rows[2][1] == "乙队"
    assert rows[2][5] == "数据不足"

    summary = [[cell.value for cell in row] for row in workbook["汇总"].iter_rows()]
    assert ["提交率", "50.0%"] in summary


def test_compare_report_reads_snapshot(monkeypatch):
    monkeypatch.setattr(report_export.compare, "get_view",
                        lambda conn, uid, cid: {
                            "id": cid, "workspaceId": "W1", "departmentId": None,
                            "from": "2026-11-10", "to": "2026-11-11",
                            "statusText": "部分失败",
                            "metricVersion": 1, "ruleVersion": 1,
                            "dataSnapshotTime": "2026-11-11T08:00:00.000Z",
                            "errorMessage": "",
                            "summary": {
                                "totals": {
                                    "teamCount": 2, "succeededCount": 1, "failedCount": 1,
                                    "expectedCount": 2, "submittedCount": 1,
                                    "submitRateText": "50.0%",
                                },
                                "teams": [
                                    {"teamId": "T1", "teamName": "甲队",
                                     "departmentId": "D1", "status": "success",
                                     "expectedCount": 2, "submittedCount": 1,
                                     "submitRateText": "50.0%",
                                     "findings": {"critical": 1, "warning": 2, "info": 3}},
                                    {"teamId": "T2", "teamName": "乙队",
                                     "departmentId": "D2", "status": "failed",
                                     "expectedCount": None, "submittedCount": None,
                                     "submitRateText": "执行失败",
                                     "findings": {"critical": 0, "warning": 0, "info": 0},
                                     "errorMessage": "boom"},
                                ],
                            },
                        })
    monkeypatch.setattr(report_export.org, "departments_of",
                        lambda conn, ws: [
                            {"id": "D1", "name": "一部"}, {"id": "D2", "name": "二部"},
                        ])

    stream, filename = report_export.build_report_export(
        None, "u1", {"type": "compare", "comparisonId": "c1"},
    )

    assert filename == "compare_c1.xlsx"
    workbook = _load(stream)
    summary = [[cell.value for cell in row] for row in workbook["汇总"].iter_rows()]
    assert ["状态", "部分失败"] in summary
    detail = [[cell.value for cell in row] for row in workbook["团队明细"].iter_rows()]
    assert detail[1][0] == "甲队"
    assert detail[1][6:9] == [1, 2, 3]
    assert detail[2][2] == "失败"
    assert detail[2][9] == "boom"


def test_export_period_allows_180_days():
    payload = {"startDate": "2026-01-01", "endDate": "2026-06-29"}

    assert report_export._period(payload) == ("2026-01-01", "2026-06-29")


def test_export_period_rejects_181_days():
    payload = {"startDate": "2026-01-01", "endDate": "2026-06-30"}

    with pytest.raises(BusinessError, match="导出周期不能超过 180 天"):
        report_export._period(payload)


def test_unknown_report_type_rejected():
    with pytest.raises(BusinessError, match="不支持"):
        report_export.build_report_export(None, "u1", {"type": "pdf"})
