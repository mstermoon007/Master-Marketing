-- MDY报数 · MySQL 8 建表脚本
-- 字符集 utf8mb4 / 排序规则 utf8mb4_0900_ai_ci（MySQL 8 默认）
-- 执行：mysql -u root -p < sql/schema.sql

CREATE DATABASE IF NOT EXISTS `jinribao`
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

USE `jinribao`;

-- 工作空间（P4）：组织根节点，一个空间可含多个部门与团队
CREATE TABLE IF NOT EXISTS `workspaces` (
  `id`             CHAR(24)     NOT NULL,
  `workspace_code` VARCHAR(32)  NOT NULL COMMENT '对外稳定编码，迁移时 W+team_id',
  `name`           VARCHAR(128) NOT NULL,
  `owner_uid`      VARCHAR(128) NOT NULL COMMENT 'openid',
  `config`         JSON         NULL COMMENT '{ memberSeeTeamTotal }',
  `created_at`     VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_workspaces_code` (`workspace_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 部门（P4）：树形，服务端限制最多 3 级；parent_key 让根部门的唯一键生效
CREATE TABLE IF NOT EXISTS `departments` (
  `id`           CHAR(24)     NOT NULL,
  `workspace_id` CHAR(24)     NOT NULL,
  `parent_id`    CHAR(24)     NULL,
  `parent_key`   CHAR(24)     GENERATED ALWAYS AS (IFNULL(`parent_id`, '')) STORED NOT NULL,
  `name`         VARCHAR(128) NOT NULL,
  `depth`        TINYINT      NOT NULL DEFAULT 1 COMMENT '1..3',
  `leader_uid`   VARCHAR(128) NULL COMMENT '部门负责人 openid',
  `status`       VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|archived',
  `created_at`   VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_dept_ws_parent_name` (`workspace_id`, `parent_key`, `name`),
  KEY `idx_dept_ws_parent` (`workspace_id`, `parent_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 空间成员（P4）：一人可在多个空间；owner/admin/member/viewer
CREATE TABLE IF NOT EXISTS `workspace_members` (
  `id`           CHAR(24)     NOT NULL,
  `workspace_id` CHAR(24)     NOT NULL,
  `user_id`      VARCHAR(128) NOT NULL COMMENT 'openid',
  `name`         VARCHAR(64)  NOT NULL,
  `role`         VARCHAR(16)  NOT NULL DEFAULT 'member' COMMENT 'owner|admin|member|viewer',
  `status`       VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|disabled',
  `joined_at`    VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_ws_member` (`workspace_id`, `user_id`),
  KEY `idx_ws_member_user` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 团队
CREATE TABLE IF NOT EXISTS `teams` (
  `id`            CHAR(24)     NOT NULL,
  `team_id`       VARCHAR(32)  NOT NULL COMMENT '对外邀请码，如 T4K7QX',
  `workspace_id`  CHAR(24)     NULL COMMENT '所属工作空间（P4）',
  `department_id` CHAR(24)     NULL COMMENT '所属部门（P4）',
  `name`          VARCHAR(128) NOT NULL,
  `owner_uid`     VARCHAR(128) NOT NULL COMMENT 'openid',
  `config`        JSON         NULL COMMENT '{ memberSeeTeamTotal }',
  `created_at`    VARCHAR(32)  NOT NULL COMMENT 'ISO8601 UTC',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_teams_team_id` (`team_id`),
  KEY `idx_teams_workspace` (`workspace_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 成员（一个 openid 在一个团队内唯一；一人可加入多个团队/工作空间）
CREATE TABLE IF NOT EXISTS `members` (
  `id`            CHAR(24)     NOT NULL,
  `team_id`       VARCHAR(32)  NOT NULL,
  `user_id`       VARCHAR(128) NOT NULL COMMENT 'openid',
  `name`          VARCHAR(64)  NOT NULL,
  `role`          VARCHAR(16)  NOT NULL DEFAULT 'member' COMMENT 'owner|manager|member|viewer',
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|disabled',
  `department_id` CHAR(24)     NULL COMMENT '团队内所属部门（P4）',
  `left_at`       VARCHAR(32)  NULL COMMENT '离开时间；非空后可重新加入并复用该行',
  `joined_at`     VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_members_team_user` (`team_id`, `user_id`),
  KEY `idx_members_user` (`user_id`),
  KEY `idx_members_team` (`team_id`, `status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 表单模板（同一 template_id 可有多版本）
CREATE TABLE IF NOT EXISTS `form_templates` (
  `id`             CHAR(24)     NOT NULL,
  `team_id`        VARCHAR(32)  NOT NULL,
  `workspace_id`   CHAR(24)     NULL COMMENT '冗余归属，服务端写入（P4）',
  `template_id`    VARCHAR(64)  NOT NULL,
  `version`        INT          NOT NULL DEFAULT 1,
  `name`           VARCHAR(128) NOT NULL,
  `description`    VARCHAR(512) NULL,
  `entry_mode`     VARCHAR(16)  NOT NULL DEFAULT 'single',
  `status`         VARCHAR(16)  NOT NULL DEFAULT 'draft' COMMENT 'draft|published|archived',
  `fields`         JSON         NULL COMMENT '字段定义数组',
  `scope`          JSON         NULL COMMENT '下发范围 {type,memberIds,roles}',
  `effective_from` VARCHAR(10)  NULL COMMENT 'YYYY-MM-DD',
  `created_by`     VARCHAR(128) NULL,
  `created_at`     VARCHAR(32)  NULL,
  `published_by`   VARCHAR(128) NULL,
  `published_at`   VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_tpl_team_id_ver` (`team_id`, `template_id`, `version`),
  KEY `idx_tpl_team_status` (`team_id`, `status`, `version`),
  KEY `idx_tpl_workspace` (`workspace_id`, `status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 日录入（幂等：同一成员同一天只有一条）
CREATE TABLE IF NOT EXISTS `daily_entries` (
  `id`               CHAR(24)     NOT NULL,
  `team_id`          VARCHAR(32)  NOT NULL,
  `workspace_id`     CHAR(24)     NULL COMMENT '冗余归属，服务端写入（P4）',
  `user_id`          VARCHAR(128) NOT NULL COMMENT 'openid',
  `entry_date`       VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `template_id`      VARCHAR(64)  NULL,
  `template_version` INT          NULL,
  `form_data`        JSON         NULL COMMENT '[{rowId, values}]',
  `status`           VARCHAR(16)  NOT NULL DEFAULT 'draft' COMMENT 'draft|submitted',
  `source`           VARCHAR(32)  NULL,
  `created_at`       VARCHAR(32)  NULL,
  `updated_at`       VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_entry_team_user_date` (`team_id`, `user_id`, `entry_date`),
  KEY `idx_entry_team_date` (`team_id`, `entry_date`),
  KEY `idx_entry_workspace_date` (`workspace_id`, `entry_date`),
  KEY `idx_entry_team_user_date` (`team_id`, `user_id`, `entry_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 填报任务（P2）：任务是被考核的下发单元，scope 为创建时的快照。
CREATE TABLE IF NOT EXISTS `report_tasks` (
  `id`               CHAR(24)     NOT NULL,
  `team_id`          VARCHAR(32)  NOT NULL,
  `workspace_id`     CHAR(24)     NULL COMMENT '冗余归属，服务端写入（P4）',
  `task_key`         VARCHAR(64)  NOT NULL COMMENT '团队内稳定标识',
  `title`            VARCHAR(128) NOT NULL,
  `template_id`      VARCHAR(64)  NOT NULL,
  `template_version` INT          NULL,
  `scope`            JSON         NULL COMMENT '任务下发范围快照 {type,memberIds,roles}',
  `start_date`       VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `end_date`         VARCHAR(10)  NULL COMMENT 'YYYY-MM-DD，空表示长期',
  `due_time`         VARCHAR(8)   NULL COMMENT 'HH:MM，当日截止时间',
  `workdays_only`    TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '1=仅工作日应提交',
  `status`           VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|closed',
  `created_by`       VARCHAR(128) NULL,
  `created_at`       VARCHAR(32)  NOT NULL,
  `closed_at`        VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_task_team_key` (`team_id`, `task_key`),
  KEY `idx_task_team_status` (`team_id`, `status`, `start_date`),
  KEY `idx_task_workspace_status` (`workspace_id`, `status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 分析指标注册表（P3）：metric_code + version 唯一，口径由服务层单点实现
CREATE TABLE IF NOT EXISTS `analysis_metrics` (
  `id`          CHAR(24)     NOT NULL,
  `metric_code` VARCHAR(64)  NOT NULL,
  `version`     INT          NOT NULL DEFAULT 1,
  `name`        VARCHAR(64)  NOT NULL,
  `category`    VARCHAR(32)  NOT NULL DEFAULT 'core',
  `unit`        VARCHAR(16)  NULL,
  `formula`     VARCHAR(255) NULL,
  `description` VARCHAR(512) NULL,
  `status`      VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|inactive',
  `created_at`  VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_metric_code_ver` (`metric_code`, `version`),
  KEY `idx_metric_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 分析规则定义（P3）：阈值放 params，不硬编码
CREATE TABLE IF NOT EXISTS `analysis_rules` (
  `id`             CHAR(24)     NOT NULL,
  `rule_code`      VARCHAR(64)  NOT NULL,
  `version`        INT          NOT NULL DEFAULT 1,
  `name`           VARCHAR(128) NOT NULL,
  `level`          VARCHAR(16)  NOT NULL DEFAULT 'warning' COMMENT 'info|warning|critical',
  `condition_text` VARCHAR(512) NULL,
  `description`    VARCHAR(512) NULL,
  `params`         JSON         NULL COMMENT '{ threshold }',
  `status`         VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|inactive',
  `created_at`     VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_rule_code_ver` (`rule_code`, `version`),
  KEY `idx_rule_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 分析任务（P3）：幂等唯一键见升级文档 §3.4，重复触发不产生第二条结果
CREATE TABLE IF NOT EXISTS `analysis_tasks` (
  `id`             CHAR(24)     NOT NULL,
  `team_id`        VARCHAR(32)  NOT NULL,
  `workspace_id`   CHAR(24)     NULL COMMENT '冗余归属，服务端写入（P8）',
  `analysis_type`  VARCHAR(32)  NOT NULL DEFAULT 'period' COMMENT 'period',
  `period_start`   VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `period_end`     VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `scope`          JSON         NULL COMMENT '本次实际计算范围快照',
  `status`         VARCHAR(16)  NOT NULL DEFAULT 'running' COMMENT 'running|success|failed',
  `metric_version` INT          NOT NULL DEFAULT 1,
  `rule_version`   INT          NOT NULL DEFAULT 1,
  `request_by`     VARCHAR(128) NULL,
  `error_message`  VARCHAR(512) NULL,
  `retry_count`    INT          NOT NULL DEFAULT 0,
  `created_at`     VARCHAR(32)  NOT NULL,
  `started_at`     VARCHAR(32)  NULL,
  `finished_at`    VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_analysis_idem` (`team_id`, `analysis_type`, `period_start`, `period_end`, `rule_version`),
  KEY `idx_analysis_team_time` (`team_id`, `created_at`),
  KEY `idx_analysis_ws_time` (`workspace_id`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 分析结果（P3）：每个任务一条，含快照时间/指标版本/规则版本/执行号，可追溯
CREATE TABLE IF NOT EXISTS `analysis_results` (
  `id`                 CHAR(24)     NOT NULL,
  `task_id`            CHAR(24)     NOT NULL,
  `team_id`            VARCHAR(32)  NOT NULL,
  `analysis_type`      VARCHAR(32)  NOT NULL DEFAULT 'period',
  `period_start`       VARCHAR(10)  NOT NULL,
  `period_end`         VARCHAR(10)  NOT NULL,
  `data_snapshot_time` VARCHAR(32)  NOT NULL,
  `metric_version`     INT          NOT NULL DEFAULT 1,
  `rule_version`       INT          NOT NULL DEFAULT 1,
  `execution_id`       VARCHAR(64)  NOT NULL,
  `summary`            JSON         NULL COMMENT '指标/日报表/质量检查',
  `data_quality`       JSON         NULL COMMENT '缺失/重复/类型/单位',
  `report_text`        MEDIUMTEXT   NULL COMMENT '结构化拼接报告，无模型生成',
  `created_at`         VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_result_task` (`task_id`),
  KEY `idx_result_team_time` (`team_id`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 分析发现/异常明细（P3）：每条可回溯到规则与具体数据行
CREATE TABLE IF NOT EXISTS `analysis_findings` (
  `id`            CHAR(24)     NOT NULL,
  `task_id`       CHAR(24)     NOT NULL,
  `result_id`     CHAR(24)     NULL,
  `rule_code`     VARCHAR(64)  NOT NULL,
  `rule_version`  INT          NOT NULL DEFAULT 1,
  `level`         VARCHAR(16)  NOT NULL DEFAULT 'info',
  `finding_code`  VARCHAR(128) NOT NULL,
  `title`         VARCHAR(255) NOT NULL,
  `detail`        JSON         NULL,
  `data_refs`     JSON         NULL,
  `created_at`    VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_finding_task_code` (`task_id`, `finding_code`),
  KEY `idx_finding_task` (`task_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 横向对比（B1）：一次多团队对比的范围与结果快照，幂等键见 uk_compare_idem
CREATE TABLE IF NOT EXISTS `analysis_comparisons` (
  `id`                 CHAR(24)     NOT NULL,
  `workspace_id`       CHAR(24)     NOT NULL,
  `department_id`      CHAR(24)     NULL COMMENT '按部门筛选时的部门 id',
  `scope_hash`         VARCHAR(64)  NOT NULL COMMENT 'sha256(workspace|department|排序后的 team_ids)',
  `team_ids`           JSON         NULL COMMENT '本次实际对比的团队 id（排序后）',
  `period_start`       VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `period_end`         VARCHAR(10)  NOT NULL COMMENT 'YYYY-MM-DD',
  `metric_version`     INT          NOT NULL DEFAULT 1,
  `rule_version`       INT          NOT NULL DEFAULT 1,
  `status`             VARCHAR(16)  NOT NULL DEFAULT 'running' COMMENT 'running|success|partial|failed',
  `summary`            JSON         NULL COMMENT '汇总与逐团队指标快照',
  `data_snapshot_time` VARCHAR(32)  NULL,
  `execution_id`       VARCHAR(64)  NULL,
  `request_by`         VARCHAR(128) NULL,
  `error_message`      VARCHAR(512) NULL,
  `created_at`         VARCHAR(32)  NOT NULL,
  `finished_at`        VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_compare_idem` (`workspace_id`, `scope_hash`, `period_start`, `period_end`, `rule_version`),
  KEY `idx_compare_ws_time` (`workspace_id`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 审计日志（P4：空间级审计无 team_id）
CREATE TABLE IF NOT EXISTS `audit_logs` (
  `id`           CHAR(24)     NOT NULL,
  `team_id`      VARCHAR(32)  NULL,
  `workspace_id` CHAR(24)     NULL,
  `actor`        VARCHAR(128) NOT NULL COMMENT 'openid',
  `action`       VARCHAR(64)  NOT NULL,
  `target_type`  VARCHAR(64)  NULL,
  `target_id`    VARCHAR(128) NULL,
  `detail`       JSON         NULL,
  `created_at`   VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_audit_team_time` (`team_id`, `created_at`),
  KEY `idx_audit_workspace_time` (`workspace_id`, `created_at`),
  KEY `idx_audit_logs_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Web 扫码登录票据（P5）：一次性、5 分钟过期，轮询成功即消费
CREATE TABLE IF NOT EXISTS `web_login_tickets` (
  `id`            CHAR(24)     NOT NULL,
  `ticket`        CHAR(32)     NOT NULL COMMENT '32 位 hex 随机票据',
  `user_id`       VARCHAR(128) NULL COMMENT '确认登录的 openid',
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'pending' COMMENT 'pending|confirmed|consumed|expired',
  `workspace_ids` JSON         NULL COMMENT '确认时可管理的空间 id 快照',
  `client_ip`     VARCHAR(64)  NULL,
  `created_at`    VARCHAR(32)  NOT NULL,
  `expires_at`    VARCHAR(32)  NOT NULL,
  `confirmed_at`  VARCHAR(32)  NULL,
  `consumed_at`   VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_web_ticket` (`ticket`),
  KEY `idx_web_ticket_status` (`status`, `expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 订阅设置（P6）：用户在某空间内对五类通知的开关（授权结果由小程序显式上报）
CREATE TABLE IF NOT EXISTS `notification_settings` (
  `id`           CHAR(24)     NOT NULL,
  `workspace_id` CHAR(24)     NOT NULL DEFAULT '' COMMENT '所属工作空间；空串兼容未归属旧数据',
  `user_id`      VARCHAR(128) NOT NULL COMMENT 'openid',
  `notify_type`  VARCHAR(32)  NOT NULL COMMENT 'daily_remind|due_remind|missing_remind|anomaly_alert',
  `enabled`      TINYINT(1)   NOT NULL DEFAULT 1,
  `updated_at`   VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_notification_setting` (`workspace_id`, `user_id`, `notify_type`),
  KEY `idx_notification_setting_user` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 通知投递记录（P6）：幂等键用于去重，未配置模板时记 skipped 而不调微信
CREATE TABLE IF NOT EXISTS `notification_logs` (
  `id`            CHAR(24)     NOT NULL,
  `workspace_id`  CHAR(24)     NULL,
  `team_id`       VARCHAR(32)  NULL,
  `scope_key`     VARCHAR(64)  NOT NULL DEFAULT '' COMMENT '去重作用域：团队 id 优先，其次空间 id',
  `user_id`       VARCHAR(128) NOT NULL COMMENT '接收人 openid',
  `notify_type`   VARCHAR(32)  NOT NULL,
  `period_key`    VARCHAR(64)  NOT NULL COMMENT '去重周期，如 daily:2026-11-18',
  `template_id`   VARCHAR(64)  NULL,
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'pending' COMMENT 'pending|sent|skipped|failed',
  `error_message` VARCHAR(512) NULL,
  `payload`       JSON         NULL COMMENT '模板数据与上下文快照',
  `created_at`    VARCHAR(32)  NOT NULL,
  `sent_at`       VARCHAR(32)  NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_notify_dedupe` (`user_id`, `notify_type`, `scope_key`, `period_key`),
  KEY `idx_notify_ws_time` (`workspace_id`, `created_at`),
  KEY `idx_notify_team_time` (`team_id`, `created_at`),
  KEY `idx_notification_logs_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 审计日志归档：调度作业把超过保留期的 audit_logs 迁入本表（主键与源表一致，可重跑）
CREATE TABLE IF NOT EXISTS `audit_logs_archive` (
  `id`           CHAR(24)     NOT NULL,
  `team_id`      VARCHAR(32)  NULL,
  `workspace_id` CHAR(24)     NULL,
  `actor`        VARCHAR(128) NOT NULL COMMENT 'openid',
  `action`       VARCHAR(64)  NOT NULL,
  `target_type`  VARCHAR(64)  NULL,
  `target_id`    VARCHAR(128) NULL,
  `detail`       JSON         NULL,
  `created_at`   VARCHAR(32)  NOT NULL,
  `archived_at`  VARCHAR(32)  NOT NULL COMMENT '迁入归档表的时间',
  PRIMARY KEY (`id`),
  KEY `idx_audit_archive_time` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 通知日志归档：不做去重唯一键，避免不同周期记录被 INSERT IGNORE 吞掉
CREATE TABLE IF NOT EXISTS `notification_logs_archive` (
  `id`            CHAR(24)     NOT NULL,
  `workspace_id`  CHAR(24)     NULL,
  `team_id`       VARCHAR(32)  NULL,
  `scope_key`     VARCHAR(64)  NOT NULL DEFAULT '',
  `user_id`       VARCHAR(128) NOT NULL COMMENT 'openid',
  `notify_type`   VARCHAR(32)  NOT NULL,
  `period_key`    VARCHAR(64)  NOT NULL,
  `template_id`   VARCHAR(64)  NULL,
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'pending',
  `error_message` VARCHAR(512) NULL,
  `payload`       JSON         NULL,
  `created_at`    VARCHAR(32)  NOT NULL,
  `sent_at`       VARCHAR(32)  NULL,
  `archived_at`   VARCHAR(32)  NOT NULL COMMENT '迁入归档表的时间',
  PRIMARY KEY (`id`),
  KEY `idx_notify_archive_time` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 调度心跳（P6）：独立 scheduler 容器每 60s 刷新一次，Web 端据此判断调度是否存活
CREATE TABLE IF NOT EXISTS `scheduler_heartbeats` (
  `id`          CHAR(24)     NOT NULL,
  `job_id`      VARCHAR(64)  NOT NULL COMMENT '作业标识，如 p6_daily_remind',
  `job_name`    VARCHAR(128) NOT NULL,
  `next_run_at` VARCHAR(32)  NULL COMMENT '下次执行时间（ISO8601）',
  `last_run_at` VARCHAR(32)  NULL COMMENT '最近一次执行完成时间',
  `expected_run_at` VARCHAR(32) NULL COMMENT '本次执行预期时间（cron 上次触发点）',
  `tz`          VARCHAR(64)  NULL COMMENT '作业时区，如 Asia/Shanghai',
  `duration_ms` INT UNSIGNED NULL COMMENT '最近一次执行耗时（毫秒）',
  `archived_count` INT UNSIGNED NULL COMMENT 'P10 最近一次归档新增数',
  `source_deleted_count` INT UNSIGNED NULL COMMENT 'P10 最近一次源表删除数',
  `consecutive_failures` TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '连续失败次数',
  `zero_archive_days` INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'P10 连续零归档天数',
  `last_status` VARCHAR(16)  NOT NULL DEFAULT 'ok' COMMENT 'ok|failed',
  `last_error`  VARCHAR(512) NULL,
  `updated_at`  VARCHAR(32)  NOT NULL COMMENT '心跳刷新时间；超过阈值视为调度未运行',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_scheduler_job` (`job_id`),
  KEY `idx_scheduler_updated` (`updated_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 首页 Banner（P11）：固定 3 个位置，用于广告或项目推介；公开接口只读启用中的配置
CREATE TABLE IF NOT EXISTS `home_banners` (
  `id`          CHAR(24)     NOT NULL,
  `slot`        TINYINT      NOT NULL COMMENT '固定位置 1..3',
  `title`       VARCHAR(64)  NOT NULL,
  `description` VARCHAR(255) NULL,
  `image_url`   VARCHAR(512) NULL COMMENT 'HTTPS 图片地址；为空时前端用渐变兜底卡',
  `link_type`   VARCHAR(16)  NOT NULL DEFAULT 'none' COMMENT 'none|page',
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

-- 首页 Banner 每日统计（P12）：曝光/点击按「Banner + 业务日期」累加，不存任何用户标识
CREATE TABLE IF NOT EXISTS `banner_daily_stats` (
  `id`          CHAR(24)    NOT NULL,
  `banner_id`   CHAR(24)    NOT NULL,
  `stat_date`   CHAR(10)    NOT NULL COMMENT '业务日期 YYYY-MM-DD（东八区）',
  `impressions` INT         NOT NULL DEFAULT 0 COMMENT '曝光次数',
  `clicks`      INT         NOT NULL DEFAULT 0 COMMENT '点击次数',
  `created_at`  VARCHAR(32) NOT NULL,
  `updated_at`  VARCHAR(32) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_banner_stat_date` (`banner_id`, `stat_date`),
  KEY `idx_banner_stat_date` (`stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 套餐目录（P13）：code 唯一；seat_limit 为空表示不限席位
CREATE TABLE IF NOT EXISTS `plans` (
  `id`          CHAR(24)      NOT NULL,
  `code`        VARCHAR(32)   NOT NULL COMMENT '套餐编码，如 legacy/free/pro/enterprise',
  `name`        VARCHAR(64)   NOT NULL,
  `seat_limit`  INT           NULL COMMENT '默认席位上限；NULL 表示不限',
  `features`    JSON          NULL COMMENT '权益编码数组',
  `price_month` DECIMAL(10,2) NOT NULL DEFAULT 0.00 COMMENT '月费（元），服务端严格换算为整数分',
  `status`      VARCHAR(16)   NOT NULL DEFAULT 'active' COMMENT 'active|inactive',
  `sort`        INT           NOT NULL DEFAULT 0,
  `created_at`  VARCHAR(32)   NOT NULL,
  `updated_at`  VARCHAR(32)   NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_plans_code` (`code`),
  KEY `idx_plans_status_sort` (`status`, `sort`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 空间订阅（P13）：一个工作空间一条；无记录时服务层回退 free
CREATE TABLE IF NOT EXISTS `workspace_subscriptions` (
  `id`            CHAR(24)     NOT NULL,
  `workspace_id`  CHAR(24)     NOT NULL,
  `plan_code`     VARCHAR(32)  NOT NULL,
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'active' COMMENT 'active|trial|expired|suspended',
  `seat_limit`    INT          NULL COMMENT '覆盖套餐默认席位上限；NULL 表示沿用套餐',
  `started_at`    VARCHAR(32)  NOT NULL,
  `expires_at`    VARCHAR(32)  NULL COMMENT 'ISO8601 UTC，空表示长期有效',
  `trial_ends_at` VARCHAR(32)  NULL COMMENT '试用状态结束时间',
  `source`        VARCHAR(16)  NOT NULL DEFAULT 'manual' COMMENT 'offline|manual|trial|wechat_virtual',
  `note`          VARCHAR(255) NULL,
  `created_by`    VARCHAR(128) NULL,
  `created_at`    VARCHAR(32)  NOT NULL,
  `updated_at`    VARCHAR(32)  NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_ws_subscription` (`workspace_id`),
  KEY `idx_ws_subscription_plan` (`plan_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 虚拟支付订单（P16）：整数分；平台状态驱动，不在本地按超时强关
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

-- 首次虚拟支付发货前的订阅快照；每个空间只写一次，退款据此重放
CREATE TABLE IF NOT EXISTS `billing_subscription_baselines` (
  `id`           CHAR(24)    NOT NULL,
  `workspace_id` CHAR(24)    NOT NULL,
  `snapshot`     JSON        NULL COMMENT '首次发货前订阅快照；NULL 表示当时无订阅',
  `created_at`   VARCHAR(32) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_billing_baseline_ws` (`workspace_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
