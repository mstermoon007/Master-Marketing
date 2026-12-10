"""调度时区统一注册与启动自检（P6/P13/P10）。"""
import contextlib
from datetime import datetime, timezone

import pytest

from app import config, scheduler_worker
from app.services import scheduler as sched


class _FakeScheduler:
    def __init__(self):
        self.calls = []

    def add_job(self, func, trigger=None, **kwargs):
        self.calls.append((func, trigger, kwargs))


class _FakeCronTrigger:
    def __init__(self, hour=None, minute=None, timezone=None):
        self.hour = hour
        self.minute = minute
        self.timezone = timezone

    @classmethod
    def from_crontab(cls, expr, timezone=None):
        return cls(timezone=timezone)


class _FakeJob:
    def __init__(self, job_id, trigger, next_run_time=None):
        self.id = job_id
        self.trigger = trigger
        self.next_run_time = next_run_time


def test_build_scheduler_cron_jobs_use_configured_timezone(monkeypatch):
    monkeypatch.setattr(config, "SCHEDULER_CRON_TZ_MODE", "fixed")
    scheduler = scheduler_worker._build_scheduler()
    jobs = {job.id: job for job in scheduler.get_jobs()}

    for job_id in (
        "p6_daily_remind",
        "p6_missing_remind",
        "p13_subscription_remind",
        "p10_retention",
    ):
        assert str(jobs[job_id].trigger.timezone) == config.SCHEDULER_TZ


def test_register_cron_job_uses_heartbeat_key(monkeypatch):
    fake = _FakeScheduler()
    monkeypatch.setattr(config, "SCHEDULER_CRON_TZ_MODE", "fixed")
    monkeypatch.setattr(sched, "with_conn",
                        lambda func, job_id=None, **kwargs: ("wrapped", job_id))

    sched.register_cron_job(fake, sched.CronJobSpec(
        job_id="p6_daily_remind",
        name="每日填报提醒",
        cron="0 9 * * *",
        func=lambda: None,
        heartbeat_key="p6_daily_remind",
    ))

    func, trigger, kwargs = fake.calls[0]
    assert func == ("wrapped", "p6_daily_remind")
    assert kwargs["id"] == "p6_daily_remind"
    assert str(trigger.timezone) == config.SCHEDULER_TZ


def test_legacy_mode_restores_old_cron_construction(monkeypatch):
    fake = _FakeScheduler()
    monkeypatch.setattr(sched, "CronTrigger", _FakeCronTrigger)
    monkeypatch.setattr(sched, "with_conn", lambda func, job_id=None, **kwargs: func)
    monkeypatch.setattr(config, "SCHEDULER_CRON_TZ_MODE", "legacy")

    sched.register_cron_job(fake, sched.CronJobSpec(
        job_id="p6_daily_remind",
        name="每日填报提醒",
        cron="0 9 * * *",
        func=lambda: None,
        heartbeat_key="p6_daily_remind",
    ))
    sched.register_cron_job(fake, sched.CronJobSpec(
        job_id="p10_retention",
        name="日志归档清理",
        cron="30 3 * * *",
        func=lambda: None,
        heartbeat_key="p10_retention",
        legacy_keep_scheduler_tz=True,
    ))

    p6_trigger = fake.calls[0][1]
    assert isinstance(p6_trigger, _FakeCronTrigger)
    assert p6_trigger.timezone is None
    assert (p6_trigger.hour, p6_trigger.minute) == (9, 0)

    assert fake.calls[1][1] == "cron"
    assert (fake.calls[1][2]["hour"], fake.calls[1][2]["minute"]) == (3, 30)


def test_validate_job_timezones_reports_mismatch(monkeypatch):
    trigger = _FakeCronTrigger(timezone="UTC")
    fake = _FakeScheduler()
    fake.get_jobs = lambda: [_FakeJob("p6_daily_remind", trigger)]
    recorded = []
    monkeypatch.setattr(sched, "CronTrigger", _FakeCronTrigger)
    monkeypatch.setattr(sched, "_record_failure",
                        lambda job_id, message, job_name=None:
                        recorded.append((job_id, message, job_name)))

    mismatches = sched.validate_job_timezones(fake, fail_fast=False)

    assert mismatches
    assert "p6_daily_remind" in mismatches[0]
    assert recorded[0][0] == sched.TZ_CHECK_JOB_ID
    assert recorded[0][2] == sched.TZ_CHECK_JOB_NAME


def test_validate_job_timezones_uses_next_run_time(monkeypatch):
    """next_run_time 存在时优先校验它，而不是只看 trigger。"""
    expected = _FakeCronTrigger(timezone=config.SCHEDULER_TZ)
    fake = _FakeScheduler()
    fake.get_jobs = lambda: [
        _FakeJob(
            "p6_daily_remind",
            trigger=expected,
            next_run_time=datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc),
        ),
    ]
    monkeypatch.setattr(sched, "CronTrigger", _FakeCronTrigger)
    monkeypatch.setattr(sched, "_record_failure", lambda *args, **kwargs: None)

    mismatches = sched.validate_job_timezones(fake, fail_fast=False)

    assert mismatches
    assert "UTC" in mismatches[0]


def test_validate_job_timezones_skips_in_legacy_mode(monkeypatch):
    """legacy 是应急回滚模式，不应被时区强校验再次拦住。"""
    fake = _FakeScheduler()
    fake.get_jobs = lambda: [
        _FakeJob("p6_daily_remind", _FakeCronTrigger(timezone="UTC")),
    ]
    monkeypatch.setattr(sched, "CronTrigger", _FakeCronTrigger)
    monkeypatch.setattr(config, "SCHEDULER_CRON_TZ_MODE", "legacy")

    assert sched.validate_job_timezones(fake, fail_fast=True) == []


def test_validate_job_timezones_fail_fast(monkeypatch):
    fake = _FakeScheduler()
    fake.get_jobs = lambda: [
        _FakeJob("p6_daily_remind", _FakeCronTrigger(timezone="UTC")),
    ]
    monkeypatch.setattr(sched, "CronTrigger", _FakeCronTrigger)
    monkeypatch.setattr(sched, "_record_failure", lambda *args, **kwargs: None)

    with pytest.raises(RuntimeError, match="调度时区自检失败"):
        sched.validate_job_timezones(fake, fail_fast=True)


def test_validate_job_timezones_accepts_configured_timezone(monkeypatch):
    fake = _FakeScheduler()
    fake.get_jobs = lambda: [
        _FakeJob("p6_daily_remind", _FakeCronTrigger(timezone=config.SCHEDULER_TZ)),
    ]
    recorded = []

    @contextlib.contextmanager
    def fake_connection():
        yield object()

    monkeypatch.setattr(sched, "CronTrigger", _FakeCronTrigger)
    monkeypatch.setattr(sched.db, "connection", fake_connection)
    monkeypatch.setattr(sched, "record_run",
                        lambda conn, job_id, status, error=None, job_name=None:
                        recorded.append((job_id, status, job_name)))

    assert sched.validate_job_timezones(fake, fail_fast=False) == []
    assert recorded == [(sched.TZ_CHECK_JOB_ID, "ok", sched.TZ_CHECK_JOB_NAME)]
