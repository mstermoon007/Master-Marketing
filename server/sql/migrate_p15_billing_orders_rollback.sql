-- MDY报数 · P15 回滚：删除套餐订单表
--
-- 影响：仅删除 `billing_orders`，不会回滚已审核通过并写入的 `workspace_subscriptions`。
-- 建议：先停服务端再执行，避免订单接口查询已删除的表。

SET NAMES utf8mb4;
USE `jinribao`;

DROP TABLE IF EXISTS `billing_orders`;
