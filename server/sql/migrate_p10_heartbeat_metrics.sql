-- P10 心跳增强：记录时区、预期/实际执行、耗时与归档计数
-- 幂等：每列先查 information_schema，不存在才 ADD COLUMN。
SET NAMES utf8mb4;
USE `jinribao`;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
      AND COLUMN_NAME = 'expected_run_at') = 0,
  'ALTER TABLE `scheduler_heartbeats` ADD COLUMN `expected_run_at` VARCHAR(32) NULL COMMENT ''本次执行预期时间（cron 上次触发点）'' AFTER `last_run_at`',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
      AND COLUMN_NAME = 'tz') = 0,
  'ALTER TABLE `scheduler_heartbeats` ADD COLUMN `tz` VARCHAR(64) NULL COMMENT ''作业时区，如 Asia/Shanghai'' AFTER `expected_run_at`',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
      AND COLUMN_NAME = 'duration_ms') = 0,
  'ALTER TABLE `scheduler_heartbeats` ADD COLUMN `duration_ms` INT UNSIGNED NULL COMMENT ''最近一次执行耗时（毫秒）'' AFTER `tz`',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
      AND COLUMN_NAME = 'archived_count') = 0,
  'ALTER TABLE `scheduler_heartbeats` ADD COLUMN `archived_count` INT UNSIGNED NULL COMMENT ''P10 最近一次归档新增数'' AFTER `duration_ms`',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
      AND COLUMN_NAME = 'source_deleted_count') = 0,
  'ALTER TABLE `scheduler_heartbeats` ADD COLUMN `source_deleted_count` INT UNSIGNED NULL COMMENT ''P10 最近一次源表删除数'' AFTER `archived_count`',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
      AND COLUMN_NAME = 'consecutive_failures') = 0,
  'ALTER TABLE `scheduler_heartbeats` ADD COLUMN `consecutive_failures` TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT ''连续失败次数'' AFTER `source_deleted_count`',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
      AND COLUMN_NAME = 'zero_archive_days') = 0,
  'ALTER TABLE `scheduler_heartbeats` ADD COLUMN `zero_archive_days` INT UNSIGNED NOT NULL DEFAULT 0 COMMENT ''P10 连续零归档天数'' AFTER `consecutive_failures`',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SELECT 'heartbeat_metric_columns' AS check_name, COUNT(*) AS value
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'
  AND COLUMN_NAME IN ('expected_run_at','tz','duration_ms','archived_count',
                      'source_deleted_count','consecutive_failures','zero_archive_days');
