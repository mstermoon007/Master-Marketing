-- MDY报数 · P11 回滚：删除首页 Banner 配置表
--
-- 影响：仅删除 `home_banners`，不影响业务数据；执行后首页回落到小程序内置兜底内容。
-- 建议：先停服务端再执行，避免公开接口查询已删除的表。

SET NAMES utf8mb4;
USE `jinribao`;

DROP TABLE IF EXISTS `home_banners`;
