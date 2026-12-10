"""日志保留策略：过期归档、按批删除与幂等重跑。"""
import importlib

import pytest

from app import config
from app.services import retention


class _Conn:
    """最小连接桩：只记录 commit 次数。"""

    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1


def _patch(monkeypatch, batches, audit_days=180, notify_days=0,
           batch_size=1000):
    """按顺序返回每批 id；记录 SQL 与参数。默认完整性校验全部通过。"""
    monkeypatch.setattr(retention.config, "AUDIT_LOG_RETENTION_DAYS", audit_days)
    monkeypatch.setattr(retention.config, "NOTIFICATION_LOG_RETENTION_DAYS", notify_days)
    monkeypatch.setattr(retention.config, "RETENTION_BATCH_SIZE", batch_size)
    monkeypatch.setattr(retention.config, "RETENTION_DRY_RUN", False)
    monkeypatch.setattr(retention.db, "now_iso", lambda: "2026-12-06T00:00:00.000Z")
    monkeypatch.setattr(retention, "_cutoff_iso", lambda days: f"cutoff-{days}")

    queue = list(batches)
    queries, executes = [], []

    def fake_query(conn, sql, args=None):
        queries.append((sql, args))
        return queue.pop(0) if queue else []

    def fake_execute(conn, sql, args=None):
        executes.append((sql, args))
        if sql.lstrip().startswith("INSERT IGNORE"):
            return len(args or ()) - 1
        if sql.lstrip().startswith("DELETE"):
            return len(args or ())
        return 1

    def fake_one(conn, sql, args=None):
        # 归档完整性校验：默认返回选中 id 全部已存在
        return {"n": len(args or ())}

    monkeypatch.setattr(retention.db, "query", fake_query)
    monkeypatch.setattr(retention.db, "execute", fake_execute)
    monkeypatch.setattr(retention.db, "one", fake_one)
    return queries, executes


def test_not_expired_rows_are_untouched(monkeypatch):
    """没有超过保留期的行时不写归档、不删除。"""
    _patch(monkeypatch, [[]])

    assert retention.run_retention(_Conn()) == {
        "audit": 0, "notification": 0,
        "archived_count": 0, "source_deleted_count": 0,
    }


def test_expired_rows_are_archived_then_deleted(monkeypatch):
    """先 INSERT IGNORE 到归档表，再按 id 删除源表。"""
    conn = _Conn()
    queries, executes = _patch(monkeypatch, [[{"id": "a1"}, {"id": "a2"}]])

    stats = retention.run_retention(conn)

    assert stats == {
        "audit": 2, "notification": 0,
        "archived_count": 2, "source_deleted_count": 2,
    }
    assert "cutoff-180" in queries[0][1]
    assert "audit_logs" in queries[0][0]
    insert_sql, insert_args = executes[0]
    assert "INSERT IGNORE INTO `audit_logs_archive`" in insert_sql
    assert "archived_at" in insert_sql
    assert insert_args == ("2026-12-06T00:00:00.000Z", "a1", "a2")
    delete_sql, delete_args = executes[1]
    assert "DELETE FROM `audit_logs`" in delete_sql
    assert delete_args == ("a1", "a2")
    assert conn.commits == 1


def test_zero_days_disables_cleanup(monkeypatch):
    """保留天数为 0 时该表完全跳过。"""
    queries, executes = _patch(monkeypatch, [], audit_days=0, notify_days=0)

    assert retention.run_retention(_Conn()) == {
        "audit": 0, "notification": 0,
        "archived_count": 0, "source_deleted_count": 0,
    }
    assert queries == [] and executes == []


def test_large_table_is_processed_in_batches(monkeypatch):
    """超过批量大小则循环取下一批，直到无数据。"""
    conn = _Conn()
    _patch(monkeypatch, [[{"id": "a1"}, {"id": "a2"}], [{"id": "a3"}]],
           batch_size=2)

    stats = retention.run_retention(conn)

    assert stats == {
        "audit": 3, "notification": 0,
        "archived_count": 3, "source_deleted_count": 3,
    }
    assert conn.commits == 2


def test_rerun_after_deletion_is_idempotent(monkeypatch):
    """源表已清空后重跑不产生新的归档/删除。"""
    conn = _Conn()
    _patch(monkeypatch, [[{"id": "a1"}], []])

    assert retention.run_retention(conn) == {
        "audit": 1, "notification": 0,
        "archived_count": 1, "source_deleted_count": 1,
    }

    queries, executes = _patch(monkeypatch, [[]])
    assert retention.run_retention(conn) == {
        "audit": 0, "notification": 0,
        "archived_count": 0, "source_deleted_count": 0,
    }
    assert queries[0][1] == ("cutoff-180", 1000)
    assert executes == []


def test_notification_logs_use_their_own_archive(monkeypatch):
    """通知日志独立保留天数与归档表，不受审计配置影响。"""
    _patch(monkeypatch, [[{"id": "n1"}]], audit_days=0, notify_days=30)

    stats = retention.run_retention(_Conn())

    assert stats == {
        "audit": 0, "notification": 1,
        "archived_count": 1, "source_deleted_count": 1,
    }


def test_aborts_delete_when_archive_not_fully_written(monkeypatch):
    """失败反例：结构漂移导致 INSERT IGNORE 未全部写入时，必须中止且不删源表。"""
    conn = _Conn()
    queries, executes = _patch(monkeypatch, [[{"id": "a1"}, {"id": "a2"}]])

    def fake_one_missing(conn, sql, args=None):
        return {"n": len(args or ()) - 1}  # 少一行，模拟被吞掉的写入
    monkeypatch.setattr(retention.db, "one", fake_one_missing)

    with pytest.raises(RuntimeError, match="归档完整性校验失败"):
        retention.run_retention(conn)

    # 未执行 DELETE、未提交：源表数据未动
    assert all("DELETE" not in sql for sql, _ in executes)
    assert conn.commits == 0


def test_archived_count_uses_affected_rows_not_selected_count(monkeypatch):
    """统计值用实际归档数：幂等恢复时 INSERT IGNORE 受影响 0，仍应删除源表残留。"""
    conn = _Conn()
    _patch(monkeypatch, [[{"id": "a1"}, {"id": "a2"}]])

    def fake_execute(conn, sql, args=None):
        if sql.lstrip().startswith("INSERT IGNORE"):
            return 0  # 全部已归档，本轮无新增
        if sql.lstrip().startswith("DELETE"):
            return len(args or ())
        return 1
    monkeypatch.setattr(retention.db, "execute", fake_execute)
    # 校验仍返回全部存在（行确实在归档表，只是本轮无新增）
    monkeypatch.setattr(retention.db, "one",
                        lambda conn, sql, args=None: {"n": len(args or ())})

    stats = retention.run_retention(conn)

    assert stats["archived_count"] == 0       # 实际新增归档数，非 len(ids)=2
    assert stats["source_deleted_count"] == 2


def test_dry_run_only_counts_without_writing(monkeypatch):
    """RETENTION_DRY_RUN=1：只统计过期行数，不查不写不删。"""
    queries, executes = _patch(monkeypatch, [], audit_days=180, notify_days=30)
    monkeypatch.setattr(retention.config, "RETENTION_DRY_RUN", True)

    def fake_count(conn, source, cutoff):
        return 7 if source == "audit_logs" else 3
    monkeypatch.setattr(retention, "_count_expired", fake_count)

    stats = retention.run_retention(_Conn())

    assert stats == {
        "audit": 7, "notification": 3,
        "archived_count": 10, "source_deleted_count": 10,
        "dry_run": True,
    }
    assert queries == [] and executes == []  # 不查源表、不写归档、不删源表


def test_retention_batch_size_is_clamped_between_1_and_500(monkeypatch):
    """RETENTION_BATCH_SIZE 有效值被夹到 1～500，与 PAY_QUERY_BATCH_SIZE 对齐。"""
    saved = config.RETENTION_BATCH_SIZE
    try:
        monkeypatch.setenv("RETENTION_BATCH_SIZE", "9999")
        importlib.reload(config)
        assert config.RETENTION_BATCH_SIZE == 500

        monkeypatch.setenv("RETENTION_BATCH_SIZE", "0")
        importlib.reload(config)
        assert config.RETENTION_BATCH_SIZE == 1

        monkeypatch.setenv("RETENTION_BATCH_SIZE", "250")
        importlib.reload(config)
        assert config.RETENTION_BATCH_SIZE == 250
    finally:
        monkeypatch.delenv("RETENTION_BATCH_SIZE", raising=False)
        importlib.reload(config)
        config.RETENTION_BATCH_SIZE = saved
