"""契约回归：action 覆盖、JWT 往返、字段白名单、时间格式、幂等键定义。

这些测试不依赖真实 MySQL，可在无数据库环境下执行：
    cd server && python -m pytest -q
"""
import re
from pathlib import Path

import pytest

from app import auth, config, db
from app.handlers import HANDLERS, BusinessError, dispatch

# 旧云函数 handlers 表中在用的 22 个 action（逐一迁移，缺一即为回归）
LEGACY_ACTIONS = {
    "createTeam", "findTeam", "joinTeam", "getTeam", "updateTeamConfig",
    "getMyMember", "listMembers", "updateMember", "removeMember",
    "listTemplates", "listPublishedTemplates", "getTemplate", "createDraft",
    "updateTemplateRow", "deleteTemplateRow", "nextVersion", "publishTemplate",
    "getMyEntry", "saveEntry", "listMyEntries", "listTeamEntries", "log",
}

# P2 新增的 5 个填报任务 action
P2_ACTIONS = {
    "createReportTask", "listReportTasks", "getReportTask",
    "getReportTaskStatus", "closeReportTask",
}

# P3 新增的 8 个确定性分析 action
P3_ACTIONS = {
    "listAnalysisMetrics", "listAnalysisRules", "runAnalysis",
    "retryAnalysisTask", "listAnalysisTasks", "getAnalysisTask",
    "listAnalysisFindings", "getAnalysisOverview",
}

# P4 新增的 9 个组织与多工作空间 action
P4_ACTIONS = {
    "listMyWorkspaces", "switchWorkspace", "createWorkspace", "updateWorkspace",
    "listWorkspaceMembers", "updateWorkspaceMember",
    "listDepartments", "createDepartment", "updateDepartment",
}

# P5 新增的 3 个 Web 管理后台 action
P5_ACTIONS = {
    "confirmWebLogin", "getWorkspaceOverview", "listAuditLogs",
}

# P6 新增的 4 个消息通知与运行监控 action
P6_ACTIONS = {
    "getSubscribeTemplates", "getNotificationSettings", "saveNotificationSettings",
    "listNotificationLogs", "getRuntimeMonitor",
}

# B1 新增的 3 个横向对比 action
B1_ACTIONS = {
    "runAnalysisCompare", "getAnalysisCompare", "listAnalysisComparisons",
}

# B2 新增的 1 个个人统计 action
B2_ACTIONS = {"getMyStats"}

# B4 新增的 2 个模板 diff / 字段字典 action
B4_ACTIONS = {"diffTemplateVersions", "getTemplateFieldDictionary"}

# P12 新增的 4 个首页 Banner 管理与统计 action
P12_ACTIONS = {
    "listHomeBanners", "saveHomeBanner", "getBannerStats", "trackBannerEvent",
}

# P13 套餐与席位只读 action
P13_ACTIONS = {"getWorkspaceBilling"}

# P14 平台套餐目录与订阅总览只读 action
P14_ACTIONS = {"listBillingPlans", "listWorkspaceSubscriptions"}

# P16 虚拟支付订单：Web 只读列表，小程序下单与本人轮询
P16_ACTIONS = {"listBillingOrders", "createBillingOrder", "getBillingOrder"}

# listEntriesByUser 在旧云函数中零调用，审阅确认为死分支，本次清理未迁移
REMOVED_DEAD_ACTIONS = {"listEntriesByUser"}


def test_all_legacy_actions_migrated():
    assert LEGACY_ACTIONS <= set(HANDLERS)
    assert not (REMOVED_DEAD_ACTIONS & set(HANDLERS))


def test_all_actions_registered():
    assert set(HANDLERS) == (LEGACY_ACTIONS | P2_ACTIONS | P3_ACTIONS
                             | P4_ACTIONS | P5_ACTIONS | P6_ACTIONS
                             | B1_ACTIONS | B2_ACTIONS | B4_ACTIONS
                             | P12_ACTIONS | P13_ACTIONS | P14_ACTIONS
                             | P16_ACTIONS)
    assert len(HANDLERS) == 68


def test_action_metadata_complete():
    """每个 action 都必须有元数据，且 HANDLERS/白名单由元数据派生。"""
    from app.handlers import ACTIONS, HANDLERS, MINI_ONLY_ACTIONS, WEB_ACTIONS

    assert set(ACTIONS) == set(HANDLERS)
    for meta in ACTIONS.values():
        assert meta.summary, meta.name
        assert meta.module in {
            "teams", "members", "templates", "entries", "audit", "tasks",
            "analysis", "compare", "stats", "workspaces", "web", "notify",
            "banners", "billing",
        }
        assert meta.handler is HANDLERS[meta.name]
        assert not (meta.web and meta.mini_only)

    assert WEB_ACTIONS == frozenset(n for n, m in ACTIONS.items() if m.web)
    assert MINI_ONLY_ACTIONS == frozenset({
        "confirmWebLogin", "createBillingOrder", "getBillingOrder",
    })


def test_unknown_action_raises_business_error():
    with pytest.raises(BusinessError, match="未知操作"):
        dispatch(None, "openid-x", {"action": "notExist"})


def test_jwt_roundtrip(monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "unit-test-secret-0123456789abcdef")
    token = auth.issue_token("openid-abc", "unionid-1")
    assert auth.extract_uid("Bearer " + token) == "openid-abc"


def test_jwt_rejects_tampered_and_malformed(monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "unit-test-secret-0123456789abcdef")
    assert auth.extract_uid(None) is None
    assert auth.extract_uid("Basic abc") is None
    assert auth.extract_uid("Bearer garbage") is None
    token = auth.issue_token("openid-abc")
    flipped = ("A" if token[0] != "A" else "B") + token[1:]
    assert auth.extract_uid("Bearer " + flipped) is None


def test_expired_token_rejected(monkeypatch):
    import time

    import jwt
    monkeypatch.setattr(config, "JWT_SECRET", "unit-test-secret-0123456789abcdef")
    now = int(time.time())
    expired = jwt.encode(
        {"sub": "openid-abc", "iss": auth.JWT_ISS, "iat": now - 7200, "exp": now - 3600},
        config.JWT_SECRET, algorithm=auth.JWT_ALG,
    )
    assert auth.extract_uid("Bearer " + expired) is None


def test_now_iso_matches_js_to_iso_string():
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", db.now_iso())


def test_string_ids_match_legacy_oid_shape():
    assert re.fullmatch(r"[0-9a-f]{24}", db.gen_id())


def test_json_column_mapping_covers_all_tables():
    assert set(db.JSON_COLUMNS) == {
        "workspaces", "departments", "workspace_members",
        "teams", "members", "form_templates", "daily_entries", "audit_logs",
        "report_tasks", "analysis_metrics", "analysis_rules", "analysis_tasks",
        "analysis_results", "analysis_findings", "analysis_comparisons",
        "web_login_tickets",
        "notification_settings", "notification_logs", "scheduler_heartbeats",
        "home_banners", "banner_daily_stats",
        "plans", "workspace_subscriptions",
        "billing_orders", "billing_subscription_baselines",
    }
    assert db.JSON_COLUMNS["workspaces"] == ["config"]
    assert "form_data" in db.JSON_COLUMNS["daily_entries"]
    assert "fields" in db.JSON_COLUMNS["form_templates"]
    assert db.JSON_COLUMNS["report_tasks"] == ["scope"]
    assert db.JSON_COLUMNS["analysis_rules"] == ["params"]
    assert db.JSON_COLUMNS["analysis_results"] == ["summary", "data_quality"]
    assert db.JSON_COLUMNS["analysis_comparisons"] == ["team_ids", "summary"]
    assert db.JSON_COLUMNS["web_login_tickets"] == ["workspace_ids"]
    assert db.JSON_COLUMNS["notification_logs"] == ["payload"]
    assert db.JSON_COLUMNS["notification_settings"] == []
    assert db.JSON_COLUMNS["plans"] == ["features"]
    assert db.JSON_COLUMNS["workspace_subscriptions"] == []
    assert db.JSON_COLUMNS["billing_orders"] == []
    assert db.JSON_COLUMNS["billing_subscription_baselines"] == ["snapshot"]


def test_archive_tables_excluded_from_json_whitelist():
    """P10 决策固化：归档表短期无读取入口，仅原生 SQL 访问。

    不纳入 db.JSON_COLUMNS（detail/payload 不自动反序列化），也不得进入
    db._ALLOWED_TABLES，否则 db.get_doc/insert/update 会放开对归档表的读写。
    若后续确定要做归档查询，必须同步把两张归档表加入 JSON_COLUMNS 并补
    反序列化回归测试——届时本测试与 DEVELOPMENT.md 的决策记录需一起更新。
    """
    archive_tables = {"audit_logs_archive", "notification_logs_archive"}
    assert archive_tables.isdisjoint(db.JSON_COLUMNS)
    for table in archive_tables:
        with pytest.raises(ValueError):
            db._check_table(table)


def test_schema_has_required_unique_keys():
    sql = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text("utf-8")
    for key in (
        "uk_workspaces_code", "uk_dept_ws_parent_name", "uk_ws_member",
        "uk_teams_team_id", "uk_members_team_user",
        "uk_tpl_team_id_ver", "uk_entry_team_user_date", "uk_task_team_key",
        "uk_metric_code_ver", "uk_rule_code_ver", "uk_analysis_idem",
        "uk_result_task", "uk_finding_task_code", "uk_compare_idem", "uk_web_ticket",
        "uk_notification_setting", "uk_notify_dedupe", "uk_scheduler_job",
        "uk_home_banner_slot", "uk_banner_stat_date",
        "uk_plans_code", "uk_ws_subscription",
        "uk_billing_order_no", "uk_billing_wx_order", "uk_billing_baseline_ws",
    ):
        assert key in sql


def test_notify_dedupe_isolated_by_scope():
    """去重键必须带 scope_key，否则同一用户跨团队会互相吞通知。"""
    sql = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text("utf-8")
    assert ("UNIQUE KEY `uk_notify_dedupe` "
            "(`user_id`, `notify_type`, `scope_key`, `period_key`)") in sql


def test_illegal_identifiers_rejected():
    with pytest.raises(ValueError):
        db._check_table("teams; DROP TABLE members")
    with pytest.raises(ValueError):
        db._check_table("unknown_table")
    with pytest.raises(ValueError):
        db._check_column("name); DROP TABLE members; --")
    assert db._check_table("daily_entries") == "daily_entries"
    assert db._check_column("effective_from") == "effective_from"


def test_entry_payload_whitelist_strips_identity():
    """客户端伪造 user_id 必须被 _clean_payload 丢弃。"""
    from app.handlers.entries import _clean_payload
    cleaned = _clean_payload({
        "team_id": "T1", "entry_date": "2026-11-09",
        "user_id": "attacker-openid", "status": "submitted",
        "id": "forged-id", "role": "owner",
    })
    assert "user_id" not in cleaned
    assert "id" not in cleaned
    assert "role" not in cleaned
    assert cleaned["team_id"] == "T1"


# ---- 业务流程回归（对应 2026-11-09 全链路走查的 P0/P1 修复）----

def test_submitted_rows_validated_by_template_fields():
    """服务端必须复核必填、数字、范围、整数与选项，不能只信前端。"""
    from app.handlers.entries import _validate_rows
    fields = [
        {"fieldKey": "visits", "label": "到访", "type": "integer", "required": True,
         "validation": {"min": 0, "max": 100}, "options": []},
        {"fieldKey": "channel", "label": "渠道", "type": "select", "required": False,
         "options": ["抖音", "视频号"], "validation": {}},
    ]
    rows = [{"rowId": "r1", "values": {"visits": 3, "channel": "抖音"}}]
    _validate_rows(fields, rows)
    with pytest.raises(BusinessError, match="必填项"):
        _validate_rows(fields, [{"rowId": "r1", "values": {"channel": "抖音"}}])
    with pytest.raises(BusinessError, match="必须是数字"):
        _validate_rows(fields, [{"rowId": "r1", "values": {"visits": "abc"}}])
    with pytest.raises(BusinessError, match="不能大于"):
        _validate_rows(fields, [{"rowId": "r1", "values": {"visits": 101}}])
    with pytest.raises(BusinessError, match="必须是整数"):
        _validate_rows(fields, [{"rowId": "r1", "values": {"visits": 1.5}}])
    with pytest.raises(BusinessError, match="选项不合法"):
        _validate_rows(fields, [{"rowId": "r1", "values": {"visits": 1, "channel": "小红书"}}])


def test_publish_keeps_draft_effective_date(monkeypatch):
    """发布不得用前端 today 覆盖管理员预设的生效日。"""
    from app.handlers import templates as tpl
    draft = {
        "id": "tpl-id", "team_id": "T1", "template_id": "tpl_1", "version": 2,
        "status": "draft", "effective_from": "2026-12-01", "name": "日报",
        "fields": [], "scope": {"type": "all"},
    }
    updates = []
    monkeypatch.setattr(tpl.db, "get_doc", lambda *a, **k: draft)
    monkeypatch.setattr(tpl.db, "now_iso", lambda: "2026-11-09T00:00:00.000Z")
    monkeypatch.setattr(tpl.db, "query", lambda *a, **k: [])
    monkeypatch.setattr(tpl.db, "insert", lambda *a, **k: "audit-id")
    monkeypatch.setattr(tpl.db, "update",
                        lambda conn, table, doc_id, patch: updates.append((table, patch)))
    # 团队行锁返回一行；版本号无冲突
    monkeypatch.setattr(tpl.db, "one",
                        lambda *a, **k: {"id": "team-row"} if "FOR UPDATE" in a[1] else None)
    monkeypatch.setattr(tpl, "require_manager",
                        lambda *a, **k: {"user_id": "u1", "role": "owner"})
    result = tpl.publish_template(None, "u1", {"id": "tpl-id", "today": "2026-11-09"})
    assert result["effective_from"] == "2026-12-01"
    assert updates[0][1]["status"] == "published"
    assert updates[0][1]["effective_from"] == "2026-12-01"


def test_create_team_allows_second_workspace(monkeypatch):
    """P4 起一人可属多空间：创建第二个团队不再被拦截，且各自落在独立空间。"""
    from app.handlers import teams as tm
    created = []

    monkeypatch.setattr(tm, "_pick_team_code", lambda conn: "TAAAAAA")
    monkeypatch.setattr(tm.org, "create_workspace_record",
                        lambda conn, uid, name, member_name, workspace_code=None: {
                            "workspace": {"id": "ws-%s" % workspace_code,
                                          "workspace_code": workspace_code,
                                          "name": name, "owner_uid": uid,
                                          "config": {}, "created_at": "x"}})
    monkeypatch.setattr(tm.org, "ensure_workspace_member", lambda *a, **k: {})
    monkeypatch.setattr(tm.db, "now_iso", lambda: "2026-11-14T00:00:00.000Z")
    monkeypatch.setattr(tm.db, "insert",
                        lambda conn, table, data: created.append((table, data)) or "id-1")
    monkeypatch.setattr(tm, "audit", lambda *a, **k: None)

    result = tm.create_team(None, "openid-x", {"name": "第二个团队", "memberName": "张三"})
    assert result["team"]["workspace_id"] == "ws-WTAAAAAA"
    assert [t for t, _ in created] == ["teams", "members"]


def test_join_team_allows_second_workspace(monkeypatch):
    """已在 A 队的用户可加入 B 队，并自动补 B 空间成员。"""
    from app.handlers import teams as tm
    joined = {}
    monkeypatch.setattr(tm, "find_team_by_id",
                        lambda *a, **k: {"team_id": "T2", "name": "B队",
                                         "workspace_id": "ws-B", "department_id": None})
    monkeypatch.setattr(tm.db, "one", lambda *a, **k: None)
    monkeypatch.setattr(tm.db, "now_iso", lambda: "2026-11-14T00:00:00.000Z")
    monkeypatch.setattr(tm.db, "insert", lambda *a, **k: "m-2")
    monkeypatch.setattr(tm, "audit", lambda *a, **k: None)
    monkeypatch.setattr(
        tm.org, "ensure_workspace_member",
        lambda conn, ws, uid, name, role="member": joined.update(
            {"workspace_id": ws, "user_id": uid, "role": role}))

    result = tm.join_team(None, "openid-x", {"teamId": "T2", "memberName": "张三"})
    assert result["team_id"] == "T2"
    assert joined == {"workspace_id": "ws-B", "user_id": "openid-x", "role": "member"}


def test_disabled_member_gets_clear_error(monkeypatch):
    """停用成员应得到明确提示，而不是被前端误判成未登录。"""
    from app.handlers import members as m
    monkeypatch.setattr(m, "find_member_by_uid",
                        lambda *a, **k: {"user_id": "u1", "status": "disabled"})
    with pytest.raises(BusinessError, match="停用"):
        m.get_my_member(None, "u1", {})


# ---- 边界与打磨回归（对应 2026-11-09 全链路走查的 P2 修复）----

def test_entry_date_window_rejects_future_and_stale_dates():
    """补录窗口必须在服务端独立校验，不能只信前端日历。"""
    from datetime import datetime, timedelta, timezone

    from app.handlers.entries import BACKFILL_DAYS, _check_entry_date

    assert BACKFILL_DAYS == 31
    now = datetime.now(timezone.utc)
    assert _check_entry_date(now.strftime("%Y-%m-%d")) == now.strftime("%Y-%m-%d")
    assert _check_entry_date((now - timedelta(days=7)).strftime("%Y-%m-%d"))
    with pytest.raises(BusinessError, match="补录范围"):
        _check_entry_date((now + timedelta(days=10)).strftime("%Y-%m-%d"))
    with pytest.raises(BusinessError, match="补录范围"):
        _check_entry_date((now - timedelta(days=90)).strftime("%Y-%m-%d"))
    with pytest.raises(BusinessError, match="格式"):
        _check_entry_date("2026/11/09")


def test_list_team_entries_pagination_and_stable_order(monkeypatch):
    """分页参数生效、排序稳定，且非法 page/pageSize 被夹到安全范围。"""
    from app.handlers import entries as en
    captured = {}
    monkeypatch.setattr(en, "require_manager",
                        lambda *a, **k: {"user_id": "u1", "team_id": "T1"})

    def fake_query(conn, sql, args=None):
        captured["sql"] = sql
        captured["args"] = args
        return []

    monkeypatch.setattr(en.db, "query", fake_query)
    payload = {
        "teamId": "T1", "from": "2026-11-01", "to": "2026-11-30",
        "page": 2, "pageSize": 500,
    }
    assert en.list_team_entries(None, "u1", payload) == []
    assert "ORDER BY entry_date DESC, id DESC" in captured["sql"]
    assert "LIMIT %s OFFSET %s" in captured["sql"]
    assert captured["args"] == ("T1", "2026-11-01", "2026-11-30", 500, 1000)

    en.list_team_entries(None, "u1", dict(payload, page="bad", pageSize=99999))
    assert captured["args"][-2:] == (1000, 0)


def test_draft_template_preview_requires_manager(monkeypatch):
    """草稿/归档模板只有管理员可读；已发布版本对普通成员开放。"""
    from app.handlers import templates as tpl
    calls = []
    row = {"id": "t1", "team_id": "T1", "status": "draft"}
    monkeypatch.setattr(tpl.db, "get_doc", lambda *a, **k: row)
    monkeypatch.setattr(tpl, "require_manager", lambda *a, **k: calls.append("manager"))
    monkeypatch.setattr(tpl, "require_member", lambda *a, **k: calls.append("member"))

    tpl.get_template(None, "u1", {"id": "t1"})
    assert calls == ["manager"]

    row["status"] = "published"
    tpl.get_template(None, "u1", {"id": "t1"})
    assert calls == ["manager", "member"]


def test_publish_resolves_concurrent_version_conflict(monkeypatch):
    """两个管理员基于同一版本建草稿时，发布应顺延版本号而不是撞唯一键。"""
    from app.handlers import templates as tpl
    draft = {
        "id": "tpl-new", "team_id": "T1", "template_id": "tpl_1", "version": 2,
        "status": "draft", "effective_from": "2026-12-01", "name": "日报",
        "fields": [], "scope": {"type": "all"},
    }
    updates = []
    locked = []

    def fake_one(conn, sql, args=None):
        if "FOR UPDATE" in sql:
            locked.append(sql)
            return {"id": "team-row"}
        if "SELECT id FROM `form_templates`" in sql:
            return {"id": "tpl-old"}  # 同版本已存在 -> 冲突
        if "MAX(version)" in sql:
            return {"v": 3}
        return None

    monkeypatch.setattr(tpl.db, "get_doc", lambda *a, **k: draft)
    monkeypatch.setattr(tpl.db, "one", fake_one)
    monkeypatch.setattr(tpl.db, "now_iso", lambda: "2026-11-09T00:00:00.000Z")
    monkeypatch.setattr(tpl.db, "query", lambda *a, **k: [])
    monkeypatch.setattr(tpl.db, "insert", lambda *a, **k: "audit-id")
    monkeypatch.setattr(tpl.db, "update",
                        lambda conn, table, doc_id, patch: updates.append((table, patch)))
    monkeypatch.setattr(tpl, "require_manager",
                        lambda *a, **k: {"user_id": "u1", "role": "owner"})

    result = tpl.publish_template(None, "u1", {"id": "tpl-new", "today": "2026-11-09"})
    assert locked and "FOR UPDATE" in locked[0]
    assert result["version"] == 4
    assert updates[0][1]["version"] == 4
    assert result["effective_from"] == "2026-12-01"


# ---- P15 防回退（个人收款码与人工审核已停止，由 P16 虚拟支付替代）----

P15_FORBIDDEN_MARKERS = ("qr", "receipt", "manualreview", "offlinepay")


def test_p15_stopped_has_no_active_action_or_route():
    """P15 已停止：action 与路由中不得再出现收款码/人工审核类活动入口。"""
    offenders = sorted(
        name for name in HANDLERS
        if any(marker in name.lower() for marker in P15_FORBIDDEN_MARKERS)
    )
    assert offenders == []

    from app import main

    p15_routes = sorted(
        route.path for route in main.app.routes
        if any(marker in getattr(route, "path", "").lower()
               for marker in ("qr", "receipt"))
    )
    assert p15_routes == []
