"""日志保留策略：过期审计 / 通知日志先归档再删除。

- 由调度器每日按 `RETENTION_RUN_TIME`（默认 03:30）执行；
- `*_RETENTION_DAYS=0` 表示关闭该表的清理；
- 每批按 `created_at` 升序取 N 行，先 `INSERT IGNORE` 到归档表，再按 id 删除源表，
  每批单独提交，避免大事务长时间持锁；
- 归档表主键与源表一致，重复执行 / 中途失败后重跑都不会产生重复归档。

`created_at` 统一为 UTC ISO 字符串，截止时间用同一格式生成，字典序比较即时间序。
"""
import logging
from datetime import datetime, timedelta, timezone

from .. import config, db

logger = logging.getLogger("jinribao.retention")

# 与 schema.sql 中源表列顺序保持一致
AUDIT_COLUMNS = (
    "id", "team_id", "workspace_id", "actor", "action",
    "target_type", "target_id", "detail", "created_at",
)
NOTIFICATION_COLUMNS = (
    "id", "workspace_id", "team_id", "scope_key", "user_id", "notify_type",
    "period_key", "template_id", "status", "error_message", "payload",
    "created_at", "sent_at",
)

__all__ = ["run_retention"]


def _cutoff_iso(days: int) -> str:
    """与 db.now_iso 同形（UTC，带 Z），保证与存量 created_at 可直接字符串比较。"""
    moment = datetime.now(timezone.utc) - timedelta(days=days)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _archive_batch(conn, source: str, archive: str, columns: tuple,
                   cutoff: str, archived_at: str, batch_size: int) -> int:
    """循环迁移单表过期数据，返回迁出的行数。"""
    col_sql = ", ".join(f"`{c}`" for c in columns)
    moved = 0
    while True:
        rows = db.query(
            conn,
            f"SELECT `id` FROM `{source}` WHERE `created_at` < %s "
            f"ORDER BY `created_at` ASC LIMIT %s",
            (cutoff, batch_size),
        )
        ids = [row["id"] for row in rows]
        if not ids:
            break

        id_marks = ", ".join(["%s"] * len(ids))
        db.execute(
            conn,
            f"INSERT IGNORE INTO `{archive}` ({col_sql}, `archived_at`) "
            f"SELECT {col_sql}, %s FROM `{source}` WHERE `id` IN ({id_marks})",
            (archived_at, *ids),
        )
        db.execute(
            conn,
            f"DELETE FROM `{source}` WHERE `id` IN ({id_marks})",
            tuple(ids),
        )
        conn.commit()
        moved += len(ids)
        if len(ids) < batch_size:
            break
    return moved


def run_retention(conn) -> dict:
    """按配置归档并删除过期日志；返回 {audit, notification} 迁出条数。"""
    batch_size = max(1, int(config.RETENTION_BATCH_SIZE))
    archived_at = db.now_iso()
    stats = {"audit": 0, "notification": 0}

    if config.AUDIT_LOG_RETENTION_DAYS > 0:
        stats["audit"] = _archive_batch(
            conn, "audit_logs", "audit_logs_archive", AUDIT_COLUMNS,
            _cutoff_iso(config.AUDIT_LOG_RETENTION_DAYS),
            archived_at, batch_size,
        )
    if config.NOTIFICATION_LOG_RETENTION_DAYS > 0:
        stats["notification"] = _archive_batch(
            conn, "notification_logs", "notification_logs_archive",
            NOTIFICATION_COLUMNS,
            _cutoff_iso(config.NOTIFICATION_LOG_RETENTION_DAYS),
            archived_at, batch_size,
        )

    if stats["audit"] or stats["notification"]:
        logger.info("日志归档完成：%s", stats)
    return stats
