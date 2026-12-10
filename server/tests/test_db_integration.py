"""真实 MySQL 集成测试（P1）。

默认跳过；设置 `TEST_MYSQL_URL` 后运行：

    TEST_MYSQL_URL=mysql://root:test@127.0.0.1:3308/jinribao_it \
      python -m pytest -q tests/test_db_integration.py

测试会 **DROP 并重建 URL 中的数据库**，必须指向一次性库（禁止指向 jinribao）。
本地起库示例见 `server/README.md`「真实 MySQL 集成测试」。

覆盖范围：
1. schema.sql 能在真实 MySQL 8 上完整建表（含 P16 虚拟支付订单与订阅基线表）；
2. p2–p16 全部迁移脚本可重复执行且最终结构正确；
3. 通知去重在真实唯一键下按团队隔离、同团队仍去重；
4. 订阅设置 upsert 只保留一行；
5. 关键唯一索引的列顺序与契约一致；
6. analysis_tasks 的 workspace_id 列与索引存在；
7. analysis_comparisons 的幂等键列顺序与契约一致；
8. P10 日志归档表主键与时间索引存在，可重复执行迁移；
9. P10 心跳增强列（时区、预期执行、耗时、归档计数）在真实库上齐全；
10. P10 retention 端到端：过期行归档+删除、归档数=源减少数、重跑幂等；结构漂移时不删源表（真实库验证批次 3 的删除前校验）。
"""
import os
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

pymysql = pytest.importorskip("pymysql")

from app import db  # noqa: E402
from app.services import billing_orders, notify  # noqa: E402

SERVER_DIR = Path(__file__).resolve().parent.parent
SQL_DIR = SERVER_DIR / "sql"
SCHEMA = SQL_DIR / "schema.sql"
MIGRATIONS = (
    SQL_DIR / "migrate_p2_report_tasks.sql",
    SQL_DIR / "migrate_p3_analysis.sql",
    SQL_DIR / "migrate_p4_workspaces.sql",
    SQL_DIR / "migrate_p5_web_tickets.sql",
    SQL_DIR / "migrate_p6_notifications.sql",
    SQL_DIR / "migrate_p6_heartbeat.sql",
    SQL_DIR / "migrate_p7_notify_scope.sql",
    SQL_DIR / "migrate_p8_analysis_workspace.sql",
    SQL_DIR / "migrate_p9_analysis_comparisons.sql",
    SQL_DIR / "migrate_p10_log_archive.sql",
    SQL_DIR / "migrate_p10_log_retention_index.sql",
    SQL_DIR / "migrate_p10_heartbeat_metrics.sql",
    SQL_DIR / "migrate_p11_home_banners.sql",
    SQL_DIR / "migrate_p12_banner_stats.sql",
    SQL_DIR / "migrate_p13_billing.sql",
    SQL_DIR / "migrate_p16_virtual_payment.sql",
)

EXPECTED_TABLES = {
    "workspaces", "departments", "workspace_members", "teams", "members",
    "form_templates", "daily_entries", "report_tasks",
    "analysis_metrics", "analysis_rules", "analysis_tasks",
    "analysis_results", "analysis_findings", "analysis_comparisons", "audit_logs",
    "web_login_tickets", "notification_settings", "notification_logs",
    "scheduler_heartbeats", "audit_logs_archive", "notification_logs_archive",
    "home_banners", "banner_daily_stats",
    "plans", "workspace_subscriptions",
    "billing_orders", "billing_subscription_baselines",
}

TEST_URL = os.environ.get("TEST_MYSQL_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not TEST_URL, reason="未设置 TEST_MYSQL_URL，跳过真实 MySQL 集成测试"
)

_DB = ""


def _parse_url(url: str) -> dict:
    parsed = urlparse(url)
    database = unquote(parsed.path.lstrip("/"))
    if not parsed.hostname or not database:
        raise RuntimeError("TEST_MYSQL_URL 格式应为 mysql://user:pass@host:port/dbname")
    if database in ("jinribao", "mysql", "sys", "information_schema", "performance_schema"):
        raise RuntimeError(
            "TEST_MYSQL_URL 指向了不可删除的库 %r；测试会 DROP DATABASE，请使用一次性库名"
            % database
        )
    return {
        "host": parsed.hostname,
        "port": parsed.port or 3306,
        "user": unquote(parsed.username or "root"),
        "password": unquote(parsed.password or ""),
        "database": database,
    }


def _run_script(conn, path: Path) -> None:
    """执行整份 SQL 文件（多语句 + PREPARE），把库名替换为测试库。"""
    sql = path.read_text("utf-8").replace("`jinribao`", "`%s`" % _DB)
    with conn.cursor() as cur:
        cur.execute(sql)
        while cur.nextset():
            pass


@pytest.fixture(scope="session")
def conn():
    global _DB
    cfg = _parse_url(TEST_URL)
    _DB = cfg["database"]

    admin = pymysql.connect(
        host=cfg["host"], port=cfg["port"], user=cfg["user"],
        password=cfg["password"], charset="utf8mb4", autocommit=True,
    )
    with admin.cursor() as cur:
        cur.execute("DROP DATABASE IF EXISTS `%s`" % _DB)
        cur.execute(
            "CREATE DATABASE `%s` DEFAULT CHARACTER SET utf8mb4 "
            "COLLATE utf8mb4_0900_ai_ci" % _DB
        )
    admin.close()

    connection = pymysql.connect(
        host=cfg["host"], port=cfg["port"], user=cfg["user"],
        password=cfg["password"], database=_DB, charset="utf8mb4",
        autocommit=True, cursorclass=pymysql.cursors.DictCursor,
        client_flag=pymysql.constants.CLIENT.MULTI_STATEMENTS,
    )
    _run_script(connection, SCHEMA)
    try:
        yield connection
    finally:
        connection.close()


def _index_columns(conn, table: str, index: str):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COLUMN_NAME FROM information_schema.STATISTICS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND INDEX_NAME = %s "
            "ORDER BY SEQ_IN_INDEX",
            (_DB, table, index),
        )
        return [row["COLUMN_NAME"] for row in cur.fetchall()]


def test_schema_creates_all_tables(conn):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s",
            (_DB,),
        )
        created = {row["TABLE_NAME"] for row in cur.fetchall()}
    assert EXPECTED_TABLES <= created


def test_migrations_are_idempotent(conn):
    for path in MIGRATIONS:
        _run_script(conn, path)
        _run_script(conn, path)

    assert _index_columns(conn, "notification_logs", "uk_notify_dedupe") == [
        "user_id", "notify_type", "scope_key", "period_key",
    ]
    assert _index_columns(conn, "audit_logs_archive", "idx_audit_archive_time") == [
        "created_at",
    ]
    assert _index_columns(conn, "notification_logs_archive", "idx_notify_archive_time") == [
        "created_at",
    ]
    # P10 源日志表独立 created_at 索引（归档清理全局范围查询走索引）
    assert _index_columns(conn, "audit_logs", "idx_audit_logs_created_at") == [
        "created_at",
    ]
    assert _index_columns(conn, "notification_logs", "idx_notification_logs_created_at") == [
        "created_at",
    ]


def test_retention_query_uses_created_at_index(conn):
    """归档清理的全局 `WHERE created_at < ? ORDER BY created_at LIMIT N` 必须走独立索引。

    现有复合索引以 team_id / workspace_id 开头，最左前缀不匹配；缺少独立 created_at
    索引时日志量大后退化为全表扫描。本测试用 EXPLAIN 固化执行计划：
    - key 必须是 idx_*_created_at（走索引）；
    - 混合插入过期与未过期行，让范围谓词真正过滤，type 为 range / index（非 ALL）。
    用独立 user_id 与 finally 清理，避免污染共享会话连接的其他用例。
    """
    cutoff = "2026-01-01T00:00:00.000Z"
    old = "2020-01-01T00:00:00.000Z"   # 过期（< cutoff）
    recent = "2027-01-01T00:00:00.000Z"  # 未过期（> cutoff）

    def rid(prefix: str, suffix: str) -> str:
        # "itix"(4) + prefix(1) + suffix*19(19) = 24，匹配 CHAR(24)
        return "itix" + prefix + suffix * 19

    ids = []
    try:
        with conn.cursor() as cur:
            # 各插入 6 行：3 过期 + 3 未过期，使范围谓词只命中子集
            for i, created in enumerate((old, old, old, recent, recent, recent)):
                suffix = chr(ord("a") + i)
                aid = rid("a", suffix)
                nid = rid("n", suffix)
                ids.extend((aid, nid))
                cur.execute(
                    "INSERT INTO `audit_logs` (`id`, `team_id`, `workspace_id`, "
                    "`actor`, `action`, `detail`, `created_at`) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (aid, "T" + suffix, "W" + suffix, "it-idx-actor",
                     "it.action", None, created),
                )
                cur.execute(
                    "INSERT INTO `notification_logs` (`id`, `workspace_id`, `team_id`, "
                    "`scope_key`, `user_id`, `notify_type`, `period_key`, `status`, "
                    "`payload`, `created_at`) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (nid, "W" + suffix, "T" + suffix, "T" + suffix, "it-idx-user",
                     "daily_remind", "daily:2020-01-0" + suffix, "skipped", None, created),
                )
            cur.execute(
                "EXPLAIN SELECT `id` FROM `audit_logs` WHERE `created_at` < %s "
                "ORDER BY `created_at` ASC LIMIT %s", (cutoff, 500))
            audit_plan = cur.fetchone()
            cur.execute(
                "EXPLAIN SELECT `id` FROM `notification_logs` WHERE `created_at` < %s "
                "ORDER BY `created_at` ASC LIMIT %s", (cutoff, 500))
            notify_plan = cur.fetchone()
    finally:
        with conn.cursor() as cur:
            if ids:
                marks = ", ".join(["%s"] * len(ids))
                cur.execute("DELETE FROM `audit_logs` WHERE `id` IN (%s)" % marks, ids)
                cur.execute(
                    "DELETE FROM `notification_logs` WHERE `id` IN (%s)" % marks, ids)

    assert audit_plan["key"] == "idx_audit_logs_created_at"
    assert audit_plan["type"] in ("range", "index")
    assert notify_plan["key"] == "idx_notification_logs_created_at"
    assert notify_plan["type"] in ("range", "index")


def _count_ids_in(cur, table: str, ids) -> int:
    """统计指定表中命中 id 列表的行数（空列表返回 0，避免生成空 IN）。"""
    if not ids:
        return 0
    marks = ", ".join(["%s"] * len(ids))
    cur.execute(
        "SELECT COUNT(*) AS c FROM `%s` WHERE `id` IN (%s)" % (table, marks), ids)
    return cur.fetchone()["c"]


def test_retention_end_to_end_archive_delete_and_rerun(conn):
    """真实 MySQL 端到端验证 P10 归档留存链路：

    插入过期行 → run_retention → 归档新增 = 源表减少、源表过期行清零 → 重跑不重复
    （归档表行数不变、源表不变、计数全 0）。用独立标记 id + finally 清理，避免污染
    共享会话连接的其他用例。
    """
    from app.services import retention

    old = "2020-01-01T00:00:00.000Z"  # 远早于默认 *_RETENTION_DAYS=180，确定过期

    def rid(tag: str, fill: str) -> str:
        return "itrt" + tag + fill * 19  # 4 + 1 + 19 = 24 → CHAR(24)

    audit_ids = [rid("a", chr(ord("a") + i)) for i in range(3)]
    notify_ids = [rid("n", chr(ord("a") + i)) for i in range(3)]
    try:
        with conn.cursor() as cur:
            for aid in audit_ids:
                cur.execute(
                    "INSERT INTO `audit_logs` (`id`, `team_id`, `workspace_id`, "
                    "`actor`, `action`, `detail`, `created_at`) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (aid, "T" + aid[-1], "W" + aid[-1], "it-rt-actor",
                     "it.rt.action", None, old),
                )
            for nid in notify_ids:
                cur.execute(
                    "INSERT INTO `notification_logs` (`id`, `workspace_id`, "
                    "`team_id`, `scope_key`, `user_id`, `notify_type`, "
                    "`period_key`, `status`, `payload`, `created_at`) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (nid, "W" + nid[-1], "T" + nid[-1], "T" + nid[-1], "it-rt-user",
                     "daily_remind", "daily:rt:" + nid[-1], "skipped", None, old),
                )

        stats = retention.run_retention(conn)

        with conn.cursor() as cur:
            audit_src = _count_ids_in(cur, "audit_logs", audit_ids)
            notify_src = _count_ids_in(cur, "notification_logs", notify_ids)
            audit_arc = _count_ids_in(cur, "audit_logs_archive", audit_ids)
            notify_arc = _count_ids_in(cur, "notification_logs_archive", notify_ids)

        # 归档新增数 = 源表减少数；过期行全部从源表迁入归档表
        assert stats["archived_count"] == stats["source_deleted_count"] == 6
        assert audit_src == 0 and notify_src == 0
        assert audit_arc == 3 and notify_arc == 3

        # 重跑：幂等，不重复归档、不重复删除
        stats2 = retention.run_retention(conn)
        with conn.cursor() as cur:
            audit_src_2 = _count_ids_in(cur, "audit_logs", audit_ids)
            notify_src_2 = _count_ids_in(cur, "notification_logs", notify_ids)
            audit_arc_2 = _count_ids_in(cur, "audit_logs_archive", audit_ids)
            notify_arc_2 = _count_ids_in(cur, "notification_logs_archive", notify_ids)

        assert stats2["archived_count"] == 0
        assert stats2["source_deleted_count"] == 0
        assert audit_src_2 == 0 and notify_src_2 == 0
        assert audit_arc_2 == 3 and notify_arc_2 == 3
    finally:
        with conn.cursor() as cur:
            for ids, src, arc in (
                (audit_ids, "audit_logs", "audit_logs_archive"),
                (notify_ids, "notification_logs", "notification_logs_archive"),
            ):
                if ids:
                    marks = ", ".join(["%s"] * len(ids))
                    cur.execute(
                        "DELETE FROM `%s` WHERE `id` IN (%s)" % (src, marks), ids)
                    cur.execute(
                        "DELETE FROM `%s` WHERE `id` IN (%s)" % (arc, marks), ids)


def test_retention_structure_drift_does_not_delete_source(conn):
    """结构漂移时归档写入被 INSERT IGNORE 吞掉，批次 3 的删除前校验必须阻止源表删除。

    给归档表加一个 NOT NULL 列并配套 CHECK 拒绝其隐式默认值，使 INSERT IGNORE 无法写入
    该列、静默写 0 行（INSERT IGNORE 会吞掉约束错误而非抛错）；run_retention 的删除前
    校验应发现归档表 0 行 ≠ 源表选中 3 行，抛 RuntimeError，且源表过期行仍在、归档表无
    新行（校验在 DELETE 之前，源表不动）。finally 恢复表结构并清理测试行。
    """
    from app.services import retention

    old = "2020-01-01T00:00:00.000Z"  # 远早于默认 *_RETENTION_DAYS=180，确定过期

    def rid(fill: str) -> str:
        return "itdr" + "a" + fill * 19  # 4 + 1 + 19 = 24 → CHAR(24)

    audit_ids = [rid(chr(ord("a") + i)) for i in range(3)]
    drifted = False
    try:
        with conn.cursor() as cur:
            # 保证归档表为空，使 ADD COLUMN ... NOT NULL 无默认可成功（存量行会报错）
            cur.execute("DELETE FROM `audit_logs_archive`")
            for aid in audit_ids:
                cur.execute(
                    "INSERT INTO `audit_logs` (`id`, `team_id`, `workspace_id`, "
                    "`actor`, `action`, `detail`, `created_at`) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (aid, "T" + aid[-1], "W" + aid[-1], "it-dr-actor",
                     "it.dr.action", None, old),
                )
            cur.execute(
                "ALTER TABLE `audit_logs_archive` "
                "ADD COLUMN `drift_marker` VARCHAR(10) NOT NULL, "
                "ADD CONSTRAINT `chk_drift_marker` CHECK (`drift_marker` <> '')")
            drifted = True
            src_before = _count_ids_in(cur, "audit_logs", audit_ids)
            arc_before = _count_ids_in(cur, "audit_logs_archive", audit_ids)

        with pytest.raises(RuntimeError):
            retention.run_retention(conn)

        with conn.cursor() as cur:
            src_after = _count_ids_in(cur, "audit_logs", audit_ids)
            arc_after = _count_ids_in(cur, "audit_logs_archive", audit_ids)
        assert src_after == src_before == 3  # 源表未删
        assert arc_after == arc_before == 0  # 归档表未写入
    finally:
        with conn.cursor() as cur:
            if drifted:
                cur.execute(
                    "ALTER TABLE `audit_logs_archive` "
                    "DROP CONSTRAINT `chk_drift_marker`, DROP COLUMN `drift_marker`")
            if audit_ids:
                marks = ", ".join(["%s"] * len(audit_ids))
                cur.execute(
                    "DELETE FROM `audit_logs` WHERE `id` IN (%s)" % marks, audit_ids)
                cur.execute(
                    "DELETE FROM `audit_logs_archive` WHERE `id` IN (%s)" % marks,
                    audit_ids)


HEARTBEAT_METRIC_COLUMNS = {
    "next_run_at", "tz", "expected_run_at", "duration_ms",
    "archived_count", "source_deleted_count",
    "consecutive_failures", "zero_archive_days",
}


def test_heartbeat_metrics_columns_exist(conn):
    """P10 心跳增强迁移后，真实库存在全部指标列。"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'scheduler_heartbeats'",
            (_DB,),
        )
        columns = {row["COLUMN_NAME"] for row in cur.fetchall()}
    assert HEARTBEAT_METRIC_COLUMNS <= columns


def test_key_unique_indexes_match_contract(conn):
    assert _index_columns(conn, "daily_entries", "uk_entry_team_user_date") == [
        "team_id", "user_id", "entry_date",
    ]
    assert _index_columns(conn, "notification_settings", "uk_notification_setting") == [
        "workspace_id", "user_id", "notify_type",
    ]
    assert _index_columns(conn, "scheduler_heartbeats", "uk_scheduler_job") == ["job_id"]
    assert _index_columns(conn, "home_banners", "uk_home_banner_slot") == ["slot"]
    assert _index_columns(conn, "banner_daily_stats", "uk_banner_stat_date") == [
        "banner_id", "stat_date",
    ]
    assert _index_columns(conn, "plans", "uk_plans_code") == ["code"]
    assert _index_columns(conn, "workspace_subscriptions", "uk_ws_subscription") == [
        "workspace_id",
    ]
    assert _index_columns(conn, "billing_orders", "uk_billing_order_no") == ["order_no"]
    assert _index_columns(conn, "billing_orders", "idx_billing_order_ws") == [
        "workspace_id", "created_at",
    ]
    assert _index_columns(conn, "billing_orders", "uk_billing_wx_order") == ["wx_order_id"]
    assert _index_columns(conn, "billing_subscription_baselines",
                          "uk_billing_baseline_ws") == ["workspace_id"]


def test_analysis_tasks_scoped_by_workspace(conn):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT IS_NULLABLE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'analysis_tasks' "
            "AND COLUMN_NAME = 'workspace_id'",
            (_DB,),
        )
        column = cur.fetchone()
    assert column and column["IS_NULLABLE"] == "YES"
    assert _index_columns(conn, "analysis_tasks", "idx_analysis_ws_time") == [
        "workspace_id", "created_at",
    ]


def test_analysis_comparisons_idempotent_key(conn):
    assert _index_columns(conn, "analysis_comparisons", "uk_compare_idem") == [
        "workspace_id", "scope_hash", "period_start", "period_end", "rule_version",
    ]
    assert _index_columns(conn, "analysis_comparisons", "idx_compare_ws_time") == [
        "workspace_id", "created_at",
    ]


def test_notify_dedupe_isolated_by_team(conn, monkeypatch):
    """同一用户同一天：两个团队各一条，同团队第二次被唯一键拦下。"""
    for name in ("WX_TMPL_DAILY_REMIND", "WX_TMPL_DUE_REMIND",
                 "WX_TMPL_MISSING_REMIND", "WX_TMPL_ANOMALY_ALERT"):
        monkeypatch.setattr(notify.config, name, "")

    def send(team_id):
        return notify.notify_user(
            conn, "it-user", notify.DAILY_REMIND, "daily:2026-11-18",
            "团队" + team_id, "今日填报提醒", "2026-11-18",
            team_id=team_id, workspace_id="W1",
        )

    first = send("T1")
    duplicate = send("T1")
    other_team = send("T2")

    assert first["status"] == "skipped"  # 模板未配置，只落库
    assert duplicate["status"] == "duplicate"
    assert other_team["status"] == "skipped"

    with conn.cursor() as cur:
        cur.execute(
            "SELECT team_id, scope_key, status FROM notification_logs "
            "WHERE user_id = %s ORDER BY team_id",
            ("it-user",),
        )
        rows = cur.fetchall()

    assert [row["team_id"] for row in rows] == ["T1", "T2"]
    assert [row["scope_key"] for row in rows] == ["T1", "T2"]
    assert {row["status"] for row in rows} == {"skipped"}


def test_notification_settings_upsert_single_row(conn):
    notify.save_setting(conn, "W1", "it-user", notify.DAILY_REMIND, True)
    notify.save_setting(conn, "W1", "it-user", notify.DAILY_REMIND, False)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT enabled FROM notification_settings "
            "WHERE workspace_id = %s AND user_id = %s AND notify_type = %s",
            ("W1", "it-user", notify.DAILY_REMIND),
        )
        rows = cur.fetchall()

    assert len(rows) == 1
    assert int(rows[0]["enabled"]) == 0
    assert notify.settings_enabled(conn, "W1", "it-user", notify.DAILY_REMIND) is False


def test_p8_backfills_existing_analysis_tasks(conn):
    """模拟 P7 结构：删列后写入存量任务，P8 应回填空间归属且可重复执行。"""
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE `analysis_tasks` DROP INDEX `idx_analysis_ws_time`")
        cur.execute("ALTER TABLE `analysis_tasks` DROP COLUMN `workspace_id`")
        cur.execute(
            "INSERT INTO `teams` (`id`, `team_id`, `workspace_id`, `name`, "
            "`owner_uid`, `created_at`) VALUES (%s, %s, %s, %s, %s, %s)",
            ("t" * 24, "T8", "W8", "P8 团队", "owner", "2026-11-18T00:00:00.000Z"),
        )
        cur.execute(
            "INSERT INTO `analysis_tasks` (`id`, `team_id`, `analysis_type`, "
            "`period_start`, `period_end`, `status`, `metric_version`, "
            "`rule_version`, `retry_count`, `created_at`) "
            "VALUES (%s, %s, 'period', %s, %s, 'success', 1, 1, 0, %s)",
            ("a" * 24, "T8", "2026-11-10", "2026-11-11",
             "2026-11-18T00:00:00.000Z"),
        )

    _run_script(conn, SQL_DIR / "migrate_p8_analysis_workspace.sql")
    _run_script(conn, SQL_DIR / "migrate_p8_analysis_workspace.sql")

    with conn.cursor() as cur:
        cur.execute(
            "SELECT workspace_id FROM `analysis_tasks` WHERE id = %s",
            ("a" * 24,),
        )
        row = cur.fetchone()

    assert row["workspace_id"] == "W8"
    assert _index_columns(conn, "analysis_tasks", "idx_analysis_ws_time") == [
        "workspace_id", "created_at",
    ]


def _vp_workspace(conn, workspace_id, plan_code):
    now = "2026-01-01T00:00:00.000Z"
    db.insert(conn, "workspaces", {
        "id": workspace_id, "workspace_code": "CODE-" + workspace_id[:4],
        "name": "虚拟支付集成空间", "owner_uid": "it-owner", "config": {},
        "created_at": now,
    })
    db.insert(conn, "plans", {
        "id": "p" + workspace_id[1:], "code": plan_code, "name": "集成套餐",
        "seat_limit": 50, "features": ["teams"], "price_month": "1.00",
        "status": "active", "sort": 999, "created_at": now, "updated_at": now,
    })


def _vp_order(conn, workspace_id, plan_code, order_id, months):
    order_no = "BOIT" + order_id[:8].upper()
    db.insert(conn, "billing_orders", {
        "id": order_id, "order_no": order_no, "workspace_id": workspace_id,
        "plan_code": plan_code, "plan_name": "集成套餐", "product_id": "it_month",
        "months": months, "unit_price_fen": 100, "total_amount_fen": 100 * months,
        "status": "pending", "attach": workspace_id + ":" + order_no, "env": 0,
        "created_by": "it-owner", "created_at": "2026-01-01T00:00:00.000Z",
        "updated_at": "2026-01-01T00:00:00.000Z",
    })
    return billing_orders.get_order(conn, order_id)


def _vp_provider(order, wx_id, paid_at, status=2):
    return {
        "openid": order["created_by"], "env": 0, "provider_status": status,
        "order_type": 0, "wx_order_id": wx_id, "product_id": order["product_id"],
        "quantity": order["months"], "unit_price_fen": order["unit_price_fen"],
        "total_amount_fen": order["total_amount_fen"], "attach": order["attach"],
        "paid_at": paid_at,
    }


def test_virtual_payment_replay_refund_and_partial_refund(conn):
    workspace_id = "v" * 24
    _vp_workspace(conn, workspace_id, "itpro")
    db.insert(conn, "workspace_subscriptions", {
        "id": "s" * 24, "workspace_id": workspace_id, "plan_code": "itpro",
        "status": "active", "seat_limit": 20, "started_at": "2025-12-01T00:00:00.000Z",
        "expires_at": "2026-01-31T00:00:00.000Z", "trial_ends_at": None,
        "source": "manual", "note": "原订阅", "created_by": "it-owner",
        "created_at": "2025-12-01T00:00:00.000Z", "updated_at": "2025-12-01T00:00:00.000Z",
    })
    order_a = _vp_order(conn, workspace_id, "itpro", "a" * 24, 1)
    order_b = _vp_order(conn, workspace_id, "itpro", "b" * 24, 3)
    order_c = _vp_order(conn, workspace_id, "itpro", "c" * 24, 1)
    conn.autocommit(False)
    try:
        first = billing_orders.deliver_order(conn, order_a["order_no"], _vp_provider(
            order_a, "WX-A", "2026-01-10T00:00:00.000Z"))
        delivered_at = first["delivered_at"]
        duplicate = billing_orders.deliver_order(conn, order_a["order_no"], _vp_provider(
            order_a, "WX-A", "2026-01-10T00:00:00.000Z"))
        assert duplicate["delivered_at"] == delivered_at
        billing_orders.deliver_order(conn, order_b["order_no"], _vp_provider(
            order_b, "WX-B", "2026-02-01T00:00:00.000Z"))
        billing_orders.deliver_order(conn, order_c["order_no"], _vp_provider(
            order_c, "WX-C", "2026-02-15T00:00:00.000Z"))
        sub = db.get_doc_by_field(conn, "workspace_subscriptions", "workspace_id", workspace_id)
        assert sub["expires_at"] == "2026-06-28T00:00:00.000Z"

        refund_b = _vp_provider(order_b, "WX-B", "2026-03-01T00:00:00.000Z", status=8)
        refund_b["refund_fee"] = order_b["total_amount_fen"]
        billing_orders.refund_order(conn, order_b["order_no"], refund_b, completed=True)
        sub = db.get_doc_by_field(conn, "workspace_subscriptions", "workspace_id", workspace_id)
        assert sub["expires_at"] == "2026-03-28T00:00:00.000Z"
        assert sub["seat_limit"] == 20

        for order, wx_id, day in ((order_a, "WX-A", "2026-03-02"),
                                  (order_c, "WX-C", "2026-03-03")):
            refund = _vp_provider(order, wx_id, day + "T00:00:00.000Z", status=8)
            refund["refund_fee"] = order["total_amount_fen"]
            billing_orders.refund_order(conn, order["order_no"], refund, completed=True)
        restored = db.get_doc_by_field(conn, "workspace_subscriptions", "workspace_id", workspace_id)
        assert restored["expires_at"] == "2026-01-31T00:00:00.000Z"
        assert restored["source"] == "manual" and restored["seat_limit"] == 20

        order_d = _vp_order(conn, workspace_id, "itpro", "e" * 24, 1)
        billing_orders.deliver_order(conn, order_d["order_no"], _vp_provider(
            order_d, "WX-D", "2026-04-01T00:00:00.000Z"))
        before_partial = db.get_doc_by_field(
            conn, "workspace_subscriptions", "workspace_id", workspace_id)["expires_at"]
        partial = _vp_provider(order_d, "WX-D", "2026-04-02T00:00:00.000Z", status=8)
        partial["refund_fee"] = 50
        refunded = billing_orders.refund_order(conn, order_d["order_no"], partial, completed=True)
        assert refunded["status"] == "delivered" and refunded["refund_exception"]
        after_partial = db.get_doc_by_field(
            conn, "workspace_subscriptions", "workspace_id", workspace_id)["expires_at"]
        assert after_partial == before_partial
        conn.commit()
    finally:
        conn.rollback()
        conn.autocommit(True)


def test_virtual_payment_concurrent_delivery_single_baseline(conn):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    workspace_id = "w" * 24
    _vp_workspace(conn, workspace_id, "itconcurrent")
    order_0 = _vp_order(conn, workspace_id, "itconcurrent", "0" * 24, 1)
    order_1 = _vp_order(conn, workspace_id, "itconcurrent", "1" * 24, 1)
    barrier = Barrier(2)
    cfg = _parse_url(TEST_URL)

    def deliver(order, wx_id, paid_at):
        connection = pymysql.connect(
            host=cfg["host"], port=cfg["port"], user=cfg["user"],
            password=cfg["password"], database=cfg["database"], charset="utf8mb4",
            autocommit=False, cursorclass=pymysql.cursors.DictCursor,
        )
        try:
            barrier.wait(timeout=10)
            result = billing_orders.deliver_order(
                connection, order["order_no"], _vp_provider(order, wx_id, paid_at))
            connection.commit()
            return result["status"]
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(deliver, order_0, "WX-C0", "2026-06-01T00:00:00.000Z"),
            pool.submit(deliver, order_1, "WX-C1", "2026-06-02T00:00:00.000Z"),
        ]
        assert [future.result(timeout=20) for future in futures] == ["delivered", "delivered"]

    sub = db.get_doc_by_field(conn, "workspace_subscriptions", "workspace_id", workspace_id)
    assert sub["expires_at"] == "2026-08-01T00:00:00.000Z"
    baselines = db.query(conn, "SELECT * FROM `billing_subscription_baselines` "
                         "WHERE `workspace_id` = %s", (workspace_id,))
    assert len(baselines) == 1 and baselines[0]["snapshot"] is None
