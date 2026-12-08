-- MDY报数 · P11 增量迁移：首页 3 图 Banner 配置表
--
-- 目标：首页固定 3 个图片位，用于广告或项目推介；内容可由服务端配置，
--       小程序未登录也可通过公开接口读取，无需发版。
--
-- 前置：无（可独立执行）。
--
-- 部署（在 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
--     < sql/migrate_p11_home_banners.sql
--
-- 特性：
--   1) CREATE TABLE IF NOT EXISTS，重复执行无副作用；
--   2) 固定 3 个 slot，用唯一键兜底，避免运营配置出第 4 张；
--   3) 默认写入 3 条项目推介，INSERT IGNORE 不会覆盖已配置内容。
--
-- 回滚：migrate_p11_home_banners_rollback.sql（仅删除 Banner 表）。

SET NAMES utf8mb4;
USE `jinribao`;

CREATE TABLE IF NOT EXISTS `home_banners` (
  `id`          CHAR(24)     NOT NULL,
  `slot`        TINYINT      NOT NULL COMMENT '固定位置 1..3',
  `title`       VARCHAR(64)  NOT NULL,
  `description` VARCHAR(255) NULL,
  `image_url`   VARCHAR(512) NULL COMMENT 'HTTPS 图片地址；为空时前端用渐变兜底卡',
  `link_type`   VARCHAR(16)  NOT NULL DEFAULT 'none' COMMENT 'none|page|web|contact',
  `link_value`  VARCHAR(512) NULL,
  `sort`        INT          NOT NULL DEFAULT 0,
  `status`      VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|inactive',
  `is_ad`       TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否商业广告，前端展示「广告」角标',
  `start_at`    VARCHAR(32)  NULL COMMENT 'ISO8601 UTC，空表示立即生效',
  `end_at`      VARCHAR(32)  NULL COMMENT 'ISO8601 UTC，空表示长期有效',
  `created_by`  VARCHAR(128) NULL,
  `created_at`  VARCHAR(32)  NOT NULL,
  `updated_at`  VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_home_banner_slot` (`slot`),
  KEY `idx_home_banner_status_sort` (`status`, `sort`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

SET @now_iso = CONCAT(DATE_FORMAT(UTC_TIMESTAMP(), '%Y-%m-%dT%H:%i:%s'), '.000Z');

INSERT IGNORE INTO `home_banners`
  (`id`, `slot`, `title`, `description`, `image_url`, `link_type`, `link_value`,
   `sort`, `status`, `is_ad`, `start_at`, `end_at`, `created_by`, `created_at`, `updated_at`)
VALUES
  (LEFT(MD5('mdy-home-banner-1'), 24), 1,
   '快速填报', '按模板填写当日成果，草稿自动保存，支持近 31 天补录。',
   NULL, 'page', '/pages/report/report', 10, 'active', 0, NULL, NULL, NULL, @now_iso, NULL),
  (LEFT(MD5('mdy-home-banner-2'), 24), 2,
   '我的统计', '个人提交趋势与字段汇总，数据由服务端统一计算。',
   NULL, 'page', '/pages/stats/stats', 20, 'active', 0, NULL, NULL, NULL, @now_iso, NULL),
  (LEFT(MD5('mdy-home-banner-3'), 24), 3,
   '消息提醒', '填报、截止、未提交与异常预警，可在通知设置中按需开启。',
   NULL, 'page', '/pages/notification-settings/notification-settings', 30, 'active', 0, NULL, NULL, NULL, @now_iso, NULL);

-- 部署自检（均应为 1 / 3）
SELECT 'home_banners_exists' AS check_name, COUNT(*) AS expected_1
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_banners';

SELECT 'uk_home_banner_slot_exists' AS check_name, COUNT(*) AS expected_1
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_banners'
  AND INDEX_NAME = 'uk_home_banner_slot';

SELECT 'home_banners_seeded' AS check_name, COUNT(*) AS expected_3
FROM `home_banners`
WHERE `status` = 'active';
