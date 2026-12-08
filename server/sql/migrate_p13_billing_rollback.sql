-- MDY报数 · P13 回滚：删除套餐与空间订阅表
--
-- 影响：仅删除 `workspace_subscriptions` 与 `plans`，不影响工作空间与业务数据。
-- 建议：先停服务端再执行，避免套餐/席位接口查询已删除的表。

SET NAMES utf8mb4;
USE `jinribao`;

DROP TABLE IF EXISTS `workspace_subscriptions`;
DROP TABLE IF EXISTS `plans`;
