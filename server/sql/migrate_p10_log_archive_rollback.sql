-- MDY报数 · P10 回滚：删除审计 / 通知日志归档表
--
-- 影响：仅删除两张归档表；主表 `audit_logs` / `notification_logs` 不受影响。
--       归档表内已迁出的历史记录会丢失，执行前请先备份。

SET NAMES utf8mb4;
USE `jinribao`;

DROP TABLE IF EXISTS `audit_logs_archive`;
DROP TABLE IF EXISTS `notification_logs_archive`;
