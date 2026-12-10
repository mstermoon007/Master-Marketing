-- MDY报数 · P10 回滚：删除源日志表独立 created_at 索引
--
-- 影响：仅删除 idx_audit_logs_created_at / idx_notification_logs_created_at 两个二级索引；
--       主表 `audit_logs` / `notification_logs` 数据与其他索引不受影响。
--       回滚后退化为全表扫描，仅在确认索引引发问题时执行。
--
-- 幂等：先查 information_schema.STATISTICS，索引不存在则跳过。

SET NAMES utf8mb4;
USE `jinribao`;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'audit_logs'
      AND INDEX_NAME = 'idx_audit_logs_created_at') > 0,
  'ALTER TABLE `audit_logs` DROP INDEX `idx_audit_logs_created_at`, ALGORITHM=INPLACE, LOCK=NONE',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'notification_logs'
      AND INDEX_NAME = 'idx_notification_logs_created_at') > 0,
  'ALTER TABLE `notification_logs` DROP INDEX `idx_notification_logs_created_at`, ALGORITHM=INPLACE, LOCK=NONE',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 回滚自检（应为 0）
SELECT 'log_retention_indexes_dropped' AS check_name,
       COUNT(*) AS index_count
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('audit_logs', 'notification_logs')
  AND INDEX_NAME IN ('idx_audit_logs_created_at', 'idx_notification_logs_created_at');
