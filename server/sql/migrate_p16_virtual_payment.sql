-- MDY报数 · P16 增量迁移：微信小程序虚拟支付订单与订阅基线
-- 前置：P13（plans / workspace_subscriptions）。
-- 重复执行安全；仅用于全新的虚拟支付订单结构，不兼容其他历史订单结构。

SET NAMES utf8mb4;
USE `jinribao`;

CREATE TABLE IF NOT EXISTS `billing_orders` (
  `id`                   CHAR(24)      NOT NULL,
  `order_no`             VARCHAR(32)   NOT NULL COMMENT '业务订单号 outTradeNo',
  `workspace_id`         CHAR(24)      NOT NULL,
  `plan_code`            VARCHAR(32)   NOT NULL,
  `plan_name`            VARCHAR(64)   NOT NULL,
  `product_id`           VARCHAR(64)   NOT NULL COMMENT '微信已发布月付道具 ID',
  `months`               INT           NOT NULL COMMENT '购买月数：1/3/6/12',
  `unit_price_fen`       INT UNSIGNED  NOT NULL COMMENT '月付道具单价（分）',
  `total_amount_fen`     INT UNSIGNED  NOT NULL COMMENT '订单总价（分）',
  `paid_amount_fen`      INT UNSIGNED  NULL COMMENT '平台实付（分）',
  `refund_amount_fen`    INT UNSIGNED  NULL COMMENT '平台退款（分）',
  `status`               VARCHAR(16)   NOT NULL DEFAULT 'pending'
                         COMMENT 'pending|delivered|refunded|closed',
  `attach`               VARCHAR(128)  NOT NULL COMMENT '下单透传数据',
  `env`                  TINYINT       NOT NULL DEFAULT 0 COMMENT '0 现网；生产不接受沙箱',
  `provider_status`      INT           NULL COMMENT '微信 query_order 原始状态',
  `order_type`           INT           NULL COMMENT '0 普通支付/1 退款/7 Apple 支付/8 Apple 退款',
  `wx_order_id`          VARCHAR(64)   NULL COMMENT '微信内部单号',
  `channel_order_id`     VARCHAR(64)   NULL COMMENT '支付渠道商户单号',
  `wxpay_order_id`       VARCHAR(64)   NULL COMMENT '微信支付交易单号',
  `paid_at`              VARCHAR(32)   NULL,
  `delivered_at`         VARCHAR(32)   NULL COMMENT '本地权益发货时间',
  `refunded_at`          VARCHAR(32)   NULL,
  `closed_at`            VARCHAR(32)   NULL,
  `last_query_at`        VARCHAR(32)   NULL,
  `next_query_at`        VARCHAR(32)   NULL COMMENT '下次查单时间，不做本地超时关闭',
  `provider_notified_at` VARCHAR(32)   NULL COMMENT 'notify_provide_goods 成功时间',
  `refund_processing_at` VARCHAR(32)   NULL,
  `refund_exception`     VARCHAR(255)  NULL COMMENT '部分退款或金额异常，保留权益待核对',
  `sync_error`           VARCHAR(255)  NULL COMMENT '最近一次安全化查单错误',
  `created_by`           VARCHAR(128)  NOT NULL COMMENT '下单用户 openid',
  `created_at`           VARCHAR(32)   NOT NULL,
  `updated_at`           VARCHAR(32)   NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_billing_order_no` (`order_no`),
  UNIQUE KEY `uk_billing_wx_order` (`wx_order_id`),
  KEY `idx_billing_order_ws` (`workspace_id`, `created_at`),
  KEY `idx_billing_order_query` (`status`, `next_query_at`),
  KEY `idx_billing_order_replay` (`workspace_id`, `status`, `paid_at`, `order_no`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `billing_subscription_baselines` (
  `id`           CHAR(24)  NOT NULL,
  `workspace_id` CHAR(24)  NOT NULL,
  `snapshot`     JSON      NULL COMMENT '首次发货前订阅快照；NULL 表示当时无订阅',
  `created_at`   VARCHAR(32) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_billing_baseline_ws` (`workspace_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

SELECT 'p16_tables' AS check_name, COUNT(*) AS expected_2
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('billing_orders', 'billing_subscription_baselines');

SELECT 'invalid_order_statuses' AS check_name, COUNT(*) AS expected_0
FROM `billing_orders`
WHERE `status` NOT IN ('pending', 'delivered', 'refunded', 'closed');
