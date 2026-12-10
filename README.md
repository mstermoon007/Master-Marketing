# MDY报数

团队日报小程序 + Web 管理后台：成员按模板填写当日成果，管理端下发模板、查看看板与报表。
架构为 **微信小程序 + Web 管理后台（Vue 3）+ 自有服务端（Python FastAPI）+ MySQL 8**，不使用微信云开发。

> **项目名称统一为「MDY报数」**。已覆盖小程序标题、登录页、开发者工具配置、应用卡配置与全部文档。
> 仅内部技术标识（`jinribao` 数据库名 / logger / JWT issuer / Web 本地存储键）沿用旧值，不对外展示，改动会牵动已配置的 `.env` 与浏览器登录态，故保留，详见开发文档 §1。

## 文档索引

| 文档 | 内容 |
|---|---|
| `README.md`（本文） | 项目总览、技术栈、快速开始、文档导航 |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | **开发文档 / 技术契约唯一事实源**：架构、接口契约、68 个 action、数据表、Web 扫码登录、消息通知与调度、安全约定、回归清单、**§16 真机联调清单** |
| [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md) | **项目状态与遗留台账**：阶段状态、挂起与待授权、技术债、遗留决策、未完成开发 |
| [`server/README.md`](server/README.md) | 服务端部署与运维（环境变量、建表、进程、域名、Web 后台） |
| [`server/sql/schema.sql`](server/sql/schema.sql) | MySQL 8 建表脚本（27 张表 + 唯一索引，含 P10 日志归档表、P11 Banner 表、P12 Banner 统计表、P13 套餐/订阅表与 P16 虚拟支付订单/订阅基线表） |
| [`docs/release/p16-virtual-payment.md`](docs/release/p16-virtual-payment.md) | P16 发布边界、配置要求与发布记录 |
| [`docs/release/p16-virtual-payment-checklist.md`](docs/release/p16-virtual-payment-checklist.md) | P16 验收清单 |
| [`docs/archive/README.md`](docs/archive/README.md) | 已冻结 / 已完成历史计划索引（不作为现行依据） |
| `CODEBUDDY.md` | **项目开发约定**（IDE 自动加载）：自有服务端架构与强制约束，**保留项，勿删** |
| `server/tests/` | 契约、鉴权与业务流程单元测试 |
| `server/finish.sh` | 8 项验证（不修改源码，仅生成工具缓存；不删除任何文件） |

> 技术口径以 [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) §0 为准：产品阶段用 P0–P16，工程质量轮次用 G0–G2，二者不混用；阶段落地状态与遗留项以 [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md) 为准。

## 架构

```
微信小程序（18 个页面：功能介绍 / 登录注册 / 填报 / 记录 / 我的 / 套餐订阅 / 通知设置 / 我的统计 / 团队 / 8 个管理页 / Web 登录确认，含 dynamic-form 组件）
   │  utils/store.js    业务动作收敛为 action + payload
   │  utils/http.js     wx.request + Authorization: Bearer <JWT>
   ▼
自有服务端 server/（FastAPI）
   │  POST /auth/login          wx.login code → code2session → 签发小程序 JWT
   │  POST /auth/web/ticket     管理后台扫码票据 + 小程序码
   │  POST /auth/web/ticket/status  轮询 → 一次性签发 aud=web JWT
   │  POST /auth/web/refresh    续期 aud=web JWT
   │  POST /api                 68 个 action 统一分发，按 aud 做白名单
   │  POST /api/export/entries  团队日报明细 Excel 导出
   │  POST /api/export/report   团队周期/个人统计/排行/横向对比报表导出
   │  GET  /marketing/home-banners  首页 3 图 Banner（公开只读）
   │  POST /marketing/banner-events Banner 曝光/点击匿名上报
   │  GET/POST /pay/wechat/notify  虚拟支付消息验证与加密推送
   │  GET  /health              健康检查
   ▼
MySQL 8（主要表：workspaces / departments / workspace_members / teams / members / form_templates / daily_entries / report_tasks / audit_logs / analysis_* / web_login_tickets / home_banners / banner_daily_stats / plans / workspace_subscriptions / billing_orders / billing_subscription_baselines，共 27 张）

Web 管理后台 web/（Vue 3 + Vite + Element Plus + Pinia）
   └─ https://api.modouyu.top/，空间 owner/admin 或团队 owner/manager 可扫码登录
```

| 层 | 技术 | 入口 |
|---|---|---|
| 小程序 | 原生微信小程序（无框架） | `app.js`、`pages/`、`components/`、`styles/`、`utils/` |
| Web 后台 | Vue 3 + Vite + TypeScript + Element Plus + Pinia | `web/src/` |
| 传输 | `wx.request` / `fetch` + JWT | `utils/http.js`、`utils/session.js`、`web/src/api/client.ts` |
| 服务端 | Python 3 + FastAPI + PyMySQL + PyJWT + openpyxl | `server/app/` |
| 数据 | MySQL 8（JSON 列承载模板/录入结构） | `server/sql/schema.sql` |

身份只认服务端验签 JWT 的 `sub`（openid），**客户端传的 uid/openid 一律不参与鉴权**。

## 当前状态

- 本地应用版本 `3.0.0`，分支 `feature/p16-virtual-payment`；服务端 336 项测试、Web 35 项测试通过。
- P16 代码已完成，但生产迁移、部署、远端推送、提审与真实扣款均未执行，需分别授权。
- P10 已上线并完成只读核查（归档表 2、P10 作业在运行、心跳成功）；P11/P12/P14 的生产落地与 T21 真机回归仍未闭环。
- 只读核查发现 P6/P13 的 cron 任务曾按容器 UTC 执行，与 `SCHEDULER_TZ=Asia/Shanghai` 不一致；代码已统一为显式时区注册，生产待发布验证。详见 [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md)。

## 微信小程序虚拟支付（P16）

- 按月付道具一次性购买 **1 / 3 / 6 / 12 个月**，不是自动续费；Android 与 iOS 均走 `wx.requestVirtualPayment`，iOS 由 **Apple IAP** 完成支付。
- Web 的套餐、订阅与订单全部只读；下单和本人订单轮询仅小程序可用。支付 `env` 固定为 `0`（现网），公网回调为 `https://api.modouyu.top/pay/wechat/notify`。
- 独立 scheduler 每 5 分钟查单与补发；平台状态 `2/3/4` 发货、`6` 关闭、`8` 仅在整单退款时回收权益，不做本地超时关单。
- 部分退款或退款金额异常会记录 `refund_exception` 并写审计和错误日志告警，保留权益等待核对。
- 配置见 `server/.env.example`；发布边界与验收分别见 [`docs/release/p16-virtual-payment.md`](docs/release/p16-virtual-payment.md) 和 [`docs/release/p16-virtual-payment-checklist.md`](docs/release/p16-virtual-payment-checklist.md)。

## 快速开始

```bash
# 1) 服务端（本机直跑：后端 8000）
cd server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # 填 DB / WX_APPID / WX_SECRET / JWT_SECRET
python -m app.init_db         # 幂等建库建表
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 或：Docker Compose（后端 127.0.0.1:8001，MySQL 127.0.0.1:3307）
docker compose up -d --build  # 在 server/ 目录执行

# 2) 小程序：RELEASE_BASE 填生产 HTTPS 已备案域名；DEV_BASE 与所选运行方式一致
#    本机直跑用 http://127.0.0.1:8000，Compose 用 http://127.0.0.1:8001

# 3) Web 管理后台（可选，回到仓库根目录）
cd ../web
npm ci
npm run dev        # http://localhost:5173，/api 与 /auth 默认代理到本机 8001

# 4) 验证（回到仓库根目录；只跑 8 项验证，不修改任何文件）
cd ..
bash server/finish.sh
```

### 首次启动自检（导入项目后先做这 3 件事）

1. `utils/config.js`：`RELEASE_BASE` 填生产 HTTPS 已备案域名；`DEV_BASE` 默认 `http://127.0.0.1:8001`（Compose），本机直跑改为 `8000`。仍是 `example.com` 时，请求会直接报「服务端地址尚未配置」，而不是笼统的网络错误。
2. `server/.env` 由 `.env.example` 复制并填 `DB_*` / `WX_APPID` / `WX_SECRET` / `JWT_SECRET`；缺密钥服务启动即报错。
3. 开发期在微信开发者工具「详情 → 本地设置」勾选「不校验合法域名」；本机 `project.private.config.json`（不入库）可关闭 `urlCheck`，真机预览/上线仍要求合法 HTTPS 域名。

> `bash server/finish.sh` 的验证 6/8 会自动检查第 1、2 项是否遗漏，只提示不判失败。

## 上线前必做

1. `server/.env` 配好 `DB_*` / `WX_APPID` / `WX_SECRET` / `JWT_SECRET`（密钥只在服务端）。
2. `utils/config.js` 的 `RELEASE_BASE` 换成自己的 HTTPS 已备案域名（`DEV_BASE` 仅开发期使用，不参与发布）；微信公众平台 → 开发管理 → 服务器域名 → 添加 **request 合法域名**。
3. 全新安装执行 `python -m app.init_db`（27 张表）；存量库按顺序执行 `server/sql/migrate_p2_report_tasks.sql` → `server/sql/migrate_p3_analysis.sql` → `server/sql/migrate_p4_workspaces.sql` → `server/sql/migrate_p5_web_tickets.sql` → `server/sql/migrate_p6_notifications.sql` → `server/sql/migrate_p6_heartbeat.sql` → `server/sql/migrate_p7_notify_scope.sql` → `server/sql/migrate_p8_analysis_workspace.sql` → `server/sql/migrate_p9_analysis_comparisons.sql` → `server/sql/migrate_p10_log_archive.sql` → `server/sql/migrate_p10_heartbeat_metrics.sql` → `server/sql/migrate_p11_home_banners.sql` → `server/sql/migrate_p12_banner_stats.sql` → `server/sql/migrate_p13_billing.sql` → `server/sql/migrate_p16_virtual_payment.sql`（幂等，脚本末尾自带自检）。P4 回滚脚本 `migrate_p4_rollback.sql` 有损，执行前先备份；P5/P6 回滚只删本轮新增表；P7 回滚会重建更严格的旧唯一键，重复通知存在时会失败；P8 回滚只删分析任务的空间列，但会丢失历史归属快照；P9 回滚只删横向对比表；P10 回滚只删两张归档表，主表数据不受影响；P11 回滚只删首页 Banner 表，主业务数据不受影响；P12 回滚只删 Banner 统计表，Banner 配置不受影响；P13 回滚只删套餐与订阅表，空间与业务数据不受影响；P16 回滚脚本 `migrate_p16_virtual_payment_rollback.sql` 只删虚拟支付订单与订阅基线表，不自动回滚已开通订阅；会丢失支付核对与退款重放依据，须在完整备份并停止服务后单独授权执行。用 Nginx 终止 TLS，gunicorn/systemd 托管进程；调度由独立 `scheduler` 容器运行。
4. Web 后台设置 `WEB_ORIGIN=https://api.modouyu.top` 与 `VITE_API_BASE=https://api.modouyu.top`（同源时可留空），构建 `web/dist` 后部署到 `/var/www/jinribao-admin`，由 `api.modouyu.top` 的 `location /` 做 SPA 回退；Nginx 配置统一使用 `server/deploy/nginx-full.conf`（含 `/api`、`/auth/`、`/marketing/`、`/pay/wechat/notify` 与 SPA 回退）；小程序需包含 `pages/login-confirm/login-confirm`。
5. 真机预览与上线必须完成第 2 步；IP / localhost 在真机不可用。
6. `bash server/finish.sh` 的 8 项验证全绿，并按 [`docs/DEVELOPMENT.md` §16](docs/DEVELOPMENT.md) 的真机联调清单逐项走通。

## 开发约定（摘要）

- `utils/store.js` 的对外函数是对外契约，改动会连锁影响页面，非必要不动。
- 时间统一 ISO8601 UTC 字符串；`entry_date` / `effective_from` 为 `YYYY-MM-DD`。
- 主键为 24 位 hex 字符串 `id`（等价旧云库 `_id`），前端无需字段映射。
- 管理端权限由服务端 `require_manager` 校验，前端只负责隐藏入口；草稿/归档模板预览仅管理员可读。
- 补录窗口为近 31 天（`utils/date.js` 与 `entries.py` 的 `BACKFILL_DAYS` 必须一致），服务端独立校验日期。
- `listTeamEntries` 由 `store.js` 自动翻页拉全（单次 1000 条，上限 5 万条），超限明确报错而不是静默截断。
- 管理端「应提交名单」按**全部已生效模板**的下发范围取并集，不再只看最新一个模板。
- 新增 action 必须同时在 `utils/store.js` 与 `server/app/handlers/` 注册，并补 `server/tests/test_contract.py`。
- Web 管理后台仅空间 owner/admin 或团队 owner/manager 可扫码登录；Web 令牌（`aud=web`）只能调用 `handlers.WEB_ACTIONS` 白名单，不能调用填报类 action。
- 每批次完成后同步更新 [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md)，状态、债务与未完成项不得只在对话中口头记录。
- 强制约束全文见 `CODEBUDDY.md`（禁止 `wx.cloud` / 云函数 / CloudBase 能力）。

完整约定、接口清单与回归检查表见 [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)。

## 无效文件清理结果

项目早期由 CloudBase 脚手架生成，这些文件与当前自有服务端架构方向相反，**已全部物理删除**（`git ls-files` 中不再存在）：

| 类别 | 路径 | 处理结果 |
|---|---|---|
| 云开发调用层 | `utils/cloud.js`、`utils/cloud-config.js` | 已删除 |
| 云环境/云函数 | `cloudbaserc.json`、`cloudfunctions/**`、`.cloudbase/container/debug.json` | 已删除 |
| 过时规则 | `rules/`、`codebuddy-plugin/` | 已删除（整目录） |
| **保留并改写** | `CODEBUDDY.md` | 已从 CloudBase 规则改写为**自有服务端开发约定**，是防止后续开发跑偏的关键入口，**勿删** |

`bash server/finish.sh` 现在是**纯验证脚本**，不再删除任何文件，只跑 8 项验证：依赖预检、`compileall`、`pytest`（含 action 契约对账）、`node --check`、残留引用/旧名称/死字段检索、首次启动配置自检、`ruff` + `mypy`（未安装开发依赖时跳过并提示）、Web 工作台 `vitest`（未执行 `npm ci` 时跳过并提示）。
