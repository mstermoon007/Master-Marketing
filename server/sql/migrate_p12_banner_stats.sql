-- MDY报数 · P12 增量迁移：首页 Banner 每日曝光/点击统计
--
-- 目标：按「Banner + 业务日期（东八区）」累加曝光与点击，供管理后台查看效果；
--       不记录用户标识、IP 或设备信息，匿名可用。
--
-- 前置：P11（home_banners 表）。
--
-- 部署（在 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
--     < sql/migrate_p12_banner_stats.sql
--
-- 特性：
--   1) CREATE TABLE IF NOT EXISTS，重复执行无副作用；
--   2) 唯一键 (banner_id, stat_date) 保证同一 Banner 同一天只有一行，写入走累加 upsert。
--
-- 回滚：migrate_p12_banner_stats_rollback.sql（仅删除统计表，不影响 Banner 配置）。

SET NAMES utf8mb4;
USE `jinribao`;

CREATE TABLE IF NOT EXISTS `banner_daily_stats` (
  `id`          CHAR(24)    NOT NULL,
  `banner_id`   CHAR(24)    NOT NULL,
  `stat_date`   CHAR(10)    NOT NULL COMMENT '业务日期 YYYY-MM-DD（东八区）',
  `impressions` INT         NOT NULL DEFAULT 0 COMMENT '曝光次数',
  `clicks`      INT         NOT NULL DEFAULT 0 COMMENT '点击次数',
  `created_at`  VARCHAR(32) NOT NULL,
  `updated_at`  VARCHAR(32) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_banner_stat_date` (`banner_id`, `stat_date`),
  KEY `idx_banner_stat_date` (`stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 部署自检（表应为 1；唯一键按列计数应为 2：banner_id + stat_date）
SELECT 'banner_daily_stats_exists' AS check_name, COUNT(*) AS expected_1
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'banner_daily_stats';

SELECT 'uk_banner_stat_date_columns' AS check_name, COUNT(*) AS expected_2
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'banner_daily_stats'
  AND INDEX_NAME = 'uk_banner_stat_date';
