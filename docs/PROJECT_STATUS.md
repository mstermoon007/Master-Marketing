# MDY报数 · 项目状态与遗留台账

> 版本：1.0｜更新日期：2026-12-10
> 本文只记录项目状态、挂起项、技术债、遗留决策与未完成开发；技术契约、接口与数据表以 [`DEVELOPMENT.md`](DEVELOPMENT.md) 为准。
> 维护规则：每批次完成后同步更新本文；生产状态只记录已完成的只读核查或经明确授权的操作，未授权事项一律标注为待授权。

## 1. 当前基线

| 项 | 值 |
|---|---|
| 代码分支 | `feature/p16-virtual-payment` |
| 本地 HEAD | `fe837db`（`fix(banner): 收敛跳转类型为 none/page 并固化公开响应契约`） |
| 应用版本 | `3.0.0`（`server/app/main.py` 的 `APP_VERSION`，`/health` 同源） |
| 动作 / 页面 / 数据表 | 68 个 action / 18 个小程序页面 / 本地 schema 27 张表；生产当前 25 张（P16 两张表未部署） |
| 本地验证 | 服务端 `336 passed`（非 MySQL）+ `14` 项真实 MySQL 集成测试（未设 `TEST_MYSQL_URL` 时跳过）；Web `6 个测试文件 / 35 项`；`ruff` + `mypy` 通过；`bash server/finish.sh` 8/8 通过 |
| 生产版本 | `2.0.0`；据 2026-12-10 只读核查，最后更新时间 `2026-12-08 22:18:28`；P10 归档表与调度作业已上线 |
| 生产变更 | 本轮仅执行只读核查与数据库备份，未执行迁移、部署、推送、提审、Nginx 修改或真实扣款 |

### 1.1 P10 生产核查（2026-12-10）

| 检查项 | 结果 | 判定 |
|---|---|---|
| 归档表存在数 | `audit_logs_archive` + `notification_logs_archive` = `2` | 通过 |
| scheduler 镜像 | `jinribao-backend:latest`，`sha256:5db5a1c9…`，构建于 `2026-12-08T14:18:26Z`；镜像内作业含 `p10_retention` | 通过 |
| scheduler 容器 | 启动于 `2026-12-08T14:18:28Z`，与镜像构建时间一致；`SCHEDULER_ENABLED=1`，留存变量已透传 | 通过 |
| P6 就绪 | `notification_settings` / `notification_logs` / `scheduler_heartbeats` = `3` | 通过 |
| P7 就绪 | `scope_key` 列 = `1`；`uk_notify_dedupe` 含 `scope_key` = `1`；`backfill_pending_rows` = `0` | 通过 |
| P10 心跳 | `p10_retention` 最近一次 `2026-12-09T19:30:00Z`（即 2026-12-10 03:30 +08）状态 `ok`；下次 `2026-12-11T03:30:00+08:00` | 通过 |
| 首次归档结果 | `audit_logs` 7 行 / 归档 0 行；`notification_logs` 59 行 / 归档 0 行；180 天前过期行均为 `0` | 通过（当前无过期数据，尚未发生真实迁移） |
| P16 表 | `billing_orders` / `billing_subscription_baselines` = `0` | 符合预期（P16 未部署） |
| 数据库备份 | `/opt/jinribao/backups/jinribao_pre_p10_verify_20261210_175257.sql.gz`，16K，权限 600，`gzip -t` 通过，25 张表，sha256 `130880851518a63f6eaeea97a853a01b920dd1fed916b67f8e60f0116c09be90` | 完成 |

## 2. 阶段状态

| 编号 | 主题 | 状态 |
|---|---|---|
| P0 | 系统审计与基线 | 已交付（历史） |
| P1 | 填报体验升级 | 已交付 |
| P2 | 模板字段规范与填报任务 | 已交付 |
| P3 | 确定性分析引擎 | 已交付 |
| P4 | 组织与多工作空间 | 已交付 |
| P5 | Web 管理后台 | 已交付 |
| P6 | 消息通知与调度 | 已交付 |
| P7 | 通知去重按租户隔离 | 已交付 |
| P8 | 分析任务空间归属 | 已交付 |
| P9 | 分析横向对比 | 已交付 |
| P10 | 审计 / 通知日志归档与留存清理 | 已上线并核查：归档表 2、P10 作业在镜像与运行进程中、心跳成功；白名单决策已固化（仅原生 SQL 访问 + 契约测试）；心跳增强与内网健康接口代码完成，生产迁移待发布；索引迁移与代码加固（删除前 id 全覆盖校验、统计用实际归档数、新增 `RETENTION_DRY_RUN`、`RETENTION_BATCH_SIZE` 夹到 1～500、修 `archive_mismatch` 幂等恢复误报）已完成并通过单测；真实 MySQL 端到端与结构漂移回归测试已完成（14 项集成测试通过，CI 已传 `TEST_MYSQL_URL` 必跑不跳过）；演练脚本与生产演练文档已完成并在一次性库实跑验证通过；部署与生产端演练作为债务挂起，待授权后执行；关闭口径 A 已定：部署 + `RETENTION_DRY_RUN=1` 观察 + 心跳/告警正常即关闭 P10，真实归档等数据自然过期后补 6H（不阻塞关闭） |
| P11 | 首页 3 图 Banner 配置 | **开发收口完成**：文档/契约/测试一致，`link_type` 收敛为 `none/page`，响应体固化为 `data.banners`；生产表已存在，公网 Nginx `/marketing/` 反代待授权，生产验收未做 |
| P12 | Banner Web 管理与曝光/点击统计 | **开发收口完成**：接口契约与埋点逻辑已核对，Web 统计页空态已具备（「所选区间暂无数据」）；生产表已存在，公网 Nginx `/marketing/` 反代待授权，统计验收未做 |
| P13 | 套餐与席位基础设施 | 已上线 |
| P14 | 平台套餐/订阅只读总览与到期提醒 | 代码已完成；只读核查脚本已备（[`p14_readonly_check.py`](../server/scripts/p14_readonly_check.py)，仅 SELECT）；生产核查待授权执行 |
| P15 | 个人微信收款码与人工审核 | **已停止**，由 P16 替代，不得恢复旧方案 |
| P16 | 微信小程序虚拟支付（Android + iOS Apple IAP） | 代码已完成；3.0.0 发布包已封版（[`release-3.0.0.md`](release/release-3.0.0.md)）；生产迁移、部署、远端推送、提审与真实扣款分别待授权 |
| G0 | 去重隔离与订阅授权 | 已交付 |
| G1 | 工程护栏（action 元数据 / 模板单一来源 / DB 集成 / 租户字段） | 已交付 |
| G2 | 质量加固（静态检查 / 前端测试 / 安全 / 细节治理 / 启动竞态） | 已交付 |

## 3. 挂起与待授权

| 事项 | 当前状态 | 前置条件 | 授权要求 |
|---|---|---|---|
| P10 部署（backend / scheduler 重建，含心跳增强迁移） | **债务挂起**：代码、迁移、单测已完成；生产未执行 | 备份可恢复、DDL 评审、`INTERNAL_HEALTH_TOKEN` 配置、提升 `APP_VERSION` | 单独授权 |
| P10 源日志表 `created_at` 索引迁移（生产执行） | **债务挂起**：迁移与回滚就绪，`schema.sql` 与集成测试（含 EXPLAIN 走索引断言）已同步；生产未执行 | 备份、低峰窗口、先 EXPLAIN 确认 `WHERE created_at < ? ORDER BY created_at LIMIT N` 走索引；`ALGORITHM=INPLACE, LOCK=NONE` 在线执行 | 单独授权 |
| P10 生产端归档演练（dry-run → 小批量实跑 → 对账） | **关闭口径 A（已定）**：生产部署 + dry-run 观察 + 心跳/告警正常即关闭 P10；真实归档等数据自然过期后再补 6H，不阻塞关闭 | 6C 部署后开启一次 `RETENTION_DRY_RUN=1` 观察并核对心跳；真实对账按 [`release/p10-retention-drill.md`](release/p10-retention-drill.md) 择期执行 | 单独授权 |
| P11/P12 公网 Banner 接口 | **债务挂起**：仓库 `nginx-full.conf` 已含 `location /marketing/`，本地契约已收口；生产仍被 SPA 接管（只读探测返回 `text/html`） | 按 [`release/p11-banner-nginx-runbook.md`](release/p11-banner-nginx-runbook.md) 做最小片段变更、备份、`nginx -t`、低峰 reload | 单独授权 |
| P14 生产状态核查 | 未完成只读核查 | 只读访问生产库与服务 | 只读核查无需写入授权 |
| P16 生产迁移 | 未执行 | 备份可恢复、`p16_tables=2`、`invalid_order_statuses=0` 自检方案确认 | 单独授权 |
| P16 服务端 / scheduler / Web / Nginx 部署 | 未执行 | 支付配置、回滚产物、健康检查方案就绪 | 单独授权 |
| P16 远端推送 | 未执行 | 本地提交与发布说明确认 | 单独授权 |
| P16 小程序上传与提审 | 未执行 | 开发者工具预览编译通过、真机验收通过 | 单独授权 |
| P16 Android / iOS 真实扣款 | 未执行 | 每类场景的测试账号、金额与回滚方案 | 每个场景单独授权 |

> 服务器更新门禁：未获得当次明确的“推送到服务器”指令前，生产端只允许只读核查，禁止写入、迁移、部署、重启或 reload。

### 3.1 生产迁移矩阵（集中部署 6B 用）

| 迁移 | 生产状态 | 6B 动作 | 回滚 |
|---|---|---|---|
| `migrate_p10_log_archive.sql` | 已执行（归档表 2 张存在） | **跳过，不重复执行** | 有回滚脚本（默认不执行） |
| `migrate_p10_heartbeat_metrics.sql` | **未执行** | 执行（幂等；列均可空或带默认值，先 DDL 后镜像安全） | **无回滚脚本**，回滚以前向修复为主 |
| `migrate_p10_log_retention_index.sql` | **未执行** | 经批准后在低峰执行（`ALGORITHM=INPLACE, LOCK=NONE`） | 有回滚脚本 |
| `migrate_p16_virtual_payment.sql` | 未执行 | 备份后首次执行并跑自检 | 有回滚脚本，未演练前不执行 |

## 4. 未完成开发与验收

| 项 | 现状 | 完成标准 |
|---|---|---|
| P16 微信开发者工具预览编译 | 被“服务端口未开启”阻塞，未上传、未提审 | 开发者工具开启服务端口后编译通过，或人工在 IDE 编译通过 |
| P16 真机验收 | 未执行；历史真机结果不作为本版证据 | Android / iOS 按 [`release/p16-virtual-payment-checklist.md`](release/p16-virtual-payment-checklist.md) 逐项通过 |
| P16 真实支付 | 未执行 | 1/3/6/12 月购买、取消、失败、发货、续期、退款分别有订单号与结果记录 |
| T21 通知设置与记录真机回归 | 待执行 | 按 [`DEVELOPMENT.md` §16](DEVELOPMENT.md#16-真机联调清单) T21 通过 |
| P10 归档清理生产验证 | **关闭口径 A**：6C 部署后完成 dry-run 观察与心跳核对即关闭；真实对账等数据自然过期后补 | `RETENTION_DRY_RUN=1` 观察无异常、`archived_count/source_deleted_count` 与预测一致、无 `archive_mismatch` 告警 |
| P11/P12 公网验收 | **未执行**（依赖 Nginx 授权） | 公网 `GET /marketing/home-banners` 返回 `application/json` + `data.banners`；`POST /marketing/banner-events` 返回 JSON；后台配 3 张 HTTPS 图；`banner_daily_stats` 有曝光/点击数据；按 runbook §6 归档 |
| P14 到期提醒生产验证 | 未执行 | `WX_TMPL_SUBSCRIPTION_EXPIRY`、`PLATFORM_ADMIN_UIDS`、`SUBSCRIPTION_REMIND_TIME` 核对完成，提醒按空间与截止日期去重 |

## 5. 技术债与风险

| 项 | 影响 | 当前处理 |
|---|---|---|
| `refreshToken` 客户端封装未接入自动续期 | Web 端 12 小时令牌到期后需重新扫码 | 保留待产品决定；服务端 `/auth/web/refresh` 已可用 |
| 死样式静态判定未启用 | WXML 动态 class 无法静态判定，可能残留无用样式 | 保留人工确认；检查器只做可稳定判定项 |
| 真实 MySQL 集成测试默认跳过 | 未设置 `TEST_MYSQL_URL` 时 14 项集成测试不执行 | 部署或迁移前显式指向一次性库 `jinribao_it`；CI 已传该变量必跑 |
| **P6/P13 cron 任务时区错误** | `DAILY_REMIND_TIME=09:00`、`MISSING_REMIND_TIME=20:00`、`SUBSCRIPTION_REMIND_TIME=10:00` 实际按容器 UTC 执行，分别落到北京时间 17:00、次日 04:00、18:00 | **代码已修复**：统一 `register_cron_job` 显式传 `SCHEDULER_TZ`；生产仍运行旧镜像，待下一次发布验证 |
| 调度告警未主动推送 | 6 类告警目前只在 `/internal/scheduler/health` 返回，需轮询才能发现 | 如需主动告警，接现有 `WX_TMPL_ANOMALY_ALERT` 或外部监控，单独批次 |
| P16 发布说明仍为草稿 | 易被误读为已发布 | 发布记录只按实际授权与实跑结果填写 |
| 本地 `3.0.0` / 生产 `2.0.0` | 生产部署前 `/health` 仍报旧版本；部署后需核对版本与镜像 tag 一致 | 集中部署（6C）后核对 `/health` 返回 `3.0.0` |
| `migrate_p10_heartbeat_metrics.sql` 无回滚脚本 | 迁移失败时只能前向修复或手工 `DROP COLUMN` | 已登记；执行前备份，必要时补回滚 DDL |
| 历史文档数字过期 | 误把旧 action / 测试数字当现状 | 历史文档已归档到 [`archive/`](archive/README.md)，现行数字以本文与开发文档为准 |

**本轮已关闭的债务**

- P10 生产迁移与 scheduler 重建已核实完成：归档表 2 张、镜像与运行进程均含 `p10_retention`、心跳成功；剩余为真实过期数据演练与代码层加固。
- P10 归档表白名单决策已固化：采用「仅原生 SQL 访问」，不纳入 `db.JSON_COLUMNS` / `db._ALLOWED_TABLES`；新增契约测试 `test_archive_tables_excluded_from_json_whitelist`，决策写入 `DEVELOPMENT.md`。
- P10 源日志表独立 `created_at` 索引：新增幂等迁移 `migrate_p10_log_retention_index.sql`（`ALGORITHM=INPLACE, LOCK=NONE`，先查 `information_schema.STATISTICS` 判存在）与回滚 `migrate_p10_log_retention_index_rollback.sql`；`schema.sql` 两张源表同步加索引；集成测试断言索引存在且 `EXPLAIN` 走 `idx_*_created_at`；生产执行待单独授权（低峰、先 EXPLAIN 确认）。
- P10 代码加固完成：删除前校验归档表已存在全部选中 id（防 `INSERT IGNORE` 吞结构漂移错误导致未归档却删除），不一致即抛错中止且不提交；统计值用 INSERT IGNORE 实际受影响行数（幂等恢复时 `archived=0` 仍删除源表残留）；新增 `RETENTION_DRY_RUN=1` 只统计不写不删；`RETENTION_BATCH_SIZE` 夹到 `1～500` 与 `PAY_QUERY_BATCH_SIZE` 对齐；`archive_mismatch` 告警改为仅 `archived > deleted` 触发，消除幂等恢复误报。配套失败反例（结构漂移不删源表）与回归单测共 5 项，`mypy` / `ruff` 通过。
- P10 演练脚本与生产演练文档已完成：新增 `server/scripts/p10_retention_drill.py`（seed/observe/run/verify/cleanup，复用生产同一段 `retention` 代码，强校验拒绝生产库，`run` 默认 DRY-RUN、需 `--apply` 才真写删）与 `docs/release/p10-retention-drill.md`（授权边界、影子库演练、生产首次启用步骤、验收口径、异常与回滚）；已在一次性库 `jinribao_drill` 实跑验证 seed→observe→run(小批量 apply)→verify(PASS)→cleanup 全链路通过；生产首次实跑与索引迁移生产执行仍待授权窗口，未执行任何生产写入/部署。
- P15 失效计划已删除；P15 仅在阶段表中标注为已停止，不再作为现行方案出现。
- 历史计划已从 `.trae/documents/` 归档到 `docs/archive/`，不再与现行文档混放。
- `README`、`DEVELOPMENT`、`CODEBUDDY`、`server/README` 的 action 数量、测试数量、阶段范围、端点清单已统一。
- 旧 Nginx 配置 `nginx.conf` / `nginx-http-only.conf` 已删除，生产统一使用 `server/deploy/nginx-full.conf`。

## 6. 遗留决策

| 决策项 | 结论 | 说明 |
|---|---|---|
| 是否接入微信开放平台网站应用扫码 | 不接入 | 维持小程序码 + 轮询方案，避免 openid/unionid 映射与历史数据回填 |
| 一人多空间的默认进入空间 | 未固化 | P4 已支持多空间；默认进入“最近使用 / 第一个 / 手动选择”仍需产品确认 |
| 免填与请假 | 不纳入当前范围 | 如后续启用，需单独设计任务与统计口径 |
| P15 个人收款方案 | 已停止 | 由 P16 虚拟支付替代，不保留旧配置、旧 action 或旧迁移脚本 |

## 7. 文档地图

| 文档 | 职责 |
|---|---|
| [`../README.md`](../README.md) | 项目总览、快速开始、上线前必做 |
| [`DEVELOPMENT.md`](DEVELOPMENT.md) | 技术契约唯一事实源：架构、接口、数据表、安全与回归 |
| [`PROJECT_STATUS.md`](PROJECT_STATUS.md)（本文） | 项目状态、挂起、债务、遗留与未完成开发 |
| [`../CODEBUDDY.md`](../CODEBUDDY.md) | IDE 强制约束与口径红线 |
| [`../server/README.md`](../server/README.md) | 服务端部署与运维 |
| [`release/p16-virtual-payment.md`](release/p16-virtual-payment.md) | P16 发布边界与发布记录 |
| [`release/p16-virtual-payment-checklist.md`](release/p16-virtual-payment-checklist.md) | P16 验收清单 |
| [`release/release-3.0.0.md`](release/release-3.0.0.md) | 3.0.0 发布包范围、迁移矩阵、6A–6F 部署顺序、验收与回滚 |
| [`release/p10-retention-drill.md`](release/p10-retention-drill.md) | P10 归档留存演练与生产首次启用 |
| [`release/p11-banner-nginx-runbook.md`](release/p11-banner-nginx-runbook.md) | Banner 公网反代最小变更、验证与回滚 |
| [`archive/README.md`](archive/README.md) | 已冻结 / 已完成历史计划索引 |

## 8. 本轮整理记录（2026-12-10）

- 删除 `P15验收修复分批推进计划.md`（P15 已停止，引用文件不存在）。
- 将 7 份历史计划归档到 `docs/archive/`，并建立归档索引。
- 新建本台账，集中记录挂起、债务、遗留决策与未完成开发。
- 统一 action 数量（68）、测试数量（服务端 325 / Web 35）、阶段范围（P0–P16 + G0–G2）与端点清单。
- 删除旧 Nginx 配置，生产配置收敛为 `server/deploy/nginx-full.conf`。
- P10 只读核查：归档表 2 张、scheduler 镜像与运行进程均含 `p10_retention`、P6/P7 就绪、心跳 `ok`、当前无 180 天前过期数据。
- P10 心跳增强：新增时区、预期/实际执行、耗时、归档/删除计数、连续失败与零归档天数字段；新增 `GET /internal/scheduler/health` 内部只读接口与 6 类告警规则；新增幂等迁移 `migrate_p10_heartbeat_metrics.sql`，生产待执行。
- 生成生产数据库备份 `/opt/jinribao/backups/jinribao_pre_p10_verify_20261210_175257.sql.gz`（16K，权限 600，sha256 `1308808515…c09be90`）。
- 只读核查发现 P6/P13 cron 任务按容器 UTC 执行；已完成代码修复：新增 `CronJobSpec` / `register_cron_job` 强制 `SCHEDULER_TZ`，P6/P13/P10 全部走统一注册，新增启动时区自检、`scheduler_tz_check` 心跳、`legacy` 回滚开关与 `fail-fast` 配置；生产待发布验证。
- 除上述经授权的数据库备份外，未执行迁移、部署、推送、提审或 Nginx reload。
- 2026-12-10：P10 本地交付完成（白名单定策、索引迁移、代码加固、真实 MySQL 测试、演练脚本与文档，331 项单测 + 14 项集成测试通过）；**部署（backend/scheduler 重建 + 心跳增强迁移）与生产端归档演练登记为债务挂起**，待单独授权。
- 2026-12-10：P11 开发收口完成：响应体文档改为 `data.banners`，`link_type` 全链路收敛 `none/page`，补契约测试与运营配图说明；新增 Nginx 变更 runbook `docs/release/p11-banner-nginx-runbook.md`；只读探测确认生产 `/marketing/` 仍返回 `text/html`，生产变更与公网验收登记为债务挂起。
- 2026-12-10：核销式 V2 · D0 基线同步：本地 HEAD 更新为 `fe837db`，服务端 336 项单测 + 14 项真实 MySQL 集成测试；P12 口径改为开发收口完成（统计空态已具备，无需改代码）；新增 §3.1 生产迁移矩阵（区分 P10 三个迁移的生产状态）；登记心跳迁移无回滚脚本的债务；P15 无活动代码引用，新增防回退契约测试。
- 2026-12-10：P10 关闭口径 A 固化：6C 部署 + `RETENTION_DRY_RUN=1` 观察 + 心跳/告警正常即关闭 P10；真实归档等数据自然过期后补 6H，不阻塞关闭。
- 2026-12-10：PRE-REL 本地收口：新增 P14 只读核查脚本 `server/scripts/p14_readonly_check.py`（仅 SELECT：心跳、7 天内到期清单、`subscription_expiry` 状态与重复提醒、最近记录、服务器侧配置核对项）；新增 `docs/release/release-3.0.0.md`（迁移矩阵、配置清单、6A–6F 顺序、验收、回滚）；P16 发布说明版本与测试数同步为 `3.0.0` / 336 + 14；`APP_VERSION` 已提升至 `3.0.0`（未打 tag、未推送、未部署）。
