-- MDY报数 · P12 回滚：删除首页 Banner 每日统计表
--
-- 影响：仅删除 `banner_daily_stats`，不影响 Banner 配置与业务数据。
-- 建议：先停服务端再执行，避免上报/统计接口查询已删除的表。

SET NAMES utf8mb4;
USE `jinribao`;

DROP TABLE IF EXISTS `banner_daily_stats`;
