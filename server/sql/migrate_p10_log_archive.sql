-- MDY报数 · P10 增量迁移：审计 / 通知日志归档表
--
-- 目标：调度作业每日把超过保留期的 `audit_logs` / `notification_logs`
--       先迁入对应的 `*_archive` 表，再从主表删除，控制数据体积。
--       保留天数与执行时间由环境变量控制（见 .env.example）。
-- 前置：已执行 migrate_p6_notifications.sql（通知表）与 migrate_p7_notify_scope.sql。
--
-- 部署（在项目根或 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao < server/sql/migrate_p10_log_archive.sql
--   非 Docker：mysql -h <host> -u <user> -p <db> < server/sql/migrate_p10_log_archive.sql
--
-- 特性：
--   1) 幂等：CREATE TABLE IF NOT EXISTS，重复执行不报错；
--   2) 归档表主键与源表一致，作业中途失败可安全重跑；
--   3) 通知归档表不复制去重唯一键，只保留主键与时间索引。
--
-- 回滚：migrate_p10_log_archive_rollback.sql（仅删除两张归档表，主表数据不受影响）。

SET NAMES utf8mb4;
USE `jinribao`;

CREATE TABLE IF NOT EXISTS `audit_logs_archive` (
  `id`           CHAR(24)     NOT NULL,
  `team_id`      VARCHAR(32)  NULL,
  `workspace_id` CHAR(24)     NULL,
  `actor`        VARCHAR(128) NOT NULL COMMENT 'openid',
  `action`       VARCHAR(64)  NOT NULL,
  `target_type`  VARCHAR(64)  NULL,
  `target_id`    VARCHAR(128) NULL,
  `detail`       JSON         NULL,
  `created_at`   VARCHAR(32)  NOT NULL,
  `archived_at`  VARCHAR(32)  NOT NULL COMMENT '迁入归档表的时间',
  PRIMARY KEY (`id`),
  KEY `idx_audit_archive_time` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `notification_logs_archive` (
  `id`            CHAR(24)     NOT NULL,
  `workspace_id`  CHAR(24)     NULL,
  `team_id`       VARCHAR(32)  NULL,
  `scope_key`     VARCHAR(64)  NOT NULL DEFAULT '',
  `user_id`       VARCHAR(128) NOT NULL COMMENT 'openid',
  `notify_type`   VARCHAR(32)  NOT NULL,
  `period_key`    VARCHAR(64)  NOT NULL,
  `template_id`   VARCHAR(64)  NULL,
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'pending',
  `error_message` VARCHAR(512) NULL,
  `payload`       JSON         NULL,
  `created_at`    VARCHAR(32)  NOT NULL,
  `sent_at`       VARCHAR(32)  NULL,
  `archived_at`   VARCHAR(32)  NOT NULL COMMENT '迁入归档表的时间',
  PRIMARY KEY (`id`),
  KEY `idx_notify_archive_time` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 部署自检（应为 2）
SELECT 'log_archive_tables_exist' AS check_name,
       COUNT(*) AS table_count
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('audit_logs_archive', 'notification_logs_archive');
