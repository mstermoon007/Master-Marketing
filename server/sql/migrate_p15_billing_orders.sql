-- MDY报数 · P15 增量迁移：套餐订单（个人微信收款码 + 人工审核）
--
-- 目标：在没有微信支付商户号的前提下，支持用户先下单、线下用个人收款码转账，
--       再提交微信交易单号，由平台管理员在 Web 后台人工审核；
--       审核通过后自动开通或续期对应工作空间的套餐订阅。
--
-- 前置：P13（plans / workspace_subscriptions 表）。
--
-- 部署（在 server/ 目录）：
--   docker exec -i jinribao-mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
--     < sql/migrate_p15_billing_orders.sql
--
-- 特性：
--   1) CREATE TABLE IF NOT EXISTS，重复执行无副作用；
--   2) 订单状态：pending（待支付）→ reviewing（待审核）→ approved / rejected，
--      超过支付时限的 pending 订单由调度改为 expired；
--   3) 不接官方支付回调与 JSAPI，`channel` 固定 wechat_personal。
--
-- 回滚：migrate_p15_billing_orders_rollback.sql（仅删除订单表）。

SET NAMES utf8mb4;
USE `jinribao`;

CREATE TABLE IF NOT EXISTS `billing_orders` (
  `id`           CHAR(24)      NOT NULL,
  `order_no`     VARCHAR(32)   NOT NULL COMMENT '对外订单号，唯一',
  `workspace_id` CHAR(24)      NOT NULL,
  `plan_code`    VARCHAR(32)   NOT NULL,
  `plan_name`    VARCHAR(64)   NOT NULL,
  `months`       INT           NOT NULL COMMENT '购买月数：1/3/6/12',
  `amount`       DECIMAL(10,2) NOT NULL COMMENT '应付金额（元）',
  `status`       VARCHAR(16)   NOT NULL DEFAULT 'pending'
                 COMMENT 'pending|reviewing|approved|rejected|expired',
  `channel`      VARCHAR(24)   NOT NULL DEFAULT 'wechat_personal'
                 COMMENT '支付渠道，当前仅个人微信收款码',
  `proof_text`   VARCHAR(128)  NULL COMMENT '用户提交的微信交易单号',
  `proof_note`   VARCHAR(255)  NULL COMMENT '用户补充说明',
  `submitted_at` VARCHAR(32)   NULL COMMENT '提交支付凭证时间',
  `reviewed_by`  VARCHAR(128)  NULL COMMENT '审核人 openid',
  `reviewed_at`  VARCHAR(32)   NULL COMMENT '审核时间',
  `review_note`  VARCHAR(255)  NULL COMMENT '审核备注',
  `created_by`   VARCHAR(128)  NOT NULL,
  `created_at`   VARCHAR(32)   NOT NULL,
  `updated_at`   VARCHAR(32)   NOT NULL,
  `expires_at`   VARCHAR(32)   NULL COMMENT '待支付超时时间；超时后自动关闭',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_billing_order_no` (`order_no`),
  KEY `idx_billing_order_ws` (`workspace_id`, `created_at`),
  KEY `idx_billing_order_status` (`status`, `created_at`),
  KEY `idx_billing_order_expire` (`status`, `expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 部署自检（应为 1 / 0）
SELECT 'billing_orders_exists' AS check_name, COUNT(*) AS expected_1
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'billing_orders';

SELECT 'billing_orders_pending' AS check_name, COUNT(*) AS expected_0
FROM `billing_orders`
WHERE `status` = 'pending';
