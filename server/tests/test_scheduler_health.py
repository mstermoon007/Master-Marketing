"""调度健康快照、告警规则与内部只读接口。"""
import contextlib

from fastapi.testclient import TestClient

from app import config, main
from app.services import scheduler as sched


def _row(**overrides):
    row = {
        "job_id": "p6_daily_remind",
        "job_name": "每日填报提醒",
        "next_run_at": "2026-12-11T09:00:00+08:00",
        "last_run_at": "2026-12-10T09:00:05+08:00",
        "expected_run_at": "2026-12-10T09:00:00+08:00",
        "tz": config.SCHEDULER_TZ,
        "last_status": "ok",
        "consecutive_failures": 0,
        "archived_count": None,
        "source_deleted_count": None,
        "zero_archive_days": 0,
        "duration_ms": 12,
    }
    row.update(overrides)
    return row


def _types(alerts):
    return {item["type"] for item in alerts}


def test_alert_heartbeat_failure_needs_two_consecutive_failures():
    rows = [_row(last_status="failed", consecutive_failures=1)]
    assert "heartbeat_failure" not in _types(
        sched.evaluate_scheduler_alerts(rows))

    rows = [_row(last_status="failed", consecutive_failures=2)]
    assert "heartbeat_failure" in _types(
        sched.evaluate_scheduler_alerts(rows))


def test_alert_timezone_drift():
    rows = [_row(tz="UTC")]
    assert "timezone_drift" in _types(sched.evaluate_scheduler_alerts(rows))


def test_alert_execution_deviation_over_ten_minutes():
    rows = [_row(expected_run_at="2026-12-10T09:00:00+08:00",
                 last_run_at="2026-12-10T09:11:00+08:00")]
    assert "execution_deviation" in _types(
        sched.evaluate_scheduler_alerts(rows))


def test_alert_p10_archive_mismatch_and_batch_limit(monkeypatch):
    monkeypatch.setattr(config, "RETENTION_BATCH_SIZE", 100)
    mismatch = [_row(job_id="p10_retention", archived_count=5,
                     source_deleted_count=4)]
    assert "archive_mismatch" in _types(
        sched.evaluate_scheduler_alerts(mismatch))

    limit = [_row(job_id="p10_retention", archived_count=100,
                  source_deleted_count=100)]
    assert "archive_batch_limit" in _types(
        sched.evaluate_scheduler_alerts(limit))


def test_alert_archive_mismatch_suppresses_idempotent_recovery(monkeypatch):
    """幂等恢复：上轮已归档、本轮才删除（archived < deleted）不应触发 mismatch。"""
    monkeypatch.setattr(config, "RETENTION_BATCH_SIZE", 100)
    recovery = [_row(job_id="p10_retention", archived_count=0,
                     source_deleted_count=5)]
    assert "archive_mismatch" not in _types(
        sched.evaluate_scheduler_alerts(recovery))


def test_alert_zero_archive_needs_backlog(monkeypatch):
    monkeypatch.setattr(config, "SCHEDULER_ZERO_ARCHIVE_DAYS", 3)
    row = _row(job_id="p10_retention", archived_count=0,
               source_deleted_count=0, zero_archive_days=3)

    assert "archive_zero_days" not in _types(
        sched.evaluate_scheduler_alerts([row], expired_counts={"audit": 0}))
    assert "archive_zero_days" in _types(
        sched.evaluate_scheduler_alerts([row], expired_counts={"audit": 2}))


def test_health_snapshot_filters_check_row_and_sorts():
    rows = [
        _row(job_id="p6_daily_remind"),
        _row(job_id=sched.TZ_CHECK_JOB_ID, last_status="ok"),
    ]
    snapshot = sched.health_snapshot(rows)

    assert [job["id"] for job in snapshot["jobs"]] == ["p6_daily_remind"]
    assert snapshot["scheduler_tz"] == config.SCHEDULER_TZ
    assert snapshot["alerts"] == []


def test_internal_health_requires_token(monkeypatch):
    monkeypatch.setattr(main.config, "INTERNAL_HEALTH_TOKEN", "secret")
    client = TestClient(main.app)

    assert client.get("/internal/scheduler/health").status_code == 403
    assert client.get(
        "/internal/scheduler/health",
        headers={"X-Internal-Token": "wrong"},
    ).status_code == 403


def test_internal_health_returns_snapshot(monkeypatch):
    monkeypatch.setattr(main.config, "INTERNAL_HEALTH_TOKEN", "secret")

    @contextlib.contextmanager
    def fake_connection():
        yield object()

    monkeypatch.setattr(main.db, "connection", fake_connection)
    monkeypatch.setattr(main.db, "query", lambda conn, sql: [_row()])
    monkeypatch.setattr(main.retention, "count_expired",
                        lambda conn: {"audit": 0, "notification": 0})

    response = TestClient(main.app).get(
        "/internal/scheduler/health",
        headers={"X-Internal-Token": "secret"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["jobs"][0]["id"] == "p6_daily_remind"
    assert data["scheduler_tz"] == config.SCHEDULER_TZ
    assert data["alerts"] == []


def test_internal_health_unconfigured_token_returns_503(monkeypatch):
    monkeypatch.setattr(main.config, "INTERNAL_HEALTH_TOKEN", "")
    response = TestClient(main.app).get("/internal/scheduler/health")
    assert response.status_code == 503
