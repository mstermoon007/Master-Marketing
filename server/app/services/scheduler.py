"""应用内定时调度（P6）：填报提醒 / 截止提醒 / 未提交提醒 / 日志归档清理。

设计（UPGRADE_PLAN §3.4）：
- 生产由独立 `scheduler` 容器运行 `app/scheduler_worker.py`，Web 进程
  `SCHEDULER_ENABLED=0` 不启动调度，避免 gunicorn 多 worker 重复触发；
- 本地开发/单进程部署可由 `start()` 在当前进程内启动；
- 两种跑法共用本模块的作业定义、`with_conn` 与心跳写入，口径不会分叉；
- 重复触发由 `notification_logs.uk_notify_dedupe` 唯一键收敛；
- 调度器异常只记录日志，绝不影响 Web / 小程序主流程。

心跳：每个作业在 `scheduler_heartbeats` 有一行，调度进程每 60s 刷新
`updated_at` / `next_run_at`；Web 端 `status(conn)` 读该表判断调度是否存活，
超过 `HEARTBEAT_STALE_SECONDS` 未刷新即视为未运行。

异常预警不走定时器：由 handlers.analysis.run_analysis 在分析成功后按发现触发。
"""
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from .. import config, db
from . import billing, billing_orders, notify, retention

logger = logging.getLogger("jinribao.scheduler")

__all__ = ["CronJobSpec", "register_cron_job", "hm_to_cron",
           "validate_job_timezones", "evaluate_scheduler_alerts",
           "health_snapshot", "parse_hm", "wait_for_db", "with_conn",
           "add_heartbeat_job", "add_retention_job", "start", "shutdown", "status"]

HEARTBEAT_JOB_ID = "p6_heartbeat"
HEARTBEAT_JOB_NAME = "调度心跳"
HEARTBEAT_INTERVAL_SECONDS = 60
HEARTBEAT_STALE_SECONDS = 180
DB_WAIT_TIMEOUT_SECONDS = 30
DB_WAIT_INTERVAL_SECONDS = 2
TZ_CHECK_JOB_ID = "scheduler_tz_check"
TZ_CHECK_JOB_NAME = "调度时区自检"
ALERT_DEVIATION_SECONDS = 600

try:  # 依赖未安装时降级为「仅不启动调度」，主流程保持可用
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
except ModuleNotFoundError:  # pragma: no cover - 部署环境会安装 requirements
    BackgroundScheduler = None  # type: ignore
    CronTrigger = None  # type: ignore

_scheduler: Optional["BackgroundScheduler"] = None


@dataclass(frozen=True)
class CronJobSpec:
    """统一 cron 作业描述：固定 job_id、心跳键与 cron 表达式。"""
    job_id: str
    name: str
    cron: str
    func: Callable
    heartbeat_key: str
    misfire_grace_time: int = 1800
    # legacy 回滚模式下，保留"字符串 cron 继承 scheduler 时区"的旧行为；
    # P10 归档清理使用该值，避免回滚时把 03:30 +08 变成 UTC。
    legacy_keep_scheduler_tz: bool = False



def parse_hm(value: str, default: str):
    """解析 "HH:MM"；非法值回退默认值。供应用内调度与独立调度进程共用。"""
    try:
        hour_text, minute_text = str(value or "").split(":")
        hour, minute = int(hour_text), int(minute_text)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    except (TypeError, ValueError):
        pass
    hour_text, minute_text = default.split(":")
    return int(hour_text), int(minute_text)


def hm_to_cron(value: str, default: str) -> str:
    """把 "HH:MM" 转成 5 段 cron（分 时 * * *）。"""
    hour, minute = parse_hm(value, default)
    return f"{minute} {hour} * * *"


def _cron_hm(expr: str):
    """从 5 段 cron 中取出 hour/minute，供 legacy 回滚模式使用。"""
    parts = str(expr or "").split()
    if len(parts) != 5:
        raise ValueError(f"cron 表达式必须为 5 段：{expr!r}")
    return int(parts[1]), int(parts[0])


def _cron_tz_mode() -> str:
    """fixed=显式 SCHEDULER_TZ；legacy=仅回滚用，恢复旧构造方式。"""
    mode = str(config.SCHEDULER_CRON_TZ_MODE or "fixed").strip().lower()
    return "legacy" if mode == "legacy" else "fixed"


def register_cron_job(scheduler, spec: CronJobSpec) -> None:
    """统一注册 cron 作业，fixed 模式强制使用 `SCHEDULER_TZ`。

    APScheduler 锁定 3.x（pytz），`from_crontab(expr, timezone=...)` 可用；
    4.x 的 zoneinfo 口径不在当前依赖范围内。
    """
    if CronTrigger is None:
        raise RuntimeError("APScheduler 未安装，无法注册 cron 作业")

    func = with_conn(spec.func, job_id=spec.heartbeat_key,
                     expected_cron=spec.cron)
    common = dict(
        id=spec.job_id,
        name=spec.name,
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=spec.misfire_grace_time,
    )

    if _cron_tz_mode() == "legacy":
        hour, minute = _cron_hm(spec.cron)
        if spec.legacy_keep_scheduler_tz:
            # 旧 add_retention_job 的字符串 trigger：继承 scheduler 时区。
            scheduler.add_job(func, "cron", hour=hour, minute=minute, **common)
        else:
            # 旧 P6/P13 行为：CronTrigger 不传 timezone，依赖容器本地时区。
            scheduler.add_job(func, CronTrigger(hour=hour, minute=minute), **common)
        return

    scheduler.add_job(
        func,
        CronTrigger.from_crontab(spec.cron, timezone=config.SCHEDULER_TZ),
        **common,
    )


def wait_for_db(timeout: float = DB_WAIT_TIMEOUT_SECONDS,
                interval: float = DB_WAIT_INTERVAL_SECONDS) -> bool:
    """启动前等待 MySQL 真正可查询。

    compose 的 `mysqladmin ping` 在初始化阶段的临时实例上也能通过，但该实例
    不监听 TCP，依赖它的进程会撞上 `Connection refused`。调度进程先做一次
    真实查询，避免首个心跳失败并打出整段 traceback。
    """
    deadline = time.monotonic() + timeout
    attempt = 0
    while True:
        attempt += 1
        try:
            with db.connection() as conn:
                db.one(conn, "SELECT 1")
            if attempt > 1:
                logger.info("数据库已就绪（第 %s 次尝试）", attempt)
            return True
        except Exception as exc:
            logger.warning("数据库暂不可用（第 %s 次尝试）：%s", attempt, exc)
            if time.monotonic() >= deadline:
                return False
            time.sleep(interval)


# ---------------------------------------------------------------------------
# 心跳
# ---------------------------------------------------------------------------
def _iso_seconds_ago(value):
    """心跳时间距今秒数；解析失败返回 None（当作异常数据忽略）。"""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - moment).total_seconds()


def write_heartbeat(conn, statuses) -> None:
    """刷新各作业下次执行时间与当前时区；`statuses` 为 [(job_id, job_name, next_run_iso)]。"""
    now = db.now_iso()
    for job_id, job_name, next_run in statuses:
        db.execute(
            conn,
            "INSERT INTO `scheduler_heartbeats` "
            "(`id`, `job_id`, `job_name`, `next_run_at`, `last_run_at`, "
            "`last_status`, `last_error`, `tz`, `updated_at`) "
            "VALUES (%s, %s, %s, %s, NULL, 'ok', NULL, %s, %s) "
            "ON DUPLICATE KEY UPDATE `job_name` = VALUES(`job_name`), "
            "`next_run_at` = VALUES(`next_run_at`), `tz` = VALUES(`tz`), "
            "`updated_at` = VALUES(`updated_at`)",
            (db.gen_id(), job_id, job_name, next_run,
             str(config.SCHEDULER_TZ), now),
        )


def _duration_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


def record_run(conn, job_id: str, status: str, error=None, job_name=None,
               expected_run_at=None, duration_ms=None,
               archived_count=None, source_deleted_count=None) -> None:
    """记录作业执行结果与指标；不覆盖 next_run_at，避免影响心跳刷新。"""
    now = db.now_iso()
    is_ok = status == "ok"
    consecutive = 0 if is_ok else 1
    zero_days = 1 if (
        is_ok and job_id == "p10_retention"
        and int(archived_count or 0) == 0
    ) else 0
    db.execute(
        conn,
        "INSERT INTO `scheduler_heartbeats` "
        "(`id`, `job_id`, `job_name`, `next_run_at`, `last_run_at`, "
        "`last_status`, `last_error`, `tz`, `expected_run_at`, `duration_ms`, "
        "`archived_count`, `source_deleted_count`, `consecutive_failures`, "
        "`zero_archive_days`, `updated_at`) "
        "VALUES (%s, %s, %s, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON DUPLICATE KEY UPDATE `last_run_at` = VALUES(`last_run_at`), "
        "`last_status` = VALUES(`last_status`), `last_error` = VALUES(`last_error`), "
        "`tz` = VALUES(`tz`), `expected_run_at` = VALUES(`expected_run_at`), "
        "`duration_ms` = VALUES(`duration_ms`), "
        "`archived_count` = VALUES(`archived_count`), "
        "`source_deleted_count` = VALUES(`source_deleted_count`), "
        "`consecutive_failures` = IF(VALUES(`last_status`) = 'ok', 0, "
        "`consecutive_failures` + 1), "
        "`zero_archive_days` = IF(VALUES(`last_status`) <> 'ok', "
        "`zero_archive_days`, IF(VALUES(`job_id`) = 'p10_retention' "
        "AND COALESCE(VALUES(`archived_count`), 0) = 0, "
        "`zero_archive_days` + 1, 0)), "
        "`updated_at` = VALUES(`updated_at`)",
        (db.gen_id(), job_id, job_name or job_id, now, status, (error or None),
         str(config.SCHEDULER_TZ), expected_run_at, duration_ms,
         archived_count, source_deleted_count, consecutive, zero_days, now),
    )


def _record_failure(job_id: str, message: str, job_name=None,
                    duration_ms=None, expected_run_at=None) -> None:
    """失败记录必须独立事务：作业本身已回滚，同连接写入会一起丢失。"""
    try:
        with db.connection() as conn:
            record_run(conn, job_id, "failed", message, job_name=job_name,
                       duration_ms=duration_ms,
                       expected_run_at=expected_run_at)
    except Exception:
        logger.exception("调度心跳写入失败：%s", job_id)



def _job_states(scheduler) -> list:
    states = []
    for job in scheduler.get_jobs():
        next_run = getattr(job, "next_run_time", None)
        states.append((job.id, job.name,
                       next_run.isoformat() if next_run else None))
    return states


def _tz_name(value) -> str:
    """pytz 用 `.zone`，zoneinfo 用 `.key`，固定偏移退化为字符串。"""
    return getattr(value, "zone", None) or getattr(value, "key", None) or str(value)


def _previous_cron_fire(expr: str):
    """计算当前时刻之前最近一次 cron 触发点，用于执行偏离判断。"""
    if not expr or CronTrigger is None:
        return None
    try:
        trigger = CronTrigger.from_crontab(
            expr, timezone=config.SCHEDULER_TZ)
        now = datetime.now(timezone.utc)
        cursor = now - timedelta(days=40)
        previous = None
        for _ in range(50):
            nxt = trigger.get_next_fire_time(None, cursor)
            if nxt is None or nxt > now:
                break
            previous = nxt
            cursor = nxt + timedelta(seconds=1)
        return previous.isoformat() if previous else None
    except Exception:
        logger.exception("计算 cron 预期执行时间失败：%s", expr)
        return None


def _parse_iso(value):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def evaluate_scheduler_alerts(rows, expired_counts=None, now=None) -> list:
    """按告警规则评估心跳行；纯函数，供内部健康接口直接调用。"""
    alerts = []
    zero_threshold = int(getattr(config, "SCHEDULER_ZERO_ARCHIVE_DAYS", 3))
    batch_size = max(1, int(config.RETENTION_BATCH_SIZE))
    expired_total = sum(int(v or 0) for v in (expired_counts or {}).values())

    for row in rows:
        job_id = str(row.get("job_id") or "")
        if job_id == TZ_CHECK_JOB_ID:
            continue
        status = str(row.get("last_status") or "ok")
        failures = int(row.get("consecutive_failures") or 0)
        if status != "ok" and failures >= 2:
            alerts.append({
                "type": "heartbeat_failure", "job_id": job_id,
                "message": f"连续 {failures} 次心跳失败",
            })

        tz_value = row.get("tz")
        if tz_value and str(tz_value) != str(config.SCHEDULER_TZ):
            alerts.append({
                "type": "timezone_drift", "job_id": job_id,
                "message": f"时区 {tz_value} != {config.SCHEDULER_TZ}",
            })

        expected = _parse_iso(row.get("expected_run_at"))
        actual = _parse_iso(row.get("last_run_at"))
        if expected and actual:
            deviation = abs((actual - expected).total_seconds())
            if deviation > ALERT_DEVIATION_SECONDS:
                alerts.append({
                    "type": "execution_deviation", "job_id": job_id,
                    "message": f"执行偏离 {int(deviation)} 秒",
                })

        if job_id == "p10_retention":
            archived = int(row.get("archived_count") or 0)
            deleted = int(row.get("source_deleted_count") or 0)
            # 仅在“归档了却没删”时告警；archived < deleted 是幂等恢复（行在上一轮已
            # 归档、本轮才清理源表残留），属正常状态，结合删除前 id 全覆盖校验是安全的。
            if archived > deleted:
                alerts.append({
                    "type": "archive_mismatch", "job_id": job_id,
                    "message": f"归档新增 {archived} > 源表删除 {deleted}（归档未清理）",
                })
            if archived >= batch_size:
                alerts.append({
                    "type": "archive_batch_limit", "job_id": job_id,
                    "message": f"单批达到上限 {batch_size}",
                })
            zero_days = int(row.get("zero_archive_days") or 0)
            if archived == 0 and zero_days >= zero_threshold and expired_total > 0:
                alerts.append({
                    "type": "archive_zero_days", "job_id": job_id,
                    "message": f"连续 {zero_days} 天零归档，仍有 {expired_total} 行过期数据",
                })
    return alerts


def health_snapshot(rows, expired_counts=None) -> dict:
    """内部健康接口数据：每个作业的时区、预期/实际执行与告警。"""
    jobs = []
    for row in rows:
        job_id = str(row.get("job_id") or "")
        if job_id == TZ_CHECK_JOB_ID:
            continue
        jobs.append({
            "id": job_id,
            "name": row.get("job_name"),
            "next_run_at": row.get("next_run_at"),
            "tz": row.get("tz") or str(config.SCHEDULER_TZ),
            "last_status": row.get("last_status"),
            "last_run_at": row.get("last_run_at"),
            "expected_run_at": row.get("expected_run_at"),
            "duration_ms": row.get("duration_ms"),
            "archived_count": row.get("archived_count"),
            "source_deleted_count": row.get("source_deleted_count"),
            "consecutive_failures": int(row.get("consecutive_failures") or 0),
            "zero_archive_days": int(row.get("zero_archive_days") or 0),
        })
    jobs.sort(key=lambda item: item["id"])
    return {
        "checked_at": db.now_iso(),
        "scheduler_tz": str(config.SCHEDULER_TZ),
        "jobs": jobs,
        "expired_backlog": expired_counts or {},
        "alerts": evaluate_scheduler_alerts(rows, expired_counts),
    }


def validate_job_timezones(scheduler, fail_fast: Optional[bool] = None) -> list:
    """启动自检：cron 作业的 next_run_time / trigger 时区必须等于 SCHEDULER_TZ。

    调度器尚未 start 时 Job 没有 `next_run_time` 属性，因此回退到
    `job.trigger.timezone`；两种来源都覆盖后才能避免“以为校验了、实际没校验”。
    不一致时记录 `scheduler_tz_check` error 心跳；`SCHEDULER_TZ_FAIL_FAST=1`
    时直接抛错，让容器启动失败而不是带着错时区继续跑。
    """
    expected = str(config.SCHEDULER_TZ)
    if _cron_tz_mode() == "legacy":
        logger.warning("SCHEDULER_CRON_TZ_MODE=legacy，跳过时区强校验（回滚模式）")
        return []
    mismatches = []
    for job in scheduler.get_jobs():
        trigger = getattr(job, "trigger", None)
        if CronTrigger is not None and not isinstance(trigger, CronTrigger):
            continue
        next_run = getattr(job, "next_run_time", None)
        tzinfo = getattr(next_run, "tzinfo", None) or getattr(trigger, "timezone", None)
        if tzinfo is None:
            continue
        actual = _tz_name(tzinfo)
        if actual != expected:
            mismatches.append(f"{job.id}: {actual} != {expected}")

    if mismatches:
        message = "调度时区自检失败：" + "; ".join(mismatches)
        logger.error(message)
        _record_failure(TZ_CHECK_JOB_ID, message[:400], TZ_CHECK_JOB_NAME)
        strict = config.SCHEDULER_TZ_FAIL_FAST if fail_fast is None else fail_fast
        if strict:
            raise RuntimeError(message)
    else:
        logger.info("调度时区自检通过：%s", expected)
        try:
            with db.connection() as conn:
                record_run(conn, TZ_CHECK_JOB_ID, "ok", job_name=TZ_CHECK_JOB_NAME)
        except Exception:
            logger.exception("调度时区自检心跳写入失败")
    return mismatches


def add_heartbeat_job(scheduler) -> None:
    """注册心跳作业：启动即写一次，之后每 60s 刷新。"""
    def beat(conn):
        write_heartbeat(conn, _job_states(scheduler))

    scheduler.add_job(
        with_conn(beat, job_id=HEARTBEAT_JOB_ID),
        "interval",
        seconds=HEARTBEAT_INTERVAL_SECONDS,
        id=HEARTBEAT_JOB_ID,
        name=HEARTBEAT_JOB_NAME,
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        next_run_time=datetime.now(),
    )


def add_retention_job(scheduler) -> None:
    """注册日志归档清理：每日 `RETENTION_RUN_TIME` 执行（默认 03:30）。"""
    register_cron_job(scheduler, CronJobSpec(
        job_id="p10_retention",
        name="日志归档清理",
        cron=hm_to_cron(config.RETENTION_RUN_TIME, "03:30"),
        func=retention.run_retention,
        heartbeat_key="p10_retention",
        misfire_grace_time=3600,
        # legacy 回滚时仍保持旧的字符串 cron 行为（继承 scheduler 时区）。
        legacy_keep_scheduler_tz=True,
    ))


def with_conn(func, job_id=None, expected_cron=None):
    """定时作业统一获取连接；异常在这里吞掉并记录，避免作业被 APScheduler 摘除。

    传入 `job_id` 时顺带写心跳执行结果与指标，失败记录走独立事务。
    供应用内调度与独立调度进程（app/scheduler_worker.py）共用。
    """
    def run():
        started = time.monotonic()
        expected_at = _previous_cron_fire(expected_cron) if expected_cron else None
        try:
            with db.connection() as conn:
                result = func(conn)
                if job_id:
                    metrics = result if isinstance(result, dict) else {}
                    record_run(
                        conn, job_id, "ok",
                        expected_run_at=expected_at,
                        duration_ms=_duration_ms(started),
                        archived_count=metrics.get("archived_count"),
                        source_deleted_count=metrics.get("source_deleted_count"),
                    )
            if result:
                logger.info("scheduler job %s: %s", func.__name__, result)
            return result
        except Exception as exc:
            logger.exception("scheduler job failed: %s", func.__name__)
            if job_id:
                _record_failure(
                    job_id, str(exc)[:400],
                    duration_ms=_duration_ms(started),
                    expected_run_at=expected_at,
                )
            return None
    return run


def start() -> bool:
    """按配置启动调度器；重复调用无副作用。"""
    global _scheduler
    if not config.SCHEDULER_ENABLED:
        logger.info("scheduler disabled by SCHEDULER_ENABLED=0")
        return False
    if BackgroundScheduler is None:
        logger.warning("APScheduler 未安装，跳过定时提醒（pip install -r requirements.txt）")
        return False
    if _scheduler and _scheduler.running:
        return True

    _scheduler = BackgroundScheduler(timezone=config.SCHEDULER_TZ)
    daily_h, daily_m = parse_hm(config.DAILY_REMIND_TIME, "09:00")
    missing_h, missing_m = parse_hm(config.MISSING_REMIND_TIME, "20:00")
    sub_h, sub_m = parse_hm(config.SUBSCRIPTION_REMIND_TIME, "10:00")

    register_cron_job(_scheduler, CronJobSpec(
        job_id="p6_daily_remind",
        name="每日填报提醒",
        cron=hm_to_cron(config.DAILY_REMIND_TIME, "09:00"),
        func=notify.run_daily_reminders,
        heartbeat_key="p6_daily_remind",
    ))
    register_cron_job(_scheduler, CronJobSpec(
        job_id="p6_missing_remind",
        name="当日未提交提醒",
        cron=hm_to_cron(config.MISSING_REMIND_TIME, "20:00"),
        func=notify.run_missing_reminders,
        heartbeat_key="p6_missing_remind",
    ))
    _scheduler.add_job(
        with_conn(notify.run_due_reminders, job_id="p6_due_remind"), "interval",
        minutes=5, id="p6_due_remind", name="截止前提醒",
        replace_existing=True, coalesce=True, max_instances=1,
    )
    register_cron_job(_scheduler, CronJobSpec(
        job_id="p13_subscription_remind",
        name="套餐到期提醒",
        cron=hm_to_cron(config.SUBSCRIPTION_REMIND_TIME, "10:00"),
        func=billing.run_expiry_reminders,
        heartbeat_key="p13_subscription_remind",
    ))
    _scheduler.add_job(
        with_conn(billing_orders.sync_due_orders, job_id="p16_virtual_payment_sync"), "interval",
        minutes=5, id="p16_virtual_payment_sync", name="虚拟支付查单与补发",
        replace_existing=True, coalesce=True, max_instances=1,
    )
    add_retention_job(_scheduler)
    add_heartbeat_job(_scheduler)
    validate_job_timezones(_scheduler)
    _scheduler.start()
    logger.info("scheduler started: daily=%02d:%02d missing=%02d:%02d sub=%02d:%02d tz=%s",
                daily_h, daily_m, missing_h, missing_m, sub_h, sub_m, config.SCHEDULER_TZ)
    return True


def shutdown() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("scheduler stopped")
    _scheduler = None


def status(conn=None) -> dict:
    """工作台运行监控用：优先取进程内调度，进程内未启动时读心跳表。

    Web 进程（SCHEDULER_ENABLED=0）通过心跳判断独立调度容器是否存活。
    """
    local_running = bool(_scheduler is not None and getattr(_scheduler, "running", False))
    jobs = []
    source = "none"

    if local_running and _scheduler is not None:
        for job in _scheduler.get_jobs():
            next_run = getattr(job, "next_run_time", None)
            jobs.append({
                "id": job.id,
                "name": job.name,
                "nextRun": next_run.isoformat() if next_run else None,
            })
        source = "process"

    beat_fresh = False
    last_beat = None
    if conn is not None:
        try:
            rows = db.query(
                conn,
                "SELECT `job_id`, `job_name`, `next_run_at`, `updated_at` "
                "FROM `scheduler_heartbeats` ORDER BY `job_id` ASC",
            )
        except Exception:
            logger.exception("读取调度心跳失败")
            rows = []
        ages = [age for age in (_iso_seconds_ago(r.get("updated_at")) for r in rows)
                if age is not None]
        if rows:
            last_beat = max((r.get("updated_at") or "" for r in rows), default=None)
            beat_fresh = bool(ages) and min(ages) <= HEARTBEAT_STALE_SECONDS
            if not local_running:
                jobs = [{
                    "id": r.get("job_id"),
                    "name": r.get("job_name"),
                    "nextRun": r.get("next_run_at"),
                } for r in rows if r.get("job_id") != TZ_CHECK_JOB_ID]
                source = "heartbeat"

    return {
        "enabled": bool(config.SCHEDULER_ENABLED) or beat_fresh,
        "running": local_running or beat_fresh,
        "source": source,
        "stale": bool(jobs) and not local_running and not beat_fresh,
        "lastHeartbeatAt": last_beat,
        "timezone": config.SCHEDULER_TZ,
        "dailyRemindTime": config.DAILY_REMIND_TIME,
        "missingRemindTime": config.MISSING_REMIND_TIME,
        "remindBeforeMinutes": config.REMIND_BEFORE_MINUTES,
        "jobs": jobs,
    }
