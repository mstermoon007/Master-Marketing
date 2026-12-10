# MDY报数 · 服务端部署说明

自有服务端（Python 3 + FastAPI + MySQL 8），替代原微信云开发云函数。
对外保持同一套 `action + payload` 契约，小程序端 18 个页面共用同一套 action。

> 项目总览见 [`../README.md`](../README.md)，完整接口/数据表/回归清单见 [`../docs/DEVELOPMENT.md`](../docs/DEVELOPMENT.md)，项目状态与遗留台账见 [`../docs/PROJECT_STATUS.md`](../docs/PROJECT_STATUS.md)。
> 本文件只讲**服务端部署与运维**，接口与字段约定以开发文档为准。

## 目录

| 路径 | 说明 |
|---|---|
| `app/main.py` | FastAPI 应用：`/auth/login`、`/auth/web/*`、`/api`、`/api/export/entries`、`/api/export/report`、`/marketing/*`、`/pay/wechat/notify`、`/internal/scheduler/health`、`/health` |
| `app/auth.py` | `code2session` + 小程序/Web 双 aud JWT 签发/验签 |
| `app/config.py` | 环境变量 + 启动时密钥校验 |
| `app/db.py` | MySQL 连接、字符串主键、JSON 列、标识符白名单 |
| `app/handlers/` | 68 个在用业务 action（团队/成员/模板/录入/任务/分析/对比/统计/组织/审计/Web/通知/Banner/套餐席位/平台只读总览/虚拟支付订单） |
| `app/services/` | 应提交口径、指标计算、规则引擎、分析执行、组织权限、微信客户端、Excel 导出、报表导出、通知与调度（单点实现） |
| `app/init_db.py` | 幂等建表入口 |
| `pyproject.toml` | ruff / mypy 配置（静态检查规则基线） |
| `requirements-dev.txt` | 开发与 CI 依赖：`ruff`、`mypy`（生产镜像不安装） |
| `sql/schema.sql` | 27 张表全量 DDL + 唯一索引（全新安装用） |
| `sql/migrate_p2_report_tasks.sql` | P2 增量迁移：填报任务表（存量库用，幂等） |
| `sql/migrate_p3_analysis.sql` | P3 增量迁移：分析引擎 5 张表（存量库用，幂等，依赖 P2） |
| `sql/migrate_p4_workspaces.sql` | P4 增量迁移：工作空间/部门/空间成员 + 冗余 `workspace_id`（幂等，依赖 P3） |
| `sql/migrate_p4_rollback.sql` | P4 回滚（有损，只回滚结构，先备份） |
| `sql/migrate_p5_web_tickets.sql` | P5 增量迁移：Web 扫码登录票据表（幂等，依赖 P4） |
| `sql/migrate_p5_rollback.sql` | P5 回滚：仅删除 `web_login_tickets`，不影响业务数据 |
| `sql/migrate_p6_notifications.sql` | P6 增量迁移：订阅设置与通知投递记录（幂等，依赖 P5） |
| `sql/migrate_p6_heartbeat.sql` | P6 增量迁移：调度心跳表，供工作台判断调度存活（幂等，依赖 P6 通知表） |
| `sql/migrate_p6_rollback.sql` | P6 回滚：仅删除两张通知表，不影响业务数据 |
| `sql/migrate_p6_heartbeat_rollback.sql` | P6 回滚：仅删除调度心跳表 |
| `sql/migrate_p7_notify_scope.sql` | P7 增量迁移：通知去重按团队/空间隔离（幂等，依赖 P6 通知表） |
| `sql/migrate_p7_notify_scope_rollback.sql` | P7 回滚：重建旧唯一键（有损，重复通知存在时失败） |
| `sql/migrate_p8_analysis_workspace.sql` | P8 增量迁移：分析任务补 `workspace_id`，运行监控免 JOIN（幂等，依赖 P3/P4） |
| `sql/migrate_p8_analysis_workspace_rollback.sql` | P8 回滚：删除列与索引（丢失历史空间归属快照） |
| `sql/migrate_p9_analysis_comparisons.sql` | P9 增量迁移：横向对比表（幂等，依赖 P3/P4） |
| `sql/migrate_p9_analysis_comparisons_rollback.sql` | P9 回滚：仅删除 `analysis_comparisons`，不影响基础分析数据 |
| `sql/migrate_p10_log_archive.sql` | P10 增量迁移：审计/通知日志归档表，配合每日保留清理（幂等） |
| `sql/migrate_p10_log_archive_rollback.sql` | P10 回滚：仅删除两张归档表，主表数据不受影响 |
| `sql/migrate_p10_heartbeat_metrics.sql` | P10 心跳增强：时区、预期/实际执行、耗时与归档计数（幂等，依赖 P6 心跳表） |
| `sql/migrate_p11_home_banners.sql` | P11 增量迁移：首页 3 图 Banner 表 + 3 条默认推介（幂等） |
| `sql/migrate_p11_home_banners_rollback.sql` | P11 回滚：仅删除 `home_banners`，首页回落到小程序内置兜底内容 |
| `sql/migrate_p12_banner_stats.sql` | P12 增量迁移：Banner 每日曝光/点击统计表（幂等，依赖 P11） |
| `sql/migrate_p12_banner_stats_rollback.sql` | P12 回滚：仅删除 `banner_daily_stats`，Banner 配置不受影响 |
| `sql/migrate_p13_billing.sql` | P13 增量迁移：套餐目录与空间订阅表，回填存量空间为 legacy（幂等） |
| `sql/migrate_p13_billing_rollback.sql` | P13 回滚：仅删除套餐与订阅表，空间与业务数据不受影响 |
| `sql/migrate_p16_virtual_payment.sql` | P16 增量迁移：虚拟支付订单与首次订阅基线表（幂等，依赖 P13） |
| `sql/migrate_p16_virtual_payment_rollback.sql` | P16 回滚：删除订单与订阅基线表，不自动回滚已开通订阅（有损） |
| `tests/` | 契约、鉴权与业务流程单元测试（不依赖真实 MySQL）；`test_db_integration.py` 为可选真实 MySQL 集成测试 |
| `deploy/nginx-full.conf` | **唯一生产 Nginx 配置**：`/api`、`/auth/`、`/marketing/`、`/pay/wechat/notify` 与 SPA 回退；旧 `nginx.conf` / `nginx-http-only.conf` 已删除 |
| `finish.sh` | 8 项验证（项目根执行）；只验证，不修改或删除任何文件 |

## 部署步骤

```bash
cd server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # 填入 DB / WX_APPID / WX_SECRET / JWT_SECRET
python -m app.init_db     # 建库建表（全新安装：27 张表，幂等）
python -m pytest -q       # 部署前回归
python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
```

生产建议 `gunicorn -k uvicorn.workers.UvicornWorker` 或 systemd 托管，前面挂 Nginx 终止 TLS。
**端口口径**：本机直跑 `uvicorn` 用 `8000`；Docker Compose 映射 `127.0.0.1:8001 → 8000`，MySQL `127.0.0.1:3307 → 3306`（见 `docker-compose.yml`）。小程序 `DEV_BASE` 与 Web 开发代理需与所选方式一致。
环境变量清单与含义见开发文档 §10；`.env` 已由 `.gitignore` 排除，不得入库。

### 静态检查

```bash
cd server
pip install -r requirements-dev.txt   # 含 ruff / mypy，不进生产镜像
python -m ruff check app tests
python -m mypy app
```

- ruff 只启用 `E4/E7/E9/F/I`（语法错误、未定义名、未使用导入、导入顺序），不强制重排存量格式。
- mypy 采用渐进式基线：只检查已有类型注解的函数（`check_untyped_defs = false`），新增函数建议写全注解。
- CI 见仓库根 `.github/workflows/ci.yml`：push/PR 时跑服务端静态检查 + 单测 + 真实 MySQL 集成测试、小程序 `node --check`、Web `npm run build`。

### 存量库升级（已在用旧版表结构）

`app.init_db` 只执行 `CREATE TABLE IF NOT EXISTS`，**不会给已有表补新增列**。存量库按顺序执行增量迁移：

```bash
cd server

# P2：填报任务表（依赖 teams / form_templates）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p2_report_tasks.sql

# P3：分析引擎 5 张表（依赖 P2 的 report_tasks）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p3_analysis.sql

# P4：工作空间 / 部门 / 空间成员，回填 workspace_id（依赖 P3）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p4_workspaces.sql

# P5：Web 扫码登录票据表（依赖 P4）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p5_web_tickets.sql

# P6：订阅设置与通知投递记录（依赖 P5）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p6_notifications.sql

# P6：调度心跳表，供工作台判断调度存活（依赖 P6 通知表）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p6_heartbeat.sql

# P7：通知去重按租户隔离（依赖 P6 通知表）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p7_notify_scope.sql

# P8：分析任务补空间归属，运行监控免 JOIN（依赖 P3/P4）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p8_analysis_workspace.sql

# P9：横向对比结果表（依赖 P3/P4）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p9_analysis_comparisons.sql

# P10：审计 / 通知日志归档表（依赖 P6/P7，保留策略由 .env 控制）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p10_log_archive.sql

# P10 心跳增强：时区、预期/实际执行、耗时与归档计数（可重复执行）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p10_heartbeat_metrics.sql

# P11：首页 3 图 Banner 表与默认推介（可独立执行）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p11_home_banners.sql

# P12：Banner 每日曝光/点击统计表（依赖 P11）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p12_banner_stats.sql

# P13：套餐目录与空间订阅（依赖 P4，自动回填存量空间为 legacy）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p13_billing.sql

# P16：微信小程序虚拟支付订单与订阅基线（依赖 P13；生产执行须单独授权）
docker compose exec -T mysql mysql -uroot -p"$DB_PASSWORD" jinribao \
  < sql/migrate_p16_virtual_payment.sql
```

- P11/P12 上线还需把 `deploy/nginx-full.conf` 里新增的 `/marketing/` 反代同步到线上并 `nginx -t && systemctl reload nginx`；否则公开 Banner 查询与埋点接口会被 Web 静态站点的 `location /` 接管。

- 上述增量脚本均幂等：重复执行不报错、不丢数据，可在部署流水线里反复跑。
- 脚本末尾自带部署自检 `SELECT`：
  - P2 返回 `report_tasks` 列数与 `has_scope_json`（应为 `15` / `1`），`uk_task_team_key` 唯一键计数应为 `1`。
  - P3 返回 5 张表列数（`10 / 10 / 15 / 14 / 11`），三个唯一键 `uk_analysis_idem` / `uk_result_task` / `uk_finding_task_code` 计数均应为 `1`。
  - P4 的 `*_null_workspace` 四项应为 `0`；`workspace_count` 应等于 `team_count`；
    `workspace_members_distinct.member_rows` 应等于 `distinct_rows`；`departments_depth_over_3` 应为 `0`。
  - P5 的 `web_login_tickets_exists` 应为 `1`。
  - P6 的 `notification_tables_exists` 应为 `2`，`uk_notify_dedupe_exists` / `uk_notification_setting_exists` 均应为 `3`（唯一键列数）；心跳迁移的 `scheduler_heartbeat_table_exists` / `uk_scheduler_job_exists` 均应为 `1`；P7 的 `scope_key_column_exists` / `uk_notify_dedupe_has_scope` 均应为 `1`，`backfill_pending_rows` 应为 `0`。
  - P8 的 `analysis_workspace_column_exists` / `idx_analysis_ws_time_exists` 均应为 `1`，`backfill_pending_rows` 应为 `0`。
  - P9 的 `analysis_comparisons_exists` / `uk_compare_idem_exists` 均应为 `1`。
  - P10 的 `log_archive_tables_exist` 应为 `2`。
  - P11 的 `home_banners_exists` / `uk_home_banner_slot_exists` 均应为 `1`，`home_banners_seeded` 应为 `3`。
  - P12 的 `banner_daily_stats_exists` 应为 `1`；`uk_banner_stat_date_columns` 应为 `2`（唯一键按列计数）。
  - P13 的 `plans_exists` 应为 `1`；`plans_seeded` 应为 `4`；`workspaces_without_subscription` 应为 `0`（存量空间已回填 legacy）。
  - P16 的 `p16_tables` 应为 `2`；`invalid_order_statuses` 应为 `0`。
- P4 回滚（`migrate_p4_rollback.sql`）**有损**：删除三张组织表与全部 P4 新增列，执行前必须全库备份并先把应用回退到 P3。
- P5 回滚（`migrate_p5_rollback.sql`）只删除 `web_login_tickets`，业务数据不受影响；建议先下线 Web 静态站点。
- P6 回滚（`migrate_p6_rollback.sql`）只删除 `notification_settings` / `notification_logs`；心跳回滚（`migrate_p6_heartbeat_rollback.sql`）只删除 `scheduler_heartbeats`。两者执行前都先停调度容器（`docker compose stop scheduler`），避免调度器写已删除表。
- P7 回滚（`migrate_p7_notify_scope_rollback.sql`）**有损**：旧唯一键比新键严格，若同一用户同一周期已在多个团队各发过通知，重建旧键会冲突；执行前先跑脚本头部注释里的重复检查 SQL。
- P8 回滚（`migrate_p8_analysis_workspace_rollback.sql`）只删列与索引，但会丢失任务创建时的空间归属快照；回滚前先把应用退到 P7 版本并备份 `analysis_tasks`。
- P9 回滚（`migrate_p9_analysis_comparisons_rollback.sql`）只删除横向对比表，基础分析任务/结果不受影响。
- P10 回滚（`migrate_p10_log_archive_rollback.sql`）只删除两张归档表，主表审计/通知日志不受影响；执行前先停调度容器，避免清理作业写入已删除表。
- P11 回滚（`migrate_p11_home_banners_rollback.sql`）只删除 `home_banners`，业务数据不受影响；首页会回落到小程序内置兜底内容。
- P12 回滚（`migrate_p12_banner_stats_rollback.sql`）只删除 `banner_daily_stats`，Banner 配置不受影响；执行前先停服务端，避免埋点写入已删除表。
- P13 回滚（`migrate_p13_billing_rollback.sql`）只删除 `workspace_subscriptions` 与 `plans`，空间与业务数据不受影响；执行前先停服务端。
- P16 回滚（`migrate_p16_virtual_payment_rollback.sql`）删除 `billing_orders` 与 `billing_subscription_baselines`，不自动回滚已开通订阅；会丢失支付核对与退款重放依据，必须在完整备份、停止服务端与调度容器并单独授权后执行。
- 自检数字不符即视为迁移未生效，先排查再启动服务。
- 非 Docker 部署把 `docker compose exec -T mysql mysql ...` 换成 `mysql -h <host> -u <user> -p <db>` 即可，脚本内含 `SET NAMES utf8mb4;`。

## 调度健康检查（内部只读）

1. 先执行 `sql/migrate_p10_heartbeat_metrics.sql`，自检 `heartbeat_metric_columns` 应为 `7`。
2. 在 `.env` 设置 `INTERNAL_HEALTH_TOKEN=<随机长串>`，重建 backend；接口不对公网开放，建议只从 `127.0.0.1:8001` 或内网调用：
   ```bash
   curl -sS -H "X-Internal-Token: $INTERNAL_HEALTH_TOKEN" \
     http://127.0.0.1:8001/internal/scheduler/health
   ```
3. 返回每个作业的 `id`、`next_run_at`、`tz`、`last_status`、`last_run_at`，并附带 `duration_ms`、`archived_count`、`source_deleted_count`、`consecutive_failures`、`zero_archive_days` 与 `alerts`。
4. 告警项：连续 2 次心跳失败、时区漂移、执行偏离超过 10 分钟、归档新增数 > 源表减少数（归档了未清理；幂等恢复 `archived < deleted` 不告警）、单批达到 `RETENTION_BATCH_SIZE`、连续 `SCHEDULER_ZERO_ARCHIVE_DAYS` 天零归档且仍有过期数据。
5. 数据库验收（实际列名是 `last_status`，作业标识用 `job_id`）：
   ```sql
   SELECT job_id, job_name, last_status, last_run_at, next_run_at, tz
   FROM scheduler_heartbeats
   WHERE job_id IN ('p6_daily_remind', 'p6_missing_remind',
                    'p13_subscription_remind', 'p10_retention');
   ```

## 真实 MySQL 集成测试（可选）

单元测试全部 mock 数据库，不校验 DDL/SQL 是否真的能在 MySQL 8 上跑通。改动 `sql/schema.sql` 或迁移脚本后，建议再跑一次集成测试：

```bash
# 1) 起一次性 MySQL（端口 3308，不占用本机 3306）
docker run -d --rm --name jinribao_it_mysql \
  -e MYSQL_ROOT_PASSWORD=test -p 127.0.0.1:3308:3306 mysql:8

# 2) 指向一次性库运行（测试会 DROP 并重建该库）
cd server
TEST_MYSQL_URL=mysql://root:test@127.0.0.1:3308/jinribao_it \
  python3 -m pytest -q tests/test_db_integration.py

# 3) 清理
docker stop jinribao_it_mysql
```

- 未设置 `TEST_MYSQL_URL` 时整份文件自动跳过，`python -m pytest -q` 行为不变；`finish.sh` 也只在设置了该变量时才执行它。
- **`TEST_MYSQL_URL` 必须指向一次性库**：测试开头执行 `DROP DATABASE`。脚本会拒绝 `jinribao` / `mysql` / `sys` / `information_schema` / `performance_schema`。
- 覆盖范围：schema 建出 27 张表；p2–p16 迁移各执行两次仍成功且结构正确；关键唯一索引列顺序；通知去重按团队隔离、同团队幂等；订阅设置 upsert 只留一行；`analysis_tasks.workspace_id` 列与索引；`analysis_comparisons` 幂等键与索引；P10 归档表时间索引；P11 Banner 表 slot 唯一键；P12 `(banner_id, stat_date)` 唯一键；P13 套餐 `code` 唯一键与空间订阅 `workspace_id` 唯一键；P16 订单号/平台单号唯一键、空间时间/查单/退款重放索引与订阅基线空间唯一键。
- 首次拉取镜像需联网；CI 里可用 `services: mysql:8` 提供同样的库，并注入 `TEST_MYSQL_URL`。

## 微信小程序虚拟支付（P16）

### 配置与回调

| 变量 | 用途 |
|---|---|
| `PAY_OFFER_ID` | 虚拟支付应用 ID |
| `PAY_APP_KEY` | 支付签名 AppKey，仅服务端保存 |
| `PAY_NOTIFY_TOKEN` / `PAY_NOTIFY_AES_KEY` | 消息推送验签 Token 与安全模式 EncodingAESKey |
| `PAY_PRODUCT_MAP` | JSON 对象，将套餐 `code` 映射到已发布的月付道具 ID，例如 `{"pro":"pro_month"}` |
| `PAY_QUERY_BATCH_SIZE` | 每轮查单数量，默认 `100`，有效范围 `1～500` |

- Compose 的 backend 仅透传除 `PAY_QUERY_BATCH_SIZE` 外的五个支付变量；scheduler 每 5 分钟执行 `p16_virtual_payment_sync`，因查单复用完整配置校验而接收全部六项。backend 固定 `SCHEDULER_ENABLED=0`，scheduler 固定为 `1`。
- 所有 cron 作业统一经 `register_cron_job` 注册；`fixed` 模式强制使用 `SCHEDULER_TZ`。`SCHEDULER_CRON_TZ_MODE=legacy` 仅用于回滚旧行为；`SCHEDULER_TZ_FAIL_FAST=1` 时启动时区自检不一致会直接退出。
- 公网消息推送地址固定为 **`https://api.modouyu.top/pay/wechat/notify`**：GET 用于签名验证，POST 接收安全模式加密事件；生产 Nginx 统一使用 `server/deploy/nginx-full.conf`，其中 `location = /pay/wechat/notify` 必须转发到 backend。
- 下单、查单和发货回执的支付 `env` 均由服务端固定为 `0`（现网），不提供沙箱开关。`PAY_APP_KEY`、Token、EncodingAESKey 不得进入小程序包或日志。

### 购买、发货与退款口径

- 套餐按月付道具一次性购买 **1 / 3 / 6 / 12 个月**，`buyQuantity` 等于月数，不是自动续费；Android 与 iOS 均调用 `wx.requestVirtualPayment`，iOS 由 **Apple IAP** 完成支付。
- Web 的套餐、订阅与订单全部只读；`createBillingOrder` 与 `getBillingOrder` 仅小程序令牌可用，权益只能由服务端支付推送或查单流程写入。
- 本地订单仅有 `pending → delivered → refunded` 与 `pending → closed`。平台状态 **2/3/4 发货、6 关闭、8 整单退款**；前端支付成功回调不直接发货，网络失败只延后查单，不按本地时长关单。
- 状态 2/3 发货后调用 `notify_provide_goods` 回执，状态 4 表示平台已发货；scheduler 每 5 分钟补查与补发。
- 状态 8 且退款金额等于实付金额时，订单置为 `refunded`，按首次订阅基线重放剩余有效订单并重算权益。部分退款或金额异常写入 `refund_exception`、审计与错误日志告警，**保留权益**，不置为整单退款，等待人工核对。
- 迁移、回滚、部署和真实扣款均须按 [`../docs/release/p16-virtual-payment.md`](../docs/release/p16-virtual-payment.md) 单独授权；验收使用 [`../docs/release/p16-virtual-payment-checklist.md`](../docs/release/p16-virtual-payment-checklist.md)。

## Web 管理后台（P5）

### 构建与部署

```bash
cd web
cp .env.example .env.local      # 生产：VITE_API_BASE=https://api.modouyu.top
npm ci
npm test                        # vitest 单测（6 个文件 35 项）
npm run build                   # 产物在 web/dist/
```

- Web 与 API 同域部署：`https://api.modouyu.top/`；静态产物放在 `/var/www/jinribao-admin`，Nginx 用 `try_files $uri $uri/ /index.html;` 做 SPA 回退。
- API 服务端设置 `WEB_ORIGIN=https://api.modouyu.top`；CORS 放行该来源与本地 `5173` 端口。
- 小程序码跳转页面固定为 `pages/login-confirm/login-confirm`，发布小程序时必须包含该页面。
- 本地联调：`cd web && npm run dev`，Vite 会把 `/api`、`/auth` 代理到 `127.0.0.1:8001`（Compose 宿主机端口）；容器内后端仍监听 `8000`。

### 登录与权限

- `POST /auth/web/ticket` 生成 5 分钟一次性票据并返回小程序码；Web 端 1.5 秒轮询状态。
- 仅团队创建人/管理员及以上权限可确认登录：空间 owner/admin 或团队 owner/manager 可确认。
- Web 令牌 `aud=web`、默认 12 小时；小程序令牌 `aud=mini`、30 天，二者互不通用。
- Web 令牌只能调用 `handlers.WEB_ACTIONS` 白名单；`saveEntry` / `getMyEntry` / `listMyEntries` / `confirmWebLogin` 一律拒绝。
- 每个 Web 请求仍按数据库实时校验管理权限，不信任令牌内嵌的空间列表。
- 「首页 Banner」页的读写实时校验「任一工作空间 owner/admin（含空间所有者）」；团队 owner/manager 无对应空间管理身份时不可管理全局 Banner，此收敛不改变 Web 扫码登录准入。
- `access_token` 由 `services/wechat.py` 内存缓存，提前 300 秒刷新；微信原始错误码不下发客户端。

## 小程序端必须同步配置

1. `utils/config.js` 的 `RELEASE_BASE` / `DEV_BASE` 换成你的 HTTPS 域名。
2. 微信公众平台 → 开发管理 → 服务器域名 → **request 合法域名** 加入该域名。
   要求：HTTPS、已 ICP 备案、证书有效；不支持 IP 与 localhost。
3. 开发期可在微信开发者工具「详情 → 本地设置」勾选「不校验合法域名」，
   但**真机预览与上线必须完成第 2 步**。

## 安全约定

- `WX_SECRET` / `JWT_SECRET` / `PAY_APP_KEY` / `PAY_NOTIFY_TOKEN` / `PAY_NOTIFY_AES_KEY` 只在服务端环境变量，**绝不写入小程序包或日志**。
- **`JWT_SECRET` 至少 32 字符**，启动时校验，弱密钥直接拒绝启动。
- 客户端传来的 `uid` / `openid` / `user_id` 一律忽略，身份只取 JWT 的 `sub`。
- **安全响应头**由应用统一附加：`nosniff`、`X-Frame-Options: DENY`、`no-referrer`、空权限策略、`Cache-Control: no-store`；HTTPS（含 `X-Forwarded-Proto`）下追加 HSTS。
- **请求体上限 1MB**，超出返回 `413`；Nginx 侧另有 `client_max_body_size 2m` 兜底。
- **错误响应结构统一**：`404` / `405` / `413` / `422` / `429` / `500` 均由全局异常处理器返回 `{"ok": false, "message": "..."}`，前端不必再兼容 FastAPI 默认的 `{"detail": ...}`；未捕获异常只记服务端日志，不下发堆栈。
- **版本号单一来源**：`app/main.py` 的 `APP_VERSION` 同时用于 OpenAPI `version` 与 `/health` 响应，发布时只改这一处。
- **敏感端点进程内限流**：`/auth/login` 20 次/分、`/auth/web/ticket` 10 次/分、`/auth/web/ticket/status` 300 次/分。Gunicorn 多 worker 各自计数，只能削峰，生产建议 Nginx 再限一次：

  ```nginx
  # /etc/nginx/conf.d/jinribao-limit.conf（http 上下文）
  limit_req_zone $binary_remote_addr zone=jinribao_auth:10m rate=30r/m;
  limit_req_zone $binary_remote_addr zone=jinribao_ticket:10m rate=10r/m;
  limit_req_status 429;
  ```

  然后在 `/auth/login`、`/auth/web/ticket*` 的 `location` 内加 `limit_req zone=jinribao_auth burst=10 nodelay;`（票据端点用 `jinribao_ticket`）。
- **真实 IP 只信任内网反代**：仅当直连方是回环/内网（Nginx、Docker 网关）时才采用 `X-Real-IP`；Nginx 必须用 `$remote_addr` 覆盖该头，公网直连伪造无效。
- **令牌最小权限**：`/api` 校验 `aud` 与 Web 白名单；`/api/export/entries` 与 `/api/export/report` 拒绝未知 `aud`；`/auth/web/refresh` 仅接受 `aud=web` 且必须含 `sub`，缺失一律 `401`。
- 所有 SQL 参数化；写入字段走白名单，防止主键与归属字段被客户端改写。
- 管理端操作全部经 `require_manager` 校验，不依赖前端隐藏按钮；审计 `log` 校验团队归属。
- 模板发布必须走 `publishTemplate`；`createDraft` 强制 draft，`updateTemplateRow` 只允许停用为 archived。发布保留草稿里设定的 `effective_from`，不用前端 today 覆盖。
- **多工作空间（P4）**：一人可属多个空间与团队；`createTeam` / `joinTeam` 不再限制「一人一团队」，切换由 `switchWorkspace` 按团队/空间校验归属。
- **权限统一走 `services/org.py`**：团队 owner/manager > 空间 owner/admin > 部门负责人 > 团队/空间 member/viewer；`require_writer` 拒绝 `viewer` 写入，`require_member` 允许空间管理员与部门负责人读取。
- **部门最多 3 级**：新建与移动均由服务端校验深度与环路；同名仅在同一空间同一上级下冲突。
- **跨空间隔离**：列表查询在 `team_id` 之外追加 `workspace_id`，写入的 `workspace_id` 由服务端按团队反查，不接受客户端传值。
- `removeMember` 为软移除（`status=disabled` + `left_at`），重新加入复用原行，不会撞 `uk_members_team_user`。
- `saveEntry` 校验模板归属，并对 `status=submitted` 按模板 fields 复核必填/类型/范围/选项；草稿不校验必填。
- `getMyMember` 对停用成员直接返回明确业务错误；`getMyEntry` / `listMyEntries` 均经 `require_member` 校验。
- `entry_date` 由服务端独立校验：格式 `YYYY-MM-DD`、最多回溯 31 天、不可为未来（UTC 与本地时区跨日各放宽 1 天）。改窗口需同步小程序 `utils/date.js` 的 `BACKFILL_DAYS`。
- `listTeamEntries` 支持 `page` / `pageSize`（单页上限 1000），`ORDER BY entry_date DESC, id DESC` 保证翻页稳定；小程序 `store.js` 自动拉全，超 50 页会明确报错而非静默截断。
- `getTemplate` 对 `draft` / `archived` 模板要求管理员权限，普通成员凭 id 无法预览未发布模板。
- `publishTemplate` 在事务内 `SELECT ... FOR UPDATE` 锁团队行，冲突时把草稿 `version` 顺延到 `MAX(version)+1`，避免并发发布撞 `uk_tpl_team_id_ver`。
- **Web / 小程序令牌隔离（P5）**：`aud` 区分 `web` 与 `mini`；Web 令牌仅能调用显式白名单 action，小程序令牌不能续期 Web 会话。
- **扫码票据一次性**：`SELECT ... FOR UPDATE` + `confirmed → consumed` 事务消费，重复轮询不会重复发令牌；5 分钟过期，创建新票据时清理 24 小时前历史行。
- **Excel 导出**：`POST /api/export/entries` 复用 `require_manager`，列头与数据页一致；上限 50000 行，超过提示缩小范围。`POST /api/export/report` 支持团队周期/个人统计/排行/横向对比四类报表，口径复用 dataset/metrics/personal/compare，空分母显示「数据不足」。

## 响应契约（速查）

```
POST /auth/login  {"code": "wx.login 返回的 code"}
 -> {"ok": true, "data": {"token": "...", "openid": "..."}}

POST /api  {"action": "listTemplates", "teamId": "T4K7QX"}   # 需 Bearer token
 -> {"ok": true, "data": [...]}   或  {"ok": false, "message": "..."}

POST /auth/web/ticket
 -> {"ok": true, "data": {"ticket": "32位hex", "qrcode": "data:image/png;base64,...", "expiresIn": 300}}

POST /auth/web/ticket/status  {"ticket": "..."}
 -> {"ok": true, "data": {"status": "pending|confirmed|consumed|expired"}}
 -> 确认后：{"ok": true, "data": {"status": "confirmed", "token": "...", "expiresIn": 43200, "workspaces": [...]}}

POST /auth/web/refresh   # Bearer aud=web token
 -> {"ok": true, "data": {"token": "...", "expiresIn": 43200}}

POST /api/export/entries  {"teamId": "...", "startDate": "YYYY-MM-DD", "endDate": "YYYY-MM-DD"}
 -> xlsx 二进制流（Content-Disposition: attachment）

POST /api/export/report   {"type": "team|personal|ranking|compare", ...}
 -> xlsx 二进制流（团队周期/个人统计/排行/横向对比）
```

`401` 表示登录过期，前端 `utils/http.js` 会清理本地登录态并引导重新登录；Web 端 `api/client.ts` 同样会跳回 `/login`。

## 字段与格式约定（回归关键）

- 主键为 24 位 hex 字符串 `id`，等价于旧云库的 `_id`，前端无需 `normalize`。
- 时间统一 ISO8601 UTC 字符串（`2026-11-09T09:08:02.000Z`），保障 `records.js` 的补录判定。
- `entry_date` / `effective_from` 为 `YYYY-MM-DD`，按字典序比较区间；`entry_date` 限于近 31 天补录窗口。
- `daily_entries` 唯一键 `(team_id, user_id, entry_date)` 保障 `saveEntry` 幂等；补录与当日提交共用该键。
- 补录沿用当前生效模板，历史版本发布时已归档；`source` 以 `backfill` 标记，不影响统计口径。

> 数据库名、logger、JWT issuer 仍使用内部标识 `jinribao`，与展示名称「MDY报数」无关，
> 改动会牵动已配置的 `.env`，请勿随项目改名一并修改。
