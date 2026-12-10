-- MDY报数 · P16 回滚：删除虚拟支付订单及首次订阅基线
-- 会丢失支付核对与退款重放依据；仅允许在完整备份后、停止服务端时执行。
-- 已开通订阅不会被此脚本自动回滚。

SET NAMES utf8mb4;
USE `jinribao`;

DROP TABLE IF EXISTS `billing_subscription_baselines`;
DROP TABLE IF EXISTS `billing_orders`;
