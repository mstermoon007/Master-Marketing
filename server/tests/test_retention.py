"""日志保留策略：过期归档、按批删除与幂等重跑。"""
from app.services import retention


class _Conn:
    """最小连接桩：只记录 commit 次数。"""

    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1


def _patch(monkeypatch, batches, audit_days=180, notify_days=0,
           batch_size=1000):
    """按顺序返回每批 id；记录 SQL 与参数。"""
    monkeypatch.setattr(retention.config, "AUDIT_LOG_RETENTION_DAYS", audit_days)
    monkeypatch.setattr(retention.config, "NOTIFICATION_LOG_RETENTION_DAYS", notify_days)
    monkeypatch.setattr(retention.config, "RETENTION_BATCH_SIZE", batch_size)
    monkeypatch.setattr(retention.db, "now_iso", lambda: "2026-12-06T00:00:00.000Z")
    monkeypatch.setattr(retention, "_cutoff_iso", lambda days: f"cutoff-{days}")

    queue = list(batches)
    queries, executes = [], []

    def fake_query(conn, sql, args=None):
        queries.append((sql, args))
        return queue.pop(0) if queue else []

    def fake_execute(conn, sql, args=None):
        executes.append((sql, args))
        return 1

    monkeypatch.setattr(retention.db, "query", fake_query)
    monkeypatch.setattr(retention.db, "execute", fake_execute)
    return queries, executes


def test_not_expired_rows_are_untouched(monkeypatch):
    """没有超过保留期的行时不写归档、不删除。"""
    _patch(monkeypatch, [[]])

    assert retention.run_retention(_Conn()) == {"audit": 0, "notification": 0}


def test_expired_rows_are_archived_then_deleted(monkeypatch):
    """先 INSERT IGNORE 到归档表，再按 id 删除源表。"""
    conn = _Conn()
    queries, executes = _patch(monkeypatch, [[{"id": "a1"}, {"id": "a2"}]])

    stats = retention.run_retention(conn)

    assert stats == {"audit": 2, "notification": 0}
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

    assert retention.run_retention(_Conn()) == {"audit": 0, "notification": 0}
    assert queries == [] and executes == []


def test_large_table_is_processed_in_batches(monkeypatch):
    """超过批量大小则循环取下一批，直到无数据。"""
    conn = _Conn()
    _patch(monkeypatch, [[{"id": "a1"}, {"id": "a2"}], [{"id": "a3"}]],
           batch_size=2)

    stats = retention.run_retention(conn)

    assert stats == {"audit": 3, "notification": 0}
    assert conn.commits == 2


def test_rerun_after_deletion_is_idempotent(monkeypatch):
    """源表已清空后重跑不产生新的归档/删除。"""
    conn = _Conn()
    _patch(monkeypatch, [[{"id": "a1"}], []])

    assert retention.run_retention(conn) == {"audit": 1, "notification": 0}

    queries, executes = _patch(monkeypatch, [[]])
    assert retention.run_retention(conn) == {"audit": 0, "notification": 0}
    assert queries[0][1] == ("cutoff-180", 1000)
    assert executes == []


def test_notification_logs_use_their_own_archive(monkeypatch):
    """通知日志独立保留天数与归档表，不受审计配置影响。"""
    _patch(monkeypatch, [[{"id": "n1"}]], audit_days=0, notify_days=30)

    stats = retention.run_retention(_Conn())

    assert stats == {"audit": 0, "notification": 1}
