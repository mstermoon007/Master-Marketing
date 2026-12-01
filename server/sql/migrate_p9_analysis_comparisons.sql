-- 报数机器人AI · 增量迁移：横向对比结果（B1）
--
-- 背景：多团队横向对比需要把「一次对比」的范围、指标版本与结果固化下来，
--       便于重复触发幂等复用与历史追溯；单团队分析仍落在 analysis_* 表。
--
-- 幂等键：(workspace_id, scope_hash, period_start, period_end, rule_version)
--   scope_hash = sha256(workspace_id | department_id | 排序后的 team_ids)，
--   仅用于范围内团队集合变化时区分记录，不作为安全边界。
--
-- 前置：已执行 migrate_p3_analysis.sql / migrate_p4_workspaces.sql。
--
-- 部署（在 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
--     < sql/migrate_p9_analysis_comparisons.sql
--
-- 特性：CREATE TABLE IF NOT EXISTS，重复执行无副作用。
-- 回滚：migrate_p9_analysis_comparisons_rollback.sql（删除对比表，不动基础分析数据）。

SET NAMES utf8mb4;
USE `jinribao`;

CREATE TABLE IF NOT EXISTS `analysis_comparisons` (
  `id`                 CHAR(24)     NOT NULL,
  `workspace_id`       CHAR(24)     NOT NULL,
  `department_id`      CHAR(24)     NULL COMMENT '按部门筛选时的部门 id',
  `scope_hash`         VARCHAR(64)  NOT NULL COMMENT 'sha256(workspace|department|排序后的 team_ids)',
  `team_ids`           JSON         NULL COMMENT '本次实际对比的团队 id（排序后）',
  `period_start`       VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `period_end`         VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `metric_version`     INT          NOT NULL DEFAULT 1,
  `rule_version`       INT          NOT NULL DEFAULT 1,
  `status`             VARCHAR(16)  NOT NULL DEFAULT 'running' COMMENT 'running|success|partial|failed',
  `summary`            JSON         NULL COMMENT '汇总与逐团队指标快照',
  `data_snapshot_time` VARCHAR(32)  NULL,
  `execution_id`       VARCHAR(64)  NULL,
  `request_by`         VARCHAR(128) NULL,
  `error_message`      VARCHAR(512) NULL,
  `created_at`         VARCHAR(32)  NOT NULL,
  `finished_at`        VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_compare_idem` (`workspace_id`, `scope_hash`, `period_start`, `period_end`, `rule_version`),
  KEY `idx_compare_ws_time` (`workspace_id`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 部署自检（应为 1）
SELECT 'analysis_comparisons_exists' AS check_name, COUNT(*) AS expected_1
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'analysis_comparisons';

SELECT 'uk_compare_idem_exists' AS check_name, COUNT(*) AS expected_1
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'analysis_comparisons'
  AND INDEX_NAME = 'uk_compare_idem';
