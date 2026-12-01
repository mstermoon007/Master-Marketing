"""B2 个人统计：空分母、无记录、工作日规则、连续天数与补录。"""
import pytest

from app.handlers import stats as stats_handler
from app.handlers.common import BusinessError
from app.services import personal

M1 = {"user_id": "u1", "name": "张三", "role": "member", "status": "active"}


def _entry(day, status="submitted", created_at=None, values=None):
    return {
        "entry_date": day,
        "user_id": "u1",
        "status": status,
        "created_at": created_at or (day + "T01:00:00.000Z"),
        "form_data": [{"rowId": "r1", "values": values or {}}],
    }


def _patch(monkeypatch, members, tasks=(), templates=(), entries=(), today="2026-11-20"):
    monkeypatch.setattr(personal.expected, "load_active_members",
                        lambda conn, team_id: list(members))
    monkeypatch.setattr(personal.expected, "load_published_templates",
                        lambda conn, team_id, until: list(templates))
    monkeypatch.setattr(personal.expected, "load_tasks",
                        lambda conn, team_id, f, t: list(tasks))
    monkeypatch.setattr(personal.expected, "local_today", lambda: today)
    monkeypatch.setattr(personal.db, "query", lambda *a, **k: list(entries))


def test_zero_denominator_returns_null_rate(monkeypatch):
    _patch(monkeypatch, members=[])
    result = personal.compute_stats(None, "u1", "T1", "2026-11-10", "2026-11-11")

    assert result["expectedDays"] == 0
    assert result["submittedDays"] == 0
    assert result["submitRate"] is None
    assert result["submitRateText"] == "数据不足"
    assert result["currentStreak"] == 0
    assert result["longestStreak"] == 0
    assert all(not day["expected"] for day in result["daily"])


def test_no_entries_counts_overdue_without_zero_filling_rate(monkeypatch):
    _patch(monkeypatch, members=[M1])
    result = personal.compute_stats(None, "u1", "T1", "2026-11-10", "2026-11-12")

    assert result["expectedDays"] == 3
    assert result["submittedDays"] == 0
    assert result["submitRate"] == 0.0
    assert result["submitRateText"] == "0.0%"
    assert result["overdueDays"] == 3
    assert result["longestStreak"] == 0


def test_workdays_only_skips_weekend(monkeypatch):
    task = {
        "start_date": "2026-11-01", "end_date": None, "workdays_only": 1,
        "scope": {"type": "all"},
    }
    _patch(monkeypatch, members=[M1], tasks=[task], entries=[_entry("2026-11-13")])
    result = personal.compute_stats(None, "u1", "T1", "2026-11-13", "2026-11-15")

    assert result["expectedDays"] == 1
    assert result["submittedDays"] == 1
    assert result["submitRate"] == 1.0
    assert result["submitRateText"] == "100.0%"
    assert result["daily"][0]["expected"] is True
    assert result["daily"][1]["expected"] is False
    assert result["daily"][1]["rateText"] == "无需提交"


def test_streaks_and_backfill(monkeypatch):
    entries = [
        _entry("2026-11-10", created_at="2026-11-12T03:00:00.000Z"),
        _entry("2026-11-11"),
        _entry("2026-11-13"),
    ]
    _patch(monkeypatch, members=[M1], entries=entries)
    result = personal.compute_stats(None, "u1", "T1", "2026-11-10", "2026-11-13")

    assert result["expectedDays"] == 4
    assert result["submittedDays"] == 3
    assert result["submitRate"] == 0.75
    assert result["overdueDays"] == 1
    assert result["backfillCount"] == 1
    assert result["currentStreak"] == 1
    assert result["longestStreak"] == 2


def test_numeric_field_trend_skips_missing_values(monkeypatch):
    templates = [{
        "fields": [
            {"fieldKey": "visits", "label": "到访", "unit": "次", "statType": "sum"},
            {"fieldKey": "note", "label": "备注", "type": "text"},
        ],
    }]
    entries = [
        _entry("2026-11-10", values={"visits": 3}),
        _entry("2026-11-11", values={"visits": ""}),
        _entry("2026-11-12", values={"visits": "4"}),
    ]
    _patch(monkeypatch, members=[M1], templates=templates, entries=entries)
    result = personal.compute_stats(None, "u1", "T1", "2026-11-10", "2026-11-12")

    assert len(result["numericFields"]) == 1
    field = result["numericFields"][0]
    assert field["fieldKey"] == "visits"
    assert field["days"] == [
        {"date": "2026-11-10", "value": 3.0},
        {"date": "2026-11-12", "value": 4.0},
    ]


def test_get_my_stats_rejects_cross_team(monkeypatch):
    def deny(conn, uid, team_id):
        raise BusinessError("你不是该团队成员或已被停用")

    monkeypatch.setattr(stats_handler, "require_member", deny)
    with pytest.raises(BusinessError, match="不是该团队"):
        stats_handler.get_my_stats(None, "u1", {
            "teamId": "T2", "from": "2026-11-10", "to": "2026-11-11",
        })


def test_get_my_stats_rejects_inverted_period():
    with pytest.raises(BusinessError, match="结束日期"):
        stats_handler.get_my_stats(None, "u1", {
            "teamId": "T1", "from": "2026-11-11", "to": "2026-11-10",
        })


def test_compute_members_stats_reuses_loaded_context(monkeypatch):
    members = [
        M1,
        {"user_id": "u2", "name": "李四", "role": "manager", "status": "active"},
    ]
    entries = [_entry("2026-11-10"), _entry("2026-11-11")]
    _patch(monkeypatch, members=members, entries=entries)

    queries = []
    original_query = personal.db.query
    monkeypatch.setattr(personal.db, "query",
                        lambda *a, **k: queries.append(a) or original_query(*a, **k))

    rows = personal.compute_members_stats(None, "T1", "2026-11-10", "2026-11-11")

    assert [row["name"] for row in rows] == ["张三", "李四"]
    assert all(row["expectedDays"] == 2 for row in rows)
    assert rows[0]["submittedDays"] == 2
    assert rows[1]["submittedDays"] == 0
    assert len(queries) == 1
