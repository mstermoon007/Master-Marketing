"""日志保留策略：过期审计 / 通知日志先归档再删除。

- 由调度器每日按 `RETENTION_RUN_TIME`（默认 03:30）执行；
- `*_RETENTION_DAYS=0` 表示关闭该表的清理；
- 每批按 `created_at` 升序取 N 行，先 `INSERT IGNORE` 到归档表，再按 id 删除源表，
  每批单独提交，避免大事务长时间持锁；
- 删除前校验归档表已存在全部选中 id，防止 INSERT IGNORE 吞掉结构漂移错误导致
  “未归档却删除”；统计值用 INSERT IGNORE 实际受影响行数，不用选中行数；
- 归档表主键与源表一致，重复执行 / 中途失败后重跑都不会产生重复归档；
- `RETENTION_DRY_RUN=1` 时只统计过期行数、不归档不删除，供演练与首次生产观察。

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

__all__ = ["run_retention", "count_expired"]


def _cutoff_iso(days: int) -> str:
    """与 db.now_iso 同形（UTC，带 Z），保证与存量 created_at 可直接字符串比较。"""
    moment = datetime.now(timezone.utc) - timedelta(days=days)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _count_expired(conn, source: str, cutoff: str) -> int:
    row = db.one(
        conn,
        f"SELECT COUNT(*) AS `n` FROM `{source}` WHERE `created_at` < %s",
        (cutoff,),
    )
    return int(row.get("n") or 0) if row else 0


def count_expired(conn) -> dict:
    """只读统计各源表当前过期行数，供告警判断“有积压但零归档”。"""
    stats = {}
    if config.AUDIT_LOG_RETENTION_DAYS > 0:
        stats["audit"] = _count_expired(
            conn, "audit_logs",
            _cutoff_iso(config.AUDIT_LOG_RETENTION_DAYS),
        )
    if config.NOTIFICATION_LOG_RETENTION_DAYS > 0:
        stats["notification"] = _count_expired(
            conn, "notification_logs",
            _cutoff_iso(config.NOTIFICATION_LOG_RETENTION_DAYS),
        )
    return stats


def _archive_batch(conn, source: str, archive: str, columns: tuple,
                   cutoff: str, archived_at: str, batch_size: int):
    """循环迁移单表过期数据，返回 (归档新增数, 源表删除数, 是否触及单批上限)。"""
    col_sql = ", ".join(f"`{c}`" for c in columns)
    archived = 0
    deleted = 0
    batch_limit_reached = False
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
        if len(ids) >= batch_size:
            batch_limit_reached = True

        id_marks = ", ".join(["%s"] * len(ids))
        # 统计值用 INSERT IGNORE 的实际受影响行数（真正新归档的行数），不用 len(ids)：
        # 幂等重跑时已归档的行被 IGNORE，affected rows = 0，仍应继续删除源表残留。
        archived += db.execute(
            conn,
            f"INSERT IGNORE INTO `{archive}` ({col_sql}, `archived_at`) "
            f"SELECT {col_sql}, %s FROM `{source}` WHERE `id` IN ({id_marks})",
            (archived_at, *ids),
        )
        # 删除前校验：归档表必须已存在全部选中 id。INSERT IGNORE 会吞掉结构漂移类
        # 非重复错误（如归档表多了 NOT NULL 无默认列），导致“未归档却删除”的数据
        # 丢失；这里用 COUNT 对账，不一致则抛错中止（本批未 commit，源表不动）。
        verify = db.one(
            conn,
            f"SELECT COUNT(*) AS `n` FROM `{archive}` WHERE `id` IN ({id_marks})",
            tuple(ids),
        )
        present = int((verify or {}).get("n") or 0)
        if present != len(ids):
            raise RuntimeError(
                f"归档完整性校验失败：源表 `{source}` 选中 {len(ids)} 行，"
                f"归档表 `{archive}` 仅存在 {present} 行（INSERT IGNORE 可能因结构漂移"
                f"未全部写入）；已中止删除，源表数据未动"
            )
        deleted += db.execute(
            conn,
            f"DELETE FROM `{source}` WHERE `id` IN ({id_marks})",
            tuple(ids),
        )
        conn.commit()
        if len(ids) < batch_size:
            break
    return archived, deleted, batch_limit_reached


def run_retention(conn) -> dict:
    """按配置归档并删除过期日志；返回迁出条数与归档/删除明细。"""
    batch_size = max(1, int(config.RETENTION_BATCH_SIZE))
    archived_at = db.now_iso()
    stats = {
        "audit": 0,
        "notification": 0,
        "archived_count": 0,
        "source_deleted_count": 0,
    }

    if config.RETENTION_DRY_RUN:
        # 只统计不写不删：返回各表将被归档/删除的行数，供演练与首次生产观察。
        if config.AUDIT_LOG_RETENTION_DAYS > 0:
            n = _count_expired(
                conn, "audit_logs",
                _cutoff_iso(config.AUDIT_LOG_RETENTION_DAYS),
            )
            stats["audit"] = n
            stats["archived_count"] += n
            stats["source_deleted_count"] += n
        if config.NOTIFICATION_LOG_RETENTION_DAYS > 0:
            n = _count_expired(
                conn, "notification_logs",
                _cutoff_iso(config.NOTIFICATION_LOG_RETENTION_DAYS),
            )
            stats["notification"] = n
            stats["archived_count"] += n
            stats["source_deleted_count"] += n
        stats["dry_run"] = True
        logger.info("日志归档 DRY-RUN（仅统计，不归档不删除）：%s", stats)
        return stats

    if config.AUDIT_LOG_RETENTION_DAYS > 0:
        archived, deleted, _ = _archive_batch(
            conn, "audit_logs", "audit_logs_archive", AUDIT_COLUMNS,
            _cutoff_iso(config.AUDIT_LOG_RETENTION_DAYS),
            archived_at, batch_size,
        )
        stats["audit"] = deleted
        stats["archived_count"] += archived
        stats["source_deleted_count"] += deleted
    if config.NOTIFICATION_LOG_RETENTION_DAYS > 0:
        archived, deleted, _ = _archive_batch(
            conn, "notification_logs", "notification_logs_archive",
            NOTIFICATION_COLUMNS,
            _cutoff_iso(config.NOTIFICATION_LOG_RETENTION_DAYS),
            archived_at, batch_size,
        )
        stats["notification"] = deleted
        stats["archived_count"] += archived
        stats["source_deleted_count"] += deleted

    if stats["archived_count"] or stats["source_deleted_count"]:
        logger.info("日志归档完成：%s", stats)
    return stats

