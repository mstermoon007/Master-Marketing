-- MDY报数 · P10 增量迁移：源日志表独立 created_at 索引
--
-- 背景：归档清理查询为全局 `WHERE created_at < cutoff ORDER BY created_at LIMIT N`，
--       现有复合索引以 team_id / workspace_id 开头，最左前缀不匹配，日志量大后会退化为
--       全表 / 全索引扫描。本迁移为两张源表各加一个独立 `created_at` 二级索引。
--
-- 幂等：先查 information_schema.STATISTICS，索引已存在则跳过（重复执行不报错）。
-- 在线：ALTER TABLE ... ALGORITHM=INPLACE, LOCK=NONE，不阻塞读写，低峰执行即可。
-- 回滚：migrate_p10_log_retention_index_rollback.sql（DROP INDEX，主表数据不受影响）。
--
-- 执行前先确认走索引（应出现 key = idx_audit_logs_created_at / idx_notification_logs_created_at）：
--   EXPLAIN SELECT `id` FROM `audit_logs` WHERE `created_at` < '2026-01-01T00:00:00.000Z'
--     ORDER BY `created_at` ASC LIMIT 500;
--
-- 部署（在项目根或 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao < server/sql/migrate_p10_log_retention_index.sql
--   非 Docker：mysql -h <host> -u <user> -p <db> < server/sql/migrate_p10_log_retention_index.sql

SET NAMES utf8mb4;
USE `jinribao`;

-- audit_logs(created_at)：服务归档清理的范围扫描 + ORDER BY
SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'audit_logs'
      AND INDEX_NAME = 'idx_audit_logs_created_at') = 0,
  'ALTER TABLE `audit_logs` ADD INDEX `idx_audit_logs_created_at` (`created_at`), ALGORITHM=INPLACE, LOCK=NONE',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- notification_logs(created_at)：同上
SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'notification_logs'
      AND INDEX_NAME = 'idx_notification_logs_created_at') = 0,
  'ALTER TABLE `notification_logs` ADD INDEX `idx_notification_logs_created_at` (`created_at`), ALGORITHM=INPLACE, LOCK=NONE',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 部署自检（应为 2）
SELECT 'log_retention_indexes_exist' AS check_name,
       COUNT(*) AS index_count
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('audit_logs', 'notification_logs')
  AND INDEX_NAME IN ('idx_audit_logs_created_at', 'idx_notification_logs_created_at');
