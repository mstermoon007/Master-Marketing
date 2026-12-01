-- 报数机器人AI · P9 回滚：删除横向对比表
--
-- 只删除 analysis_comparisons（B1 新增），不影响 analysis_tasks / analysis_results
-- 等基础分析数据。重复执行无副作用。
--
-- 执行（在 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
--     < sql/migrate_p9_analysis_comparisons_rollback.sql

SET NAMES utf8mb4;
USE `jinribao`;

DROP TABLE IF EXISTS `analysis_comparisons`;

SELECT 'analysis_comparisons_exists' AS check_name, COUNT(*) AS expected_0
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'analysis_comparisons';
