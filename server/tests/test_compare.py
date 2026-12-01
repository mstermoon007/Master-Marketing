"""B1 横向对比：范围解析、权限边界、幂等与空分母。"""
import pytest

from app.services import compare


def _dept(dept_id, parent=None, leader=None, status="active"):
    return {
        "id": dept_id, "parent_id": parent, "leader_uid": leader,
        "status": status, "depth": 1,
    }


def _team(team_id, name, department_id=None):
    return {"team_id": team_id, "name": name, "department_id": department_id}


def _scope_ctx(role, teams, departments=(), allowed=None):
    return {
        "workspace": {"id": "W1"},
        "workspace_role": role,
        "departments": list(departments),
        "teams": list(teams),
        "allowed_departments": allowed,
        "source": "workspace" if role in ("owner", "admin") else "department",
    }


def _view(expected, submitted, rate):
    return {
        "task": {"id": "task-%d-%d" % (expected, submitted)},
        "result": {
            "dataSnapshotTime": "2026-11-11T00:00:00.000Z",
            "summary": {
                "overall": {
                    "expectedCount": expected,
                    "submittedCount": submitted,
                    "submitRate": rate,
                    "submitRateText": "数据不足" if rate is None else "%.1f%%" % (rate * 100),
                },
            },
        },
        "findings": [],
    }


def _patch_scope_db(monkeypatch, role, teams, departments):
    monkeypatch.setattr(compare.org, "get_workspace", lambda conn, ws: {"id": ws})
    monkeypatch.setattr(compare.org, "workspace_role", lambda conn, uid, ws: role)
    monkeypatch.setattr(compare.org, "departments_of", lambda conn, ws: list(departments))
    monkeypatch.setattr(compare.org, "teams_in_workspace", lambda conn, ws: list(teams))


# ---------------------------------------------------------------- 范围解析

def test_workspace_manager_gets_all_teams_sorted(monkeypatch):
    _patch_scope_db(
        monkeypatch, "admin",
        [_team("T2", "Bravo"), _team("T1", "Alpha"), _team("T3", "Charlie")],
        [],
    )
    scope = compare.resolve_scope(None, "u1", "W1")
    assert [t["team_id"] for t in scope["teams"]] == ["T1", "T2", "T3"]


def test_department_manager_restricted_to_subtree(monkeypatch):
    departments = [_dept("D1", leader="u1"), _dept("D2", "D1"), _dept("D3")]
    teams = [
        _team("T1", "A", "D1"), _team("T2", "B", "D2"),
        _team("T3", "C", "D3"),
    ]
    _patch_scope_db(monkeypatch, "member", teams, departments)

    scope = compare.resolve_scope(None, "u1", "W1")
    assert [t["team_id"] for t in scope["teams"]] == ["T1", "T2"]

    filtered = compare.resolve_scope(None, "u1", "W1", department_id="D1")
    assert [t["team_id"] for t in filtered["teams"]] == ["T1", "T2"]


def test_team_manager_without_department_scope_rejected(monkeypatch):
    _patch_scope_db(
        monkeypatch, "member",
        [_team("T1", "A", "D1"), _team("T2", "B", "D1")],
        [_dept("D1")],
    )
    with pytest.raises(compare.CompareError, match="部门负责人"):
        compare.resolve_scope(None, "u1", "W1")


def test_department_manager_cannot_compare_other_department(monkeypatch):
    departments = [_dept("D1", leader="u1"), _dept("D2")]
    teams = [_team("T1", "A", "D1"), _team("T2", "B", "D2")]
    _patch_scope_db(monkeypatch, "member", teams, departments)
    with pytest.raises(compare.CompareError, match="无权对比该部门"):
        compare.resolve_scope(None, "u1", "W1", department_id="D2")


def test_requested_teams_must_be_inside_scope(monkeypatch):
    departments = [_dept("D1", leader="u1"), _dept("D2")]
    teams = [
        _team("T1", "A", "D1"), _team("T2", "B", "D1"), _team("T3", "C", "D2"),
    ]
    _patch_scope_db(monkeypatch, "member", teams, departments)
    with pytest.raises(compare.CompareError, match="超出可对比范围"):
        compare.resolve_scope(None, "u1", "W1", team_ids=["T1", "T3"])


def test_compare_requires_at_least_two_teams(monkeypatch):
    _patch_scope_db(monkeypatch, "admin", [_team("T1", "A")], [])
    with pytest.raises(compare.CompareError, match="至少需要 2 个团队"):
        compare.resolve_scope(None, "u1", "W1")


def test_compare_caps_team_count(monkeypatch):
    teams = [_team("T%02d" % i, "A%02d" % i) for i in range(compare.MAX_COMPARE_TEAMS + 1)]
    _patch_scope_db(monkeypatch, "admin", teams, [])
    with pytest.raises(compare.CompareError, match="最多对比"):
        compare.resolve_scope(None, "u1", "W1")


def test_scope_hash_is_order_independent():
    first = compare.scope_hash("W1", None, ["T2", "T1"])
    second = compare.scope_hash("W1", None, ["T1", "T2"])
    assert first == second
    assert first != compare.scope_hash("W1", "D1", ["T1", "T2"])


# ---------------------------------------------------------------- 执行与聚合

def _patch_run(monkeypatch, teams):
    monkeypatch.setattr(compare, "resolve_scope", lambda *a, **k: {
        "workspace": {"id": "W1"}, "workspace_role": "owner",
        "department_id": None, "teams": teams,
    })
    monkeypatch.setattr(compare.engine, "ensure_registry", lambda conn: None)
    monkeypatch.setattr(compare.engine, "runtime_versions", lambda conn: (1, 1))
    monkeypatch.setattr(compare.db, "one", lambda *a, **k: None)
    monkeypatch.setattr(compare.db, "insert", lambda *a, **k: "c1")
    updates = []
    monkeypatch.setattr(compare.db, "update",
                        lambda conn, table, doc_id, patch: updates.append(patch))
    return updates


def test_run_aggregates_and_keeps_null_rate(monkeypatch):
    teams = [_team("T1", "A"), _team("T2", "B")]
    updates = _patch_run(monkeypatch, teams)

    views = {
        "T1": _view(2, 1, 0.5),
        "T2": _view(0, 0, None),
    }
    monkeypatch.setattr(compare.engine, "run",
                        lambda conn, tid, f, t, actor: views[tid])

    result = compare.run(None, "u1", "W1", "2026-11-10", "2026-11-11")

    assert result["id"] == "c1"
    assert result["status"] == "success"
    assert result["reused"] is False
    summary = result["summary"]
    assert summary["totals"] == {
        "teamCount": 2, "succeededCount": 2, "failedCount": 0,
        "expectedCount": 2, "submittedCount": 1,
        "submitRate": 0.5, "submitRateText": "50.0%",
    }
    assert [r["teamId"] for r in summary["teams"]] == ["T1", "T2"]
    assert summary["teams"][1]["submitRate"] is None
    assert summary["teams"][1]["submitRateText"] == "数据不足"
    assert updates[-1]["status"] == "success"


def test_run_marks_partial_failure_without_dropping_other_teams(monkeypatch):
    teams = [_team("T1", "A"), _team("T2", "B")]
    _patch_run(monkeypatch, teams)

    def fake_run(conn, tid, f, t, actor):
        if tid == "T2":
            raise RuntimeError("boom")
        return _view(3, 2, 2 / 3)

    monkeypatch.setattr(compare.engine, "run", fake_run)

    result = compare.run(None, "u1", "W1", "2026-11-10", "2026-11-11")

    assert result["status"] == "partial"
    summary = result["summary"]
    assert summary["totals"]["succeededCount"] == 1
    assert summary["totals"]["failedCount"] == 1
    assert summary["totals"]["expectedCount"] == 3
    failed = summary["teams"][1]
    assert failed["status"] == "failed"
    assert failed["expectedCount"] is None
    assert failed["submitRate"] is None
    assert "boom" in failed["errorMessage"]
    assert "boom" in result["errorMessage"]


def test_run_reuses_successful_comparison(monkeypatch):
    teams = [_team("T1", "A"), _team("T2", "B")]
    monkeypatch.setattr(compare, "resolve_scope", lambda *a, **k: {
        "workspace": {"id": "W1"}, "workspace_role": "owner",
        "department_id": None, "teams": teams,
    })
    monkeypatch.setattr(compare.engine, "ensure_registry", lambda conn: None)
    monkeypatch.setattr(compare.engine, "runtime_versions", lambda conn: (1, 1))
    monkeypatch.setattr(compare, "_find", lambda *a, **k: {
        "id": "c1", "workspace_id": "W1", "team_ids": ["T1", "T2"],
        "period_start": "2026-11-10", "period_end": "2026-11-11",
        "metric_version": 1, "rule_version": 1, "status": "success",
        "summary": {"teams": []}, "created_at": "2026-11-11T00:00:00.000Z",
    })
    monkeypatch.setattr(compare.engine, "run",
                        lambda *a, **k: pytest.fail("复用成功记录时不应重算"))

    result = compare.run(None, "u1", "W1", "2026-11-10", "2026-11-11")
    assert result["reused"] is True
    assert result["status"] == "success"


# ---------------------------------------------------------------- 查询权限

def test_list_filters_rows_outside_manager_scope(monkeypatch):
    ctx = _scope_ctx("member", [_team("T1", "A", "D1")], [_dept("D1")], {"D1"})
    monkeypatch.setattr(compare, "_scope_context", lambda *a, **k: ctx)
    rows = [
        {"id": "c1", "workspace_id": "W1", "team_ids": ["T1"], "status": "success",
         "period_start": "2026-11-10", "period_end": "2026-11-11",
         "created_at": "2026-11-11T00:00:00.000Z"},
        {"id": "c2", "workspace_id": "W1", "team_ids": ["T9"], "status": "success",
         "period_start": "2026-11-10", "period_end": "2026-11-11",
         "created_at": "2026-11-11T00:00:00.000Z"},
    ]
    monkeypatch.setattr(compare.db, "query", lambda *a, **k: rows)

    out = compare.list_comparisons(None, "u1", "W1")
    assert [row["id"] for row in out] == ["c1"]


def test_get_rejects_comparison_outside_scope(monkeypatch):
    ctx = _scope_ctx("member", [_team("T1", "A", "D1")], [_dept("D1")], {"D1"})
    monkeypatch.setattr(compare, "_scope_context", lambda *a, **k: ctx)
    monkeypatch.setattr(compare.db, "get_doc", lambda *a, **k: {
        "id": "c1", "workspace_id": "W1", "team_ids": ["T9"], "status": "success",
        "period_start": "2026-11-10", "period_end": "2026-11-11",
    })
    with pytest.raises(compare.CompareError, match="无权查看"):
        compare.get_view(None, "u1", "c1")
