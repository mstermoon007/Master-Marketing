-- MDY报数 · P13 增量迁移：套餐与空间订阅（收费基础设施）
--
-- 目标：按工作空间订阅套餐，先支持线下签约/手动分配，不接线上支付。
--       `plans` 维护套餐目录与权益，`workspace_subscriptions` 记录每个空间的生效订阅。
--
-- 前置：P4（workspaces 表）。
--
-- 部署（在 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
--     < sql/migrate_p13_billing.sql
--
-- 特性：
--   1) CREATE TABLE IF NOT EXISTS + INSERT IGNORE，重复执行无副作用；
--   2) 种子套餐 legacy/free/pro/enterprise，legacy 不限制席位以兼容存量空间；
--   3) 存量工作空间自动回填为 legacy，避免上线后突然降级阻断既有功能；
--      新建空间没有订阅记录时，服务层回退 free。
--
-- 回滚：migrate_p13_billing_rollback.sql（仅删除订阅与套餐表）。

SET NAMES utf8mb4;
USE `jinribao`;

CREATE TABLE IF NOT EXISTS `plans` (
  `id`          CHAR(24)      NOT NULL,
  `code`        VARCHAR(32)   NOT NULL COMMENT '套餐编码，如 legacy/free/pro/enterprise',
  `name`        VARCHAR(64)   NOT NULL,
  `seat_limit`  INT           NULL COMMENT '默认席位上限；NULL 表示不限',
  `features`    JSON          NULL COMMENT '权益编码数组',
  `price_month` DECIMAL(10,2) NOT NULL DEFAULT 0.00 COMMENT '月费（元），线下签约展示用',
  `status`      VARCHAR(16)   NOT NULL DEFAULT 'active' COMMENT 'active|inactive',
  `sort`        INT           NOT NULL DEFAULT 0,
  `created_at`  VARCHAR(32)   NOT NULL,
  `updated_at`  VARCHAR(32)   NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_plans_code` (`code`),
  KEY `idx_plans_status_sort` (`status`, `sort`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `workspace_subscriptions` (
  `id`            CHAR(24)     NOT NULL,
  `workspace_id`  CHAR(24)     NOT NULL,
  `plan_code`     VARCHAR(32)  NOT NULL,
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|trial|expired|suspended',
  `seat_limit`    INT          NULL COMMENT '覆盖套餐默认席位上限；NULL 表示沿用套餐',
  `started_at`    VARCHAR(32)  NOT NULL,
  `expires_at`    VARCHAR(32)  NULL COMMENT 'ISO8601 UTC，空表示长期有效',
  `trial_ends_at` VARCHAR(32)  NULL COMMENT '试用状态结束时间',
  `source`        VARCHAR(16)  NOT NULL DEFAULT 'manual' COMMENT 'offline|manual|trial',
  `note`          VARCHAR(255) NULL,
  `created_by`    VARCHAR(128) NULL,
  `created_at`    VARCHAR(32)  NOT NULL,
  `updated_at`    VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_ws_subscription` (`workspace_id`),
  KEY `idx_ws_subscription_plan` (`plan_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

SET @now_iso = CONCAT(DATE_FORMAT(UTC_TIMESTAMP(), '%Y-%m-%dT%H:%i:%s'), '.000Z');

INSERT IGNORE INTO `plans`
  (`id`, `code`, `name`, `seat_limit`, `features`, `price_month`, `status`, `sort`, `created_at`, `updated_at`)
VALUES
  (LEFT(MD5('mdy-plan-legacy'), 24), 'legacy', '存量套餐', NULL,
   '["teams","members","templates","entries","tasks","notifications","analysis","compare","export","audit","banners","api"]',
   0.00, 'active', 10, @now_iso, @now_iso),
  (LEFT(MD5('mdy-plan-free'), 24), 'free', '免费版', 10,
   '["teams","members","templates","entries","tasks","notifications"]',
   0.00, 'active', 20, @now_iso, @now_iso),
  (LEFT(MD5('mdy-plan-pro'), 24), 'pro', '专业版', 50,
   '["teams","members","templates","entries","tasks","notifications","analysis","compare","export","audit","banners"]',
   199.00, 'active', 30, @now_iso, @now_iso),
  (LEFT(MD5('mdy-plan-enterprise'), 24), 'enterprise', '企业版', NULL,
   '["teams","members","templates","entries","tasks","notifications","analysis","compare","export","audit","banners","api"]',
   999.00, 'active', 40, @now_iso, @now_iso);

-- 存量空间回填 legacy：不限制席位、保留全部权益，不破坏现有用户
INSERT INTO `workspace_subscriptions`
  (`id`, `workspace_id`, `plan_code`, `status`, `seat_limit`,
   `started_at`, `expires_at`, `trial_ends_at`, `source`, `note`,
   `created_by`, `created_at`, `updated_at`)
SELECT LEFT(MD5(CONCAT('mdy-ws-sub-', w.id)), 24), w.id, 'legacy', 'active', NULL,
       w.created_at, NULL, NULL, 'offline', '存量空间自动回填',
       NULL, @now_iso, @now_iso
FROM `workspaces` w
LEFT JOIN `workspace_subscriptions` s ON s.workspace_id = w.id
WHERE s.id IS NULL;

-- 部署自检（均应为 1 / 4 / 0）
SELECT 'plans_exists' AS check_name, COUNT(*) AS expected_1
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'plans';

SELECT 'plans_seeded' AS check_name, COUNT(*) AS expected_4
FROM `plans`
WHERE `status` = 'active';

SELECT 'workspaces_without_subscription' AS check_name, COUNT(*) AS expected_0
FROM `workspaces` w
LEFT JOIN `workspace_subscriptions` s ON s.workspace_id = w.id
WHERE s.id IS NULL;
