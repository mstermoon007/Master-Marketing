# 3.0.0 发布包与集中部署 runbook

> 状态：**本地发布包已封版，未打 tag、未推送、未构建生产镜像、未部署**。
> 本文只描述发布范围与执行顺序；任何服务器操作都需当次单独授权，未授权前只允许只读核查。

## 1. 版本与边界

| 项 | 值 |
|---|---|
| 应用版本 | `3.0.0`（`server/app/main.py` 的 `APP_VERSION`，`/health` 同源） |
| 工作分支 | `feature/p16-virtual-payment` |
| 封版提交 | 以本次发布包提交为准（记录于台账「变更记录」） |
| 发布标签 | `v3.0.0`（**未创建**，需授权） |
| 生产现状 | `2.0.0`，最后更新 `2026-12-08 22:18:28` |

本发布包包含：P6/P13 时区修复、P10 归档留存加固与心跳增强、P11/P12 Banner 契约与埋点、P13/P14 核对脚本、P16 虚拟支付、文档与台账治理。

## 2. 生产迁移矩阵

| 迁移 | 生产状态 | 6B 动作 | 回滚 |
|---|---|---|---|
| `migrate_p10_log_archive.sql` | 已执行 | 跳过，不重复执行 | 有，默认不执行 |
| `migrate_p10_heartbeat_metrics.sql` | 未执行 | 执行（幂等，列可空/带默认值） | 无脚本，前向修复或手工 `DROP COLUMN` |
| `migrate_p10_log_retention_index.sql` | 未执行 | 批准后低峰执行（`ALGORITHM=INPLACE, LOCK=NONE`） | 有 |
| `migrate_p16_virtual_payment.sql` | 未执行 | 备份后首次执行并自检 | 有，未演练前不执行 |
| `migrate_p11_home_banners.sql` / `migrate_p12_banner_stats.sql` | 已执行（生产表已存在） | 跳过 | 有 |

> 迁移顺序：先 DDL（向后兼容）后镜像，旧代码忽略新增列/表。

## 3. 配置清单

| 配置 | 用途 | 备注 |
|---|---|---|
| `APP_VERSION` | 产物版本 | 镜像内固定为 `3.0.0` |
| `INTERNAL_HEALTH_TOKEN` | `/internal/scheduler/health` 鉴权 | 必须配置，未配置时接口拒绝 |
| `SCHEDULER_TZ` | 调度时区 | `Asia/Shanghai` |
| `SCHEDULER_CRON_TZ_MODE` | 时区回滚开关 | 异常时切 `legacy` |
| `RETENTION_DRY_RUN` | 归档干跑 | 首次部署设 `1`，观察后改 `0` |
| `RETENTION_BATCH_SIZE` | 归档批大小 | 默认 100，范围 1~500 |
| `WX_TMPL_SUBSCRIPTION_EXPIRY` | 到期提醒模板 | 未配置则只落库不发送 |
| `PLATFORM_ADMIN_UIDS` | 平台管理员白名单 | P14 总览与提醒 |
| `SUBSCRIPTION_REMIND_TIME` | 到期提醒时间 | 默认 `10:00`，须与心跳一致 |

## 4. 集中部署顺序（6A–6F，逐项授权）

| 子阶段 | 内容 | 关联文档 |
|---|---|---|
| 6A | 变更单、备份、冻结自动部署、通知窗口 | 本文件 |
| 6B | 按 §2 迁移矩阵执行并自检 | 本文件 |
| 6C | 构建 `3.0.0` 镜像，部署 backend，重建 scheduler，验证镜像含时区修复/P10 作业/心跳增强 | 本文件 |
| 6D | Nginx 最小 diff 增加 `location /marketing/`，备份 → `nginx -t` → 低峰 reload | [`p11-banner-nginx-runbook.md`](p11-banner-nginx-runbook.md) |
| 6E | 部署 Web，后台配置 3 张 HTTPS Banner | [`p11-banner-nginx-runbook.md`](p11-banner-nginx-runbook.md) |
| 6F | 只读验收：P14 配置核对、P11/P12 公网 GET/POST、P10 dry-run 与心跳、P13/P14 提醒时区 | [`p14_readonly_check.py`](../../server/scripts/p14_readonly_check.py)、[`p10-retention-drill.md`](p10-retention-drill.md) |

6G（小程序提审、真机、真实扣款）与 6H（P10 造数演练）各自独立授权，不与 6A–6F 打包。

## 5. 验收口径

1. `/health` 返回 `version=3.0.0`，与镜像 tag 一致。
2. `GET /marketing/home-banners` 返回 `application/json` 且含 `data.banners`；`POST /marketing/banner-events` 返回 JSON；`banner_daily_stats` 当日有数。
3. `scheduler_heartbeats` 中 `p6_daily_remind`、`p6_missing_remind`、`p13_subscription_remind`、`p10_retention` 的 `next_run_at` 符合 `Asia/Shanghai` 预期。
4. `RETENTION_DRY_RUN=1` 观察一次：`archived_count` 与 `source_deleted_count` 符合预期，无 `archive_mismatch` 告警；随后改回 `0`。
5. P14：未来 7 天到期订阅清单与 `subscription_expiry` 通知记录可查，无重复提醒。
6. P16：迁移自检通过，回滚脚本可用但未执行。
7. **P10 关闭口径 A**：完成第 3、4 项即关闭 P10；真实归档等数据自然过期后补 6H，不阻塞关闭。

## 6. 回滚

| 层 | 动作 |
|---|---|
| Nginx | 恢复备份 → `nginx -t` → `systemctl reload nginx` |
| 镜像 | 回滚上一 tag，重建 backend/scheduler |
| 时区 | `SCHEDULER_CRON_TZ_MODE=legacy` 后重启 scheduler |
| P10 索引 | 执行 `migrate_p10_log_retention_index_rollback.sql` |
| P16 | 按 `migrate_p16_virtual_payment_rollback.sql`，未演练前不执行 |
| 数据 | 使用 6A 备份恢复；迁移回滚不回滚业务数据 |

## 7. 发布记录（待填）

| 项 | 值 |
|---|---|
| 授权时间 / 授权人 | 待填 |
| 备份文件与 sha256 | 待填 |
| 6B 迁移结果 | 待填 |
| 6C 镜像 tag / digest | 待填 |
| 6D Nginx 生效时间 | 待填 |
| 6E Web 版本 / Banner 配图 | 待填 |
| 6F 验收结果 | 待填 |
| P10 关闭判定 | 待填 |
