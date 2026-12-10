# MDY报数 · 开发文档

> 版本：2.3（自有服务器架构 + P16 虚拟支付）｜更新日期：2026-12-10
> 应用版本：`3.0.0`（`server/app/main.py` 的 `APP_VERSION`）｜项目状态与遗留台账：[`PROJECT_STATUS.md`](PROJECT_STATUS.md)
> 适用代码：小程序前端根目录 + `server/` 服务端工程。本文是技术契约唯一开发依据；`CODEBUDDY.md` 已改写为自有服务端开发约定（强制约束仍有效）；`rules/`、`codebuddy-plugin/` 为旧 CloudBase 脚手架残留，**已物理删除**（见 §14）。

---

## 0. 文档职责与阶段口径

### 0.1 文档职责（避免重复维护）

| 文档 | 唯一职责 | 不写什么 |
|---|---|---|
| `README.md` | 项目总览、快速开始、上线清单 | 不复述接口与表结构，只链接本文 |
| **`docs/DEVELOPMENT.md`（本文）** | **技术契约唯一事实源**：架构、接口契约、数据表、安全/回归清单、技术阶段口径 | 不写项目状态、待授权与遗留台账（见 `docs/PROJECT_STATUS.md`） |
| `docs/PROJECT_STATUS.md` | **项目状态唯一事实源**：阶段落地状态、挂起、技术债、遗留决策、未完成开发 | 不重复接口契约与表结构 |
| `server/README.md` | 服务端部署与运维：环境变量、迁移执行、容器、Web 构建 | 不重复接口契约 |
| `CODEBUDDY.md` | IDE 强制约束：禁止云开发、权限与口径红线 | 不写流程细节 |
| `docs/release/` | P16 发布边界、配置要求、验收清单与发布记录 | 不作为通用开发手册 |
| `docs/archive/` | 已冻结 / 已完成历史计划存档 | 不作为当前实现依据 |

**冲突处理**：文档间数字或命令不一致时，技术口径以本文与代码/脚本的实际行为为准，项目状态以 `docs/PROJECT_STATUS.md` 为准，并在同一轮修改中同步其余文档。

### 0.2 阶段编号口径

产品演进使用 **P** 编号，工程质量轮次使用 **G** 编号，二者不混用：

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
| P10 | 审计 / 通知日志归档与留存清理 | 已上线并核查：归档表 2、P10 作业在镜像与运行进程中、心跳成功；白名单决策、索引迁移、代码加固、真实 MySQL 测试、演练脚本与文档均已完成；索引迁移生产执行与 retention 生产首次实跑待授权窗口 |
| P11 | 首页 3 图 Banner 配置 | 开发收口完成：文档/契约/测试一致，`link_type` 收敛 `none/page`，响应体固化 `data.banners`；生产 Nginx `/marketing/` 反代待授权验收 |
| P12 | Banner Web 管理与曝光/点击统计 | 代码与测试已完成；生产表已存在，公网 Nginx `/marketing/` 反代待授权 |
| P13 | 套餐与席位基础设施（按空间订阅） | 已上线 |
| P14 | 平台套餐/订阅只读总览与订阅到期提醒 | 代码已完成；生产状态待只读核查（无新增表） |
| P15 | 个人微信收款码与人工审核 | **已停止**，由 P16 替代 |
| P16 | 微信小程序虚拟支付（Android + iOS Apple IAP） | 代码已完成；生产迁移、部署、远端推送、提审与真实扣款分别待授权 |
| G0 | 去重隔离与订阅授权 | 已交付 |
| G1 | 工程护栏（action 元数据 / 模板单一来源 / DB 集成 / 租户字段） | 已交付 |
| G2 | 质量加固（静态检查 / 前端测试 / 安全 / 细节治理 / 启动竞态） | 已交付 |

> 阶段落地状态、待授权项、技术债与遗留决策统一见 [`PROJECT_STATUS.md`](PROJECT_STATUS.md)；本表只保留与开发文档同步的阶段概览。

> 历史变更记录中的「工程护栏（P1）」「静态检查（P2）」等写法已统一改为 G1/G2；新增文档不得再用 P 编号表示工程质量任务。

### 0.3 命令与端口口径

- 服务端命令默认在 `server/.venv` 激活后执行，统一写 `python -m ...`；只有创建虚拟环境用 `python3 -m venv`。未激活 venv 的独立脚本块允许 `python3 -m ...`，但同一文档内不混写。
- 两种运行方式，端口不同：

| 方式 | 后端地址 | MySQL 宿主机端口 | 小程序 `DEV_BASE` |
|---|---|---|---|
| 本机直跑（`uvicorn`） | `127.0.0.1:8000` | 本机 MySQL `3306` | `http://127.0.0.1:8000` |
| Docker Compose | `127.0.0.1:8001` | `127.0.0.1:3307` | `http://127.0.0.1:8001` |

- 验证脚本统一称「`finish.sh` 8 项验证」，不写「8 项静态检查」（其中含单测与 Web 测试）。

---

## 1. 项目标识

| 项 | 值 | 说明 |
|---|---|---|
| 项目名称 | **MDY报数** | 小程序标题、登录页、开发者工具配置、应用卡、文档、API title 全部统一 |
| 小程序 AppID | `wx6359d33c631cec4d` | `project.config.json` |
| 架构 | 微信小程序 + FastAPI + MySQL 8 | 自有服务器，无云函数 / 无云开发 |
| 数据库名 | `jinribao` | 内部技术标识，沿用旧值以免牵动已配置的 `.env`；不对外展示 |
| logger / JWT issuer | `jinribao` / `jinribao-selfhosted` | 同上，属内部标识 |

**统一规则**：新增任何展示文案、标题、文档时一律使用「MDY报数」；内部标识（DB 名、logger、issuer、Storage key）保持稳定，不随展示名改动。

---

## 2. 架构与数据流

```
页面（pages/*）  ──调用──▶  utils/store.js  ──callApi──▶  utils/http.js
                                  │                            │
                           action + payload            wx.request POST
                                                      Authorization: Bearer
                                                            │
                                                            ▼
                                              server/app/main.py  /api
                                                            │
                                         auth.extract_uid(验签) → uid(openid)
                                                            │
                                         handlers.dispatch → HANDLERS[action]
                                                            │
                                         require_member / require_manager
                                                            │
                                                            ▼
                                     MySQL 8（server/app/db.py → PyMySQL）
```

关键抽象：`store.js` 把业务收敛为 `callApi(action, payload) -> data | throw`。**只要这个契约不变，页面层无需感知后端实现**。

登录链路另走 `/auth/login`（无需 token）：

```
wx.login → code → POST /auth/login → 服务端 jscode2session(AppID+AppSecret)
        → openid → 签发 JWT → 本地存 token → 之后所有 /api 带 Bearer
```

---

## 3. 目录结构

### 小程序（项目根）

| 路径 | 职责 | 改动约束 |
|---|---|---|
| `app.js` / `app.json` / `app.wxss` | 全局入口、页面注册、全局导航标题、主题变量入口 | 新增页面须注册 `app.json`；`app.wxss` 只负责导入样式模块 |
| `styles/` | 视觉设计系统：`tokens.wxss` 主题变量、`global/` 基础样式、`components/` 共享组件样式 | 页面展示颜色、阴影、圆角优先落 token；禁止在 JS 保存展示颜色 |
| `pages/` | 18 个页面：index（功能介绍）/ auth（登录注册）/ report（填报）/ records / profile / billing（套餐订阅）/ notification-settings（通知设置）/ stats（我的统计）/ team + login-confirm + admin 下 8 页（含 tasks） | 只做 UI 与交互 |
| `components/dynamic-form/` | 动态表单组件（按模板 fields 渲染） | 字段契约见 §6 |
| `utils/store.js` | 按需封装业务 action + `getActiveTemplate` / `getEffectiveTemplates` / `inScope` + `listTeamEntries` 自动翻页 | 服务端 68 个 action 签名冻结 |
| `utils/http.js` | `wx.request`、Bearer、401 拦截、token 存储（含内存兜底） | 传输层唯一入口 |
| `utils/session.js` | 登录、上下文 `loadContext()`、团队/空间切换、退出、401 钩子 | 本地只存 token、openid 与当前 team_id |
| `utils/config.js` | `RELEASE_BASE` / `DEV_BASE` / 超时 | 上线前必改 |
| `utils/date.js` / `stats.js` / `validator.js` | 日期（含 `BACKFILL_DAYS` 补录窗口）、统计聚合、表单校验（纯前端） | 无网络调用；改 `BACKFILL_DAYS` 必须同步服务端 |
| `project.config.json` | 开发者工具配置、`packOptions.ignore` 打包排除 | 后端/文档目录必须排除 |

### Web 管理后台（`web/`）

| 路径 | 职责 |
|---|---|
| `web/` | Vue 3 管理后台（Vite + TS + Element Plus + Pinia），与 API 同域部署；含工作台/组织/模板/任务/数据/报表/分析/通知记录/审计/Banner/套餐与席位 |
| `web/src/utils/storage.ts` | token / 工作空间 / 团队本地存储键与统一清理 |

### 服务端（`server/`）

| 路径 | 职责 |
|---|---|
| `app/main.py` | FastAPI：`/auth/login`、`/auth/web/*`、`/api`、`/api/export/entries`、`/api/export/report`、`/marketing/*`、`/pay/wechat/notify`、`/health` |
| `app/auth.py` | `code2session`、小程序/Web 双 aud JWT 签发/验签、`extract_claims` |
| `app/config.py` | 环境变量集中读取 + 启动时密钥校验 |
| `app/db.py` | 连接、24 位 hex 主键、JSON 列序列化、标识符白名单 |
| `app/handlers/` | `common.py` + 14 个业务模块 + `registry.py`（68 个 action 元数据与派生白名单）+ `__init__.py` 门面（导出 68 个 action 与 `WEB_ACTIONS`） |
| `app/services/expected.py` | 应提交口径唯一实现（任务优先，无任务回退模板范围） |
| `app/services/org.py` | 组织与权限唯一实现（空间/部门/有效角色/读写判定） |
| `app/services/wechat.py` | access_token 内存缓存 + 无限制小程序码（P5）+ 订阅消息发送（P6）+ P16 支付签名、查单、发货回执与消息验签解密 |
| `app/services/notify.py` | 五类通知、订阅设置、`INSERT IGNORE` 去重与投递状态（P6 / P14） |
| `app/services/scheduler.py` | 调度作业定义、统一 cron 注册（`CronJobSpec` / `register_cron_job`）、时区自检与 `parse_hm` / `with_conn` 公共工具（P6）；应用内启动入口 |
| `app/services/retention.py` | P10 审计/通知日志归档与留存清理：超期写入归档表后批量删除主表，幂等可重跑 |
| `app/scheduler_worker.py` | 独立调度进程入口 `python -m app.scheduler_worker`，阻塞式调度 + 优雅停止（P6）；全部 cron 经统一封装显式使用 `SCHEDULER_TZ`；P16 每 5 分钟查单与补发；compose scheduler 容器独立运行 |
| `app/services/export.py` | 团队日报 Excel 导出（openpyxl write_only，上限 5 万行） |
| `app/services/report_export.py` | B3 报表导出：团队周期（汇总/每日/成员/字段/质量/异常）、个人统计、空间/部门排行、横向对比快照；口径复用 dataset/metrics/personal/compare |
| `app/services/template_diff.py` | B4 模板版本 Diff 与字段字典（纯函数）：字段/元信息差异、跨模板冲突检测；权限与数据加载在 `handlers/templates.py` |
| `app/services/billing.py` | P13 套餐与订阅单点实现：生效套餐、权益、席位用量（空间内活跃成员去重）与席位校验 |
| `app/services/billing_orders.py` | P16 虚拟支付订单：支付签名下单、平台状态驱动发货/关闭/退款、每 5 分钟查单、首次订阅基线与权益重放 |
| `app/init_db.py` | 按 `sql/schema.sql` 幂等建表 |
| `sql/schema.sql` | 27 张表 DDL + 唯一索引；增量迁移见 `sql/migrate_p2_report_tasks.sql`、`migrate_p3_analysis.sql`、`migrate_p4_workspaces.sql`、`migrate_p5_web_tickets.sql`、`migrate_p6_notifications.sql`、`migrate_p6_heartbeat.sql`、`migrate_p7_notify_scope.sql`、`migrate_p8_analysis_workspace.sql`、`migrate_p9_analysis_comparisons.sql`、`migrate_p10_log_archive.sql`、`migrate_p10_heartbeat_metrics.sql`、`migrate_p11_home_banners.sql`、`migrate_p12_banner_stats.sql`、`migrate_p13_billing.sql`、`migrate_p16_virtual_payment.sql` |
| `tests/test_contract.py` / `test_baseline.py` / `test_org.py` / `test_web_auth.py` / `test_web_actions.py` / `test_notify.py` / `test_compare.py` / `test_stats.py` / `test_report_export.py` / `test_template_diff.py` / `test_billing.py` / `test_billing_orders.py` | action 对账、基线回归、P4 隔离、P5 扫码登录与导出、P6 通知去重与监控、B1 横向对比、B2 个人统计、B3 报表导出、B4 模板 Diff/字段字典、P13 套餐状态与席位校验、P16 支付签名/状态/发货/退款与权益重放 |
| `.env.example` | 环境变量模板（**真实 `.env` 不入库**） |

---

## 4. 接口契约

### 4.1 端点

| 端点 | 方法 | 鉴权 | 请求 | 响应 |
|---|---|---|---|---|
| `/auth/login` | POST | 无 | `{"code": "<wx.login code>"}` | `{"ok":true,"data":{"token","openid"}}`（团队上下文由 `getMyMember`/`getTeam` 取，登录端点不返回 `hasTeam`） |
| `/auth/web/ticket` | POST | 无 | — | `{"ok":true,"data":{"ticket","qrcode","expiresIn":300}}`；失败时 `ok:false` + 安全文案 |
| `/auth/web/ticket/status` | POST | 无 | `{"ticket":"32位hex"}` | `{"ok":true,"data":{"status":"pending/confirmed/consumed/expired"}}`；确认后一次性返回 `token`（aud=web）与 `workspaces` |
| `/auth/web/refresh` | POST | Bearer `aud=web` | — | `{"ok":true,"data":{"token","expiresIn"}}` |
| `/api` | POST | `Authorization: Bearer <JWT>` | `{"action":"...", ...payload}` | `{"ok":true,"data":...}` 或 `{"ok":false,"message":"..."}` |
| `/api/export/entries` | POST | Bearer（小程序或 Web） | `{"teamId","startDate","endDate","templateId?"}` | xlsx 二进制流（`Content-Disposition: attachment`） |
| `/api/export/report` | POST | Bearer（小程序或 Web） | `{"type":"team/personal/ranking/compare", ...}` | xlsx 二进制流；类型与参数见 §4.3 报表导出 |
| `/marketing/home-banners` | GET | 无 | — | `{"ok":true,"data":{"banners":[...]}}`；启用中、上下线窗口内、最多 3 条；公开字段仅 `id/slot/title/description/image_url/link_type/link_value/is_ad` |
| `/marketing/banner-events` | POST | 无 | `{"bannerId","event":"impression/click"}` | `{"ok":true,"data":{"tracked":true/false}}`；失败静默，不落用户标识 |
| `/health` | GET | 无 | — | `{"ok":true,"service":"jinribao","version":"3.0.0"}` |
| `/internal/scheduler/health` | GET | `X-Internal-Token` | — | 每个 job 的 `id` / `next_run_at` / `tz` / `last_status` / `last_run_at`，附 `duration_ms`、归档计数与 `alerts`；仅内网调用 |
| `/pay/wechat/notify` | GET / POST | 微信消息签名 | GET 验证 echostr；POST 为安全模式加密 XML | GET 原样返回 echostr；POST 返回 XML `ErrCode`，失败允许平台重试 |

**错误语义**：`401` = 登录过期（前端 `http.js` / `web/src/api/client.ts` 清 token 并回登录态）；业务错误用 HTTP 200 + `ok:false` + `message`；Web 令牌调用非白名单 action 返回「Web 端无权调用该操作」；服务异常用 HTTP 500 + 通用文案，不回传堆栈。

> **P11 运营配图要求**：`image_url` 必须是 HTTPS（非 HTTPS 后端拒绝、前端回落兜底卡）；建议 16:9、单张 ≤200KB、jpg/png/webp。未配置图片时小程序展示渐变兜底卡而非空白位，"首页 3 图"以运营在 Web 后台完成 3 条配图为准。当前 `link_type` 仅支持 `none`（不跳转）与 `page`（站内 `/pages/` 路径）；`web` / `contact` 未实现，如需支持另立需求。

### 4.2 68 个业务 action

action 元数据集中在 `app/handlers/registry.py`：每个 action 声明所属模块、Web 端是否可用、是否写操作与用途摘要；`HANDLERS`、`WEB_ACTIONS`、`MINI_ONLY_ACTIONS` 均由元数据派生，导入时校验两向一一对应（已注册未声明、已声明未实现都会启动即报错）。下表与元数据表必须同步。

权限列说明：**登录** = 只需有效 JWT；**成员** = `require_member`（含空间管理员/部门负责人）；**写成员** = `require_writer`（拒绝 viewer）；**管理员** = `require_manager`；**空间管理员** = 空间 owner/admin；**本人** = 按 JWT 身份过滤本人数据。

| 分组 | action | 前端函数 | 说明 | 权限 |
|---|---|---|---|---|
| 团队 | `createTeam` | `store.createTeam(name, memberName, workspaceId?, departmentId?)` | 创建团队并成为 owner；不传空间则自动建独立空间，一人可多团队 | 登录 |
| 团队 | `findTeam` | `store.findTeamByCode(code)` | 按邀请码查团队 | 登录 |
| 团队 | `joinTeam` | `store.joinTeam(teamId, memberName)` | 加入团队，自动补空间成员；退出后重加入复用原行 | 登录 |
| 团队 | `getTeam` | `store.getTeam(teamId)` | 团队详情 | 成员 |
| 团队 | `updateTeamConfig` | `store.updateTeamConfig(teamId, config)` | 团队配置 / 调整所属部门 | 管理员 / 空间管理员 |
| 成员 | `getMyMember` | `store.getMyMember(teamId?)` | 我的成员资料（可指定团队）；附加 workspace 与 effective_role | 登录 |
| 成员 | `listMembers` | `store.listMembers(teamId)` | 成员列表（过滤已退出） | 管理员 / 空间管理员 |
| 成员 | `updateMember` | `store.updateMember(id, patch)` | 改姓名/角色/状态/部门；空间管理员不得改团队 owner | 管理员 / 空间管理员 |
| 成员 | `removeMember` | `store.removeMember(id)` | 软移除（`status=disabled` + `left_at`） | 管理员 / 空间管理员 |
| 模板 | `listTemplates` | `store.listTemplates(teamId)` | 全部模板（含草稿） | 成员 |
| 模板 | `getTemplate` | `store.getTemplate(id)` | 模板详情；**草稿/归档仅管理员**，已发布对成员开放 | 成员 / 管理员 |
| 模板 | `listPublishedTemplates` | `store.listPublishedTemplates(teamId)` | 已发布模板 | 成员 |
| 模板 | `createDraft` | `store.createDraft(payload)` | 新建草稿（**服务端强制 `status=draft`**） | 管理员 |
| 模板 | `updateTemplateRow` | `store.updateTemplateRow(id, patch)` | 编辑 / 停用为 archived | 管理员 |
| 模板 | `deleteTemplateRow` | `store.deleteTemplateRow(id)` | 删除草稿 | 管理员 |
| 模板 | `nextVersion` | `store.nextVersion(teamId, templateId)` | 取下一版本号 | 管理员 |
| 模板 | `publishTemplate` | `store.publishTemplate(id)` | 发布：团队行加锁 + 冲突时顺延版本号 + 归档旧版 + 冻结快照 + 写审计；保留草稿设定的 `effective_from` | 管理员 |
| 模板 | `diffTemplateVersions` | `callApi('diffTemplateVersions', {baseId, targetId})` | 同一模板两版本 Diff：字段新增/删除/修改（类型、必填、单位、统计口径、选项、校验等）+ 元信息；Web 模板中心抽屉 | 管理员 |
| 模板 | `getTemplateFieldDictionary` | `callApi('getTemplateFieldDictionary', {teamId})` | 跨模板字段字典：使用模板/版本数，类型/名称/单位/统计口径/分析分类冲突提示；Web 模板中心抽屉 | 管理员 |
| 录入 | `getMyEntry` | `store.getMyEntry(teamId, date)` | 指定日期录入（含补录） | 本人 |
| 录入 | `saveEntry` | `store.saveEntry(payload)` | 幂等 upsert（唯一键见 §6）；`entry_date` 服务端校验 31 天补录窗口 | 成员 |
| 录入 | `listMyEntries` | `store.listMyEntries(teamId, limit)` | 我的历史录入 | 本人 |
| 录入 | `listTeamEntries` | `store.listTeamEntries(teamId, from, to)` | 团队区间录入；服务端 `page`/`pageSize` 分页，`store.js` 自动翻页拉全 | 管理员 |
| 任务 | `createReportTask` | `store.createReportTask(payload)` | 基于已发布模板创建任务，快照 scope/version | 管理员 |
| 任务 | `listReportTasks` | `store.listReportTasks(teamId, status)` | 任务列表（可按 active/closed 过滤） | 管理员 |
| 任务 | `getReportTask` | `store.getReportTask(id)` | 任务详情 | 管理员 |
| 任务 | `getReportTaskStatus` | `store.getReportTaskStatus({teamId, taskId?, date?, from?, to?})` | 应提交口径 + 任务状态机 + 未提交名单；单日/区间通用 | 管理员 |
| 任务 | `closeReportTask` | `store.closeReportTask(id)` | 关闭任务（幂等） | 管理员 |
| 分析 | `listAnalysisMetrics` | `store.listAnalysisMetrics(teamId)` | 指标注册表（6 个）| 管理员 |
| 分析 | `listAnalysisRules` | `store.listAnalysisRules(teamId)` | 规则定义（3 条，含阈值）| 管理员 |
| 分析 | `runAnalysis` | `store.runAnalysis({teamId, from, to})` | 幂等执行：指标 + 规则 + 报告落库（小程序 / Web 均可） | 管理员 |
| 分析 | `retryAnalysisTask` | `store.retryAnalysisTask(id)` | 失败/中断任务原任务重试，不产生新报告（小程序 / Web 均可） | 管理员 |
| 分析 | `listAnalysisTasks` | `store.listAnalysisTasks(teamId, limit)` | 分析任务列表 | 管理员 |
| 分析 | `getAnalysisTask` | `store.getAnalysisTask(id)` | 任务 + 结果 + 发现明细 | 管理员 |
| 分析 | `listAnalysisFindings` | `store.listAnalysisFindings(taskId)` | 指定任务的规则发现 | 管理员 |
| 分析 | `getAnalysisOverview` | `store.getAnalysisOverview(teamId)` | 最近结果 + 任务 + 注册表（分析页首屏）| 管理员 |
| 对比 | `runAnalysisCompare` | `store.runAnalysisCompare({workspaceId, from, to, departmentId?, teamIds?})` | 多团队横向对比：逐团队复用 `engine.run`，按范围/周期/规则版本幂等（Web 分析页） | 空间管理员 / 部门负责人 |
| 对比 | `getAnalysisCompare` | `store.getAnalysisCompare(id)` | 对比详情与逐团队指标快照 | 空间管理员 / 部门负责人 |
| 对比 | `listAnalysisComparisons` | `store.listAnalysisComparisons(workspaceId, limit?)` | 对比记录列表；部门负责人只看本部门子树 | 空间管理员 / 部门负责人 |
| 统计 | `getMyStats` | `store.getMyStats(teamId, from, to)` | 本人应提交/已提交天数、提交率、逾期、补录、连续天数与数值字段日趋势（小程序统计页） | 成员 / 本人 |
| 审计 | `log` | `store.logAction(teamId, action, ...)` | 上报审计，失败不阻断主流程 | 成员 |
| 空间 | `listMyWorkspaces` | `store.listMyWorkspaces()` | 我的空间 + 各自可见团队 | 登录 |
| 空间 | `switchWorkspace` | `store.switchWorkspace({teamId?, workspaceId?})` | 切换上下文：返回 workspace/Role/team/member/teams/departments | 登录 |
| 空间 | `createWorkspace` | `store.createWorkspace(name, memberName, teamName?)` | 建空间并成为 owner，可同时建首个团队 | 登录 |
| 空间 | `updateWorkspace` | `store.updateWorkspace(workspaceId, patch)` | 改名称 / config | 空间管理员 |
| 空间 | `listWorkspaceMembers` | `store.listWorkspaceMembers(workspaceId)` | 空间成员列表（含部门） | 空间管理员 |
| 空间 | `updateWorkspaceMember` | `store.updateWorkspaceMember(workspaceId, id, patch)` | 改空间角色 / 部门 / 状态；不能停用自己或空间 owner | 空间管理员 |
| 部门 | `listDepartments` | `store.listDepartments(workspaceId)` | 部门树（≤3 级） | 成员 |
| 部门 | `createDepartment` | `store.createDepartment(workspaceId, name, parentId?, leaderUid?)` | 新建部门 | 空间管理员 |
| 部门 | `updateDepartment` | `store.updateDepartment(workspaceId, id, patch)` | 改名 / 换上级 / 负责人 / 停用；移动校验深度与环路 | 空间管理员 |
| Web | `confirmWebLogin` | `store.confirmWebLogin(ticket)` | 小程序确认扫码登录；空间 owner/admin 或团队 owner/manager，票据一次性 | 小程序 token + 管理权限 |
| Web | `getWorkspaceOverview` | `callApi('getWorkspaceOverview', {workspaceId})` | 工作台汇总：今日应提交/已提交/提交率、未提交、活跃任务、7 天趋势、近 7 天异常 | 团队 owner/manager 或空间 owner/admin |
| Web | `listAuditLogs` | `callApi('listAuditLogs', {...})` | 审计分页；`workspace_id` 强制过滤，`LIMIT/OFFSET` 参数化 | 团队 owner/manager 或空间 owner/admin |
| Banner | `listHomeBanners` | `callApi('listHomeBanners')` | 管理端读取固定 3 个位置（含下线），不含 `created_by` | 任一工作空间 owner/admin（含空间所有者） |
| Banner | `saveHomeBanner` | `callApi('saveHomeBanner', {...})` | 按 slot 幂等保存；校验 HTTPS 图片、跳转类型、定时窗口并写审计 | 任一工作空间 owner/admin（含空间所有者） |
| Banner | `getBannerStats` | `callApi('getBannerStats', {from,to,bannerId?})` | 按日返回曝光/点击/点击率与分 Banner 汇总；区间 ≤366 天 | 任一工作空间 owner/admin（含空间所有者） |
| Banner | `trackBannerEvent` | 小程序 `banners.trackImpressions/trackClick` | 曝光/点击匿名上报；非法参数与不存在的 Banner 静默丢弃 | 无需登录（公开端点） |
| 套餐 | `getWorkspaceBilling` | `callApi('getWorkspaceBilling', {workspaceId})` | 只读返回当前套餐、订阅状态、席位用量、权益、可购套餐与虚拟支付配置状态 | 空间 owner/admin 或团队 owner/manager |
| 套餐 | `listBillingPlans` | `callApi('listBillingPlans', {})` | 只读返回全局套餐目录（含停用）与各套餐使用空间数、可选权益编码 | 平台管理员（`PLATFORM_ADMIN_UIDS`） |
| 套餐 | `listWorkspaceSubscriptions` | `callApi('listWorkspaceSubscriptions', {status,planCode,keyword,page,pageSize})` | 只读跨空间订阅总览：空间、套餐、状态、席位、到期与剩余天数 | 平台管理员 |
| 订单 | `listBillingOrders` | `callApi('listBillingOrders', {workspaceId?,status?,keyword?,page,pageSize})` | 只读空间级或平台级虚拟支付订单分页；空间级需 owner/admin | 空间 owner/admin 或平台管理员 |
| 订单 | `createBillingOrder` | `callApi('createBillingOrder', {workspaceId,planCode,months,loginCode})` | 小程序创建 `pending` 订单并返回 `wx.requestVirtualPayment` 签名参数；月数仅 1/3/6/12 | 小程序令牌 + 空间 owner/admin |
| 订单 | `getBillingOrder` | `callApi('getBillingOrder', {orderId})` | 小程序轮询本人订单的服务端发货/退款状态，不触发权益写入 | 小程序令牌 + 下单本人 |
| 通知 | `getSubscribeTemplates` | `store.getSubscribeTemplates()` | 返回服务端已配置的模板 ID，小程序订阅授权唯一来源 | 登录 |
| 通知 | `getNotificationSettings` | `store.getNotificationSettings(teamId?)` | 本人在当前空间的五类订阅开关与模板配置状态（通知设置页） | 登录 / 本人 |
| 通知 | `saveNotificationSettings` | `store.saveNotificationSettings(teamId, settings)` | 记录小程序授权结果；服务端只写本人，不接收客户端 user_id | 登录 / 本人 |
| 通知 | `listNotificationLogs` | `callApi('listNotificationLogs', {...})` | 通知投递分页（sent/skipped/failed 与原因，Web 通知记录页） | 空间 owner/admin |
| 监控 | `getRuntimeMonitor` | `callApi('getRuntimeMonitor', {workspaceId, windowDays})` | 近 N 天分析成功率/平均耗时、通知汇总、调度器状态 | 空间 owner/admin |

> **公开接口**（不走 `/api`、不带 JWT）：`GET /marketing/home-banners` 返回首页 3 图 Banner（启用中、上下线窗口内、最多 3 条）；`POST /marketing/banner-events` 接收 `{bannerId, event: impression|click}` 的匿名埋点，只累加 `banner_daily_stats`，不落用户标识、IP 或设备信息，单 IP 每分钟限流，任何失败都静默返回 `tracked:false`。字段与查询见 `services/home_banners.py`；小程序 `utils/banners.js` 负责 5 分钟本地缓存、兜底内容、每 Banner 每会话一次曝光与点击上报，接口失败不会让首页出现空白位。
> **纯前端判定**（不产生独立网络请求，不在 `HANDLERS` 注册表中）：
> `getEffectiveTemplates()` 取全部已生效的 published 模板（按生效日 → 版本降序）；
> `getActiveTemplate()` 从中取第一个命中成员 `inScope` 的（成员端一天一条记录）；
> 管理端「应提交名单」不再由客户端计算，统一调用服务端 `getReportTaskStatus`。
> `listTeamEntries` 虽是一个 action，但 `store.js` 会按 1000 条/页循环调用直到拉全（上限 50 页，超限抛错）。
> 已删除的 `listEntriesByUser` 前端零调用，后端亦未迁移；新增 action 必须前后端成对注册并更新 `tests/test_contract.py` 的期望集合。
> **有效角色优先级**（`services/org.py` 单点实现）：团队 owner/manager > 空间 owner/admin > 部门负责人（按 `manager` 计）> 团队/空间 member/viewer。`require_writer` 拒绝 viewer；空间管理员即使不是团队成员也可读写其空间内团队，但**不能修改/移除团队 owner**。
> **跨空间隔离**：请求携带的 `teamId` 必须属于当前用户可访问的空间；列表查询在 `team_id` 外追加 `workspace_id`，写入的 `workspace_id` 由服务端按团队反查。

### 4.3 报表导出（B3）

`POST /api/export/report`，请求体 `type` 决定报表，均返回 xlsx 二进制流；不新增 action/表，权限与口径复用现有服务：

| type | 参数 | 内容 | 权限 |
|---|---|---|---|
| `team` | `teamId`、`startDate`、`endDate` | 6 个 Sheet：汇总、每日、成员统计、字段（求和/均值）、数据质量、异常发现（最近一次成功分析） | `require_manager(teamId)` |
| `personal` | `teamId`、`startDate`、`endDate` | 成员统计：应提交/已提交天数、提交率、逾期、补录、当前/最长连续 | `require_manager(teamId)` |
| `ranking` | `workspaceId`、`startDate`、`endDate`、`departmentId?` | 汇总 + 团队排行（按提交率降序，null 置底） | `compare.resolve_ranking_scope`（空间管理员/部门负责人） |
| `compare` | `comparisonId` | 已生成对比记录的汇总与逐团队快照，不触发新分析 | `compare.get_view` |

口径约束：`team` 复用 `dataset.load_dataset` + `metrics.compute` + `personal.compute_members_stats`；`ranking` 复用 `dataset/metrics`；`compare` 直接读取 B1 快照。空分母保持 null 并显示「数据不足」，Excel 中不补零。Web 入口为「报表中心」`/reports`，通过 `ExportButton` 的 `endpoint="/api/export/report"` 调用。日期范围口径：Web 数据中心日报明细默认最近 90 天（含今天），记录数与展开行数上限 5 万；团队周期报表、个人统计明细、空间/部门排行最多导出 180 天（含首尾），横向对比使用已生成对比记录的周期。

### 4.4 模板版本 Diff 与字段字典（B4）

两个只读 action，均要求团队管理员，Web 令牌可用：

| action | 参数 | 返回 | 说明 |
|---|---|---|---|
| `diffTemplateVersions` | `baseId`、`targetId` | `{base,target,meta,added,removed,modified,unchangedCount,summary}` | 校验同团队 + 同 `template_id`；字段属性覆盖名称、类型、必填、单位、统计口径、选项、分析分类、提示文案、所属分组、校验范围；元信息覆盖名称、录入模式、生效日期、状态、适用范围 |
| `getTemplateFieldDictionary` | `teamId` | `{teamId,templateCount,fieldCount,conflictFieldCount,conflictCount,fields}` | 按 `fieldKey` 聚合全部版本；`versions` 记录模板/版本/状态；冲突检测类型、名称、单位、统计口径、分析分类 |

实现分层：`services/template_diff.py` 为纯函数（无 DB/权限），`handlers/templates.py` 负责加载行与 `require_manager`。Web 模板中心顶部「版本对比」「字段字典」抽屉；不新增表、不改模板写入流程。

---

## 5. 登录与鉴权

| 环节 | 实现 | 位置 |
|---|---|---|
| 取 code | `wx.login` | `utils/session.js` `login()` |
| 换 openid | 服务端 `jscode2session` GET 微信接口 | `server/app/auth.py` `code2session()` |
| 签发 | HS256 JWT，`sub=openid`、`iss`、`iat`、`exp`（默认 30 天） | `auth.issue_token()` |
| 本地存储 | `auth_token` / `auth_openid`（Storage 失败时内存兜底） | `utils/http.js` / `session.js` |
| 每次请求 | `Authorization: Bearer <token>` | `utils/http.js` `request()` |
| 验签注入 | 小程序 `extract_uid()` / Web `extract_claims()` → `dispatch(conn, uid, event)` | `server/app/main.py` |
| 过期处理 | 401 → 清 token → `signOut()` → 页面回登录态 | `http.js` + `session.js` + `web/src/api/client.ts` |

**AppSecret 与 `JWT_SECRET` 只允许出现在服务端环境变量，绝不进小程序包。**

### Web 扫码登录（P5）

1. Web 调 `/auth/web/ticket`，服务端生成 32 位 hex 一次性 ticket（5 分钟）并调用 `wxa/getwxacodeunlimit` 返回 PNG data URL。
2. 小程序扫码进入 `pages/login-confirm/login-confirm`，展示「网页端请求登录」；用户点「确认登录」调用 `confirmWebLogin`。
3. 服务端校验空间 owner/admin 或团队 owner/manager 权限，把 ticket 置为 `confirmed` 并记录可管理的空间快照。
4. Web 每 1.5 秒轮询 `/auth/web/ticket/status`；看到 `confirmed` 时在同一事务内把 ticket 置为 `consumed` 并签发 `aud=web` 令牌（默认 12 小时）。
5. 之后每个 `/api` 请求仍按数据库实时校验团队 owner/manager 或空间 owner/admin，**不信任令牌内嵌的空间列表**。
6. 登录后可完成：工作台、组织（空间/部门/团队/团队成员）、模板（字段设计器/JSON 源码）、任务、数据导出、报表中心、首页 Banner（3 位编辑/上下线/排序/定时/预览/曝光点击统计）、分析执行/重试/横向对比、通知记录、审计。

- 小程序令牌 `aud=mini`（30 天）与 Web 令牌 `aud=web`（12 小时）互不通用；P5 之前签发、没有 `aud` 的旧令牌按 `mini` 处理。
- Web 令牌只能调用 `server/app/handlers/registry.py` 的 `WEB_ACTIONS` 白名单；`saveEntry` / `getMyEntry` / `listMyEntries` / `log` / `confirmWebLogin` 一律拒绝。
- Web 白名单包含团队成员管理（`listMembers` / `updateMember` / `removeMember`）、分析执行与重试（`runAnalysis` / `retryAnalysisTask`）与通知记录（`listNotificationLogs`），权限仍由服务端 `require_manager` / `require_workspace_role` 实时校验。
- CORS 只放行 `WEB_ORIGIN`（默认 `https://api.modouyu.top`）与本地 `5173`，不使用 `*`。

### 消息通知与调度（P6）

- **五类通知**：`daily_remind`（每日填报）、`due_remind`（截止前 N 分钟）、`missing_remind`（当日未提交）、`anomaly_alert`（分析 warning/critical）、`subscription_expiry`（套餐到期前 7 天，通知空间 owner/admin，P14）。
- **模板 ID 可配置**：`WX_TMPL_*` 环境变量为空时只写 `notification_logs`（`status=skipped`），不调用微信；配置后自动生效，无需改代码。
- **订阅授权**：小程序在「提交」点击的同步链路里调用 `wx.requestSubscribeMessage`（异步请求之后再调用会被微信判定为非法触发），只对已配置模板的类型弹窗；微信单次最多 3 个模板，超过不做拆分会导致整次失败，因此按优先级分批、每次点击只弹一组并按团队轮换（`notify_batch_<teamId>` 记录游标），连续提交即可覆盖全部类型；拒绝、取消或低版本基础库均不阻断提交。授权结果写入 `notification_settings`。
- **去重**：`notification_logs` 唯一键 `uk_notify_dedupe(user_id, notify_type, scope_key, period_key)`，`INSERT IGNORE` 抢键；`scope_key` 取团队 id（无团队时取空间 id），同一用户在不同团队各发各的，不会互相吞通知；手工重跑或迁移期双跑时同一用户同一团队同一周期仍只发送一次。
- **调度**：由独立 `scheduler` 容器执行（`python -m app.scheduler_worker`，`SCHEDULER_ENABLED=1`），Web 进程固定 `SCHEDULER_ENABLED=0`，避免 gunicorn 多 worker 重复触发。每日提醒与未提交提醒用 cron，截止提醒每 5 分钟扫描（`due_time - REMIND_BEFORE_MINUTES` 至 `due_time` 之间）；套餐到期提醒每日 `SUBSCRIPTION_REMIND_TIME`（默认 10:00）扫描未来 7 天内到期的订阅，按「用户 + 空间 + 截止日期」去重；P16 `p16_virtual_payment_sync` 每 5 分钟按 `PAY_QUERY_BATCH_SIZE` 查单与补发，失败只延后重试；P10 日志归档清理在 `RETENTION_RUN_TIME` 按 `AUDIT_LOG_RETENTION_DAYS` / `NOTIFICATION_LOG_RETENTION_DAYS` 执行，超期先写入归档表再删除主表，单批 `RETENTION_BATCH_SIZE` 行（范围 1～500）、中途失败可重跑；删除前校验归档表已存在全部选中 id（防 `INSERT IGNORE` 吞掉结构漂移错误导致未归档却删除），统计值用 INSERT IGNORE 实际受影响行数；`RETENTION_DRY_RUN=1` 只统计不写不删，供演练与首次生产观察。所有 cron 作业统一经 `CronJobSpec` / `register_cron_job` 注册，`fixed` 模式显式使用 `SCHEDULER_TZ`；启动时 `validate_job_timezones` 校验 `next_run_time`（未启动时回退 trigger）时区并写 `scheduler_tz_check` 心跳，`SCHEDULER_CRON_TZ_MODE=legacy` 仅用于回滚，`SCHEDULER_TZ_FAIL_FAST=1` 可直接 fail-fast。启停：`docker compose up -d scheduler` / `docker compose stop scheduler`，日志 `docker compose logs -f scheduler`。
- **异常预警**：分析成功后扫描 findings，仅 warning/critical 触发，发给团队 owner/manager 与空间 owner/admin；通知失败只记日志，不影响分析结果。
- **心跳**：调度进程每 60s 刷新 `scheduler_heartbeats`（每作业一行，含 `next_run_at` 与执行结果）；Web 端 `getRuntimeMonitor` 在进程内调度未启动时读该表，`updated_at` 超过 180s 未刷新即判定「心跳超时」。心跳表为空时显示「已关闭」。
- **运行监控**：`getRuntimeMonitor` 统计近 N 天分析成功率/平均耗时、通知 sent/skipped/failed 与调度器下次执行时间，Web 工作台内嵌展示。

---

## 6. 数据模型

`server/sql/schema.sql`，MySQL 8 / utf8mb4。主键均为 24 位 hex 字符串 `id`（等价旧云库 `_id`），前端无需 `normalize`。

| 表 | 关键字段 | 约束 / 索引 |
|---|---|---|
| `workspaces` | `workspace_code`（`W`+团队码 / `W`+随机）、`name`、`owner_uid`、`config` JSON | `uk_workspaces_code` 唯一 |
| `departments` | `workspace_id`、`name`、`parent_id`、`parent_key`(生成列)、`depth`、`leader_uid`、`status` | `uk_dept_ws_parent_name(workspace_id,parent_key,name)` 唯一；`idx_dept_ws_parent`；`depth ≤ 3` |
| `workspace_members` | `workspace_id`、`user_id`、`name`、`role`(owner/admin/member/viewer)、`department_id`、`status`、`joined_at` | `uk_ws_member(workspace_id,user_id)` 唯一；`idx_ws_member_user` |
| `teams` | `team_id`(邀请码)、`workspace_id`、`department_id`、`name`、`owner_uid`、`config` JSON | `uk_teams_team_id` 唯一；`idx_teams_workspace` |
| `members` | `team_id`、`user_id`(openid)、`name`、`role`(owner/manager/member/viewer)、`department_id`、`status`、`left_at` | `uk_members_team_user(team_id,user_id)` 唯一 |
| `form_templates` | `team_id`、`workspace_id`、`template_id`、`version`、`fields` JSON、`scope` JSON、`effective_from`、`status`(draft/published/archived) | `uk_tpl_team_id_ver(team_id,template_id,version)` 唯一；`idx_tpl_workspace` |
| `daily_entries` | `team_id`、`workspace_id`、`user_id`、`entry_date`、`form_data` JSON、`status`(draft/submitted)、`template_version` | `uk_entry_team_user_date` 唯一（**saveEntry 幂等**）；`idx_entry_workspace_date` |
| `report_tasks` | `team_id`、`workspace_id`、`task_key`、`title`、`template_id`/`template_version`、`scope` JSON、`start_date`/`end_date`、`due_time`、`workdays_only`、`status`(active/closed) | `uk_task_team_key(team_id,task_key)` 唯一；`idx_task_workspace_status` |
| `analysis_metrics` | `metric_code`、`version`、`name`、`formula`、`description`、`status` | `uk_metric_code_ver(metric_code,version)` 唯一 |
| `analysis_rules` | `rule_code`、`version`、`level`、`condition_text`、`params` JSON（阈值）| `uk_rule_code_ver(rule_code,version)` 唯一 |
| `analysis_tasks` | `team_id`、`workspace_id`（服务端写入，P8）、`analysis_type`、`period_start`/`period_end`、`scope` JSON、`status`(running/success/failed)、`metric_version`、`rule_version`、`retry_count` | `uk_analysis_idem(team_id,analysis_type,period_start,period_end,rule_version)` 唯一（**幂等键**）；`idx_analysis_ws_time(workspace_id,created_at)` |
| `analysis_results` | `task_id`、`data_snapshot_time`、`metric_version`、`rule_version`、`execution_id`、`summary` JSON、`data_quality` JSON、`report_text` | `uk_result_task(task_id)` 唯一 |
| `analysis_findings` | `task_id`、`result_id`、`rule_code`、`level`、`finding_code`、`detail` JSON、`data_refs` JSON | `uk_finding_task_code(task_id,finding_code)` 唯一 |
| `analysis_comparisons` | `workspace_id`、`department_id`、`scope_hash`、`team_ids` JSON、`period_start`/`period_end`、`metric_version`、`rule_version`、`status`(running/success/partial/failed)、`summary` JSON、`data_snapshot_time`、`execution_id`、`request_by`、`error_message` | `uk_compare_idem(workspace_id,scope_hash,period_start,period_end,rule_version)` 唯一（**对比幂等键**）；`idx_compare_ws_time` |
| `audit_logs` | `workspace_id`、`team_id`(可空)、`actor`、`action`、`target_type`、`target_id`、`detail` JSON | `idx_audit_workspace_time`；`idx_audit_logs_created_at(created_at)`（P10 归档清理全局范围扫描走索引，低峰在线加） |
| `web_login_tickets` | `ticket`(32 位 hex)、`user_id`、`status`(pending/confirmed/consumed/expired)、`workspace_ids` JSON、`client_ip`、`created_at`/`expires_at`/`confirmed_at`/`consumed_at` | `uk_web_ticket(ticket)` 唯一；`idx_web_ticket_status(status,expires_at)` |
| `notification_settings` | `workspace_id`、`user_id`、`notify_type`、`enabled`、`updated_at` | `uk_notification_setting(workspace_id,user_id,notify_type)` 唯一 |
| `notification_logs` | `workspace_id`、`team_id`、`scope_key`（团队 id 优先，其次空间 id）、`user_id`、`notify_type`、`period_key`、`template_id`、`status`(pending/sent/skipped/failed)、`error_message`、`payload` JSON、`created_at`/`sent_at` | `uk_notify_dedupe(user_id,notify_type,scope_key,period_key)` 唯一；`idx_notify_ws_time(workspace_id,created_at)`；`idx_notification_logs_created_at(created_at)`（P10 归档清理全局范围扫描走索引，低峰在线加） |
| `audit_logs_archive` / `notification_logs_archive` | 与源表同列 + `archived_at`（迁入时间） | 主键与源表一致（可重跑）；`idx_*_archive_time(created_at)`；由每日调度作业按保留期迁移；**仅原生 SQL 访问，不纳入 `db.JSON_COLUMNS`** |
| `scheduler_heartbeats` | `job_id`、`job_name`、`next_run_at`、`last_run_at`、`last_status`(ok/failed)、`last_error`、`updated_at` | `uk_scheduler_job(job_id)` 唯一；`idx_scheduler_updated(updated_at)`；`updated_at` 超过 180s 未刷新视为调度未运行 |
| `home_banners` | `slot`(1..3)、`title`、`description`、`image_url`、`link_type`(none/page)、`link_value`、`sort`、`status`(active/inactive)、`is_ad`、`start_at`/`end_at`、`created_by` | `uk_home_banner_slot(slot)` 唯一（固定三图位）；`idx_home_banner_status_sort(status,sort)`；公开接口只返回启用中且在时间窗口内的记录 |
| `banner_daily_stats` | `banner_id`、`stat_date`(东八区 YYYY-MM-DD)、`impressions`、`clicks`；不存用户标识 | `uk_banner_stat_date(banner_id,stat_date)` 唯一（当日累加）；`idx_banner_stat_date(stat_date)` |
| `plans` | `code`、`name`、`seat_limit`(空=不限)、`features` JSON、`price_month`、`status`(active/inactive)、`sort` | `uk_plans_code(code)` 唯一；`idx_plans_status_sort`；种子 legacy/free/pro/enterprise |
| `workspace_subscriptions` | `workspace_id`、`plan_code`、`status`(active/trial/expired/suspended)、`seat_limit`(覆盖套餐)、`started_at`/`expires_at`/`trial_ends_at`、`source`(offline/manual/trial/wechat_virtual)、`note`、`created_by` | `uk_ws_subscription(workspace_id)` 唯一（一空间一条）；`idx_ws_subscription_plan`；无记录回退 free |
| `billing_orders` | `order_no`、`workspace_id`、`plan_code`/`plan_name`、`product_id`、`months`(1/3/6/12)、`unit_price_fen`/`total_amount_fen`/`paid_amount_fen`/`refund_amount_fen`、`status`(pending/delivered/refunded/closed)、`attach`、`env`(固定 0)、`provider_status`、`order_type`、平台单号、发货/退款/查单时间、`refund_exception`、`sync_error` | `uk_billing_order_no(order_no)` 与 `uk_billing_wx_order(wx_order_id)` 唯一；`idx_billing_order_ws`、`idx_billing_order_query`、`idx_billing_order_replay`；平台状态驱动，不做本地超时关闭 |
| `billing_subscription_baselines` | `workspace_id`、`snapshot` JSON（首次发货前订阅快照，NULL 表示无订阅）、`created_at` | `uk_billing_baseline_ws(workspace_id)` 唯一；整单退款后据此按支付时间重放剩余已发货订单 |

**套餐与席位（P13）**

- 一个工作空间只有一条订阅；P13 迁移把存量空间回填为 `legacy`（不限席位、全部权益），新建空间无订阅时回退 `free`。
- 实际状态由 `services/billing.resolve_status` 推导：`suspended`/`expired` 直接保留；`trial` 按 `trial_ends_at`（缺省回退 `expires_at`）判断；`active` 按 `expires_at` 判断，时间为空表示长期有效。
- 席位上限：空间 `seat_limit` 覆盖优先，其次套餐 `seat_limit`；两者都为空表示不限。席位用量按空间内各团队 `status='active'` 且 `left_at IS NULL` 的成员按 `user_id` 去重统计。
- `joinTeam` 在新增成员或退出后重新加入前调用 `billing.seat_error`：已占席用户直接放行，不限席位直接放行，否则达到上限时拒绝并返回可展示文案。创建团队自带的 owner 不在创建时额外校验席位（创建者通常已是空间成员），由后续 `joinTeam` 统一约束。
- 套餐与订阅在 Web 仅提供读取；权益 `features` 提供读取与 `has_feature` 判定，虚拟支付权益只由服务端发货或退款流程写入。

**微信小程序虚拟支付（P16）**

- 按月付道具一次性购买 **1 / 3 / 6 / 12 个月**，`buyQuantity=months`，不是自动续费；服务端按套餐月费整数分与月数计算订单金额，`PAY_PRODUCT_MAP` 将套餐 `code` 映射到已发布的月付道具 ID。
- Android 与 iOS 均调用 `wx.requestVirtualPayment`，iOS 由 **Apple IAP** 完成支付；小程序要求基础库支持虚拟支付，iOS 另需 iOS 15+、微信 8.0.68+ 且单笔不低于 1 元。
- Web 的套餐、订阅与订单全部只读；`createBillingOrder` / `getBillingOrder` 为小程序专属，后者只允许下单本人查询。前端支付成功回调只提示等待确认，不直接开通权益。
- 支付 `env` 在下单、查单和发货回执中固定为 `0`（现网）。公网消息推送地址为 `https://api.modouyu.top/pay/wechat/notify`，GET 验证签名，POST 验签并解密安全模式 XML。
- 本地状态机只有 `pending → delivered → refunded` 与 `pending → closed`。平台 `query_order.status` 为 **2/3/4 时发货、6 时关闭、8 时处理整单退款**；状态 2/3 发货后回执 `notify_provide_goods`，状态 4 表示平台已发货。其他状态保留并继续查单，绝不按本地超时时长关单。
- 独立 scheduler 的 `p16_virtual_payment_sync` 每 **5 分钟**查单与补发，单批由 `PAY_QUERY_BATCH_SIZE` 控制；网络或平台失败记录安全化 `sync_error` 并延后重试。
- 首次发货写入 `billing_subscription_baselines`，之后按支付时间重放该空间全部未退款已发货订单：有效订阅从原到期时间顺延，已过期或无订阅从该笔支付时间起算，来源为 `wechat_virtual`。
- 平台状态 8 且退款金额等于实付金额时才置为 `refunded` 并重算权益；部分退款或金额异常写入 `refund_exception`、`billing_refund_exception` 审计和错误日志告警，**保留权益**且不标记整单退款，等待人工核对。

**字段/时间契约（回归关键）**

- 时间统一 ISO8601 UTC 字符串（`2026-11-09T09:08:02.000Z`），与旧云函数 `new Date().toISOString()` 一致，保障 `records.js` 的「补录」判定。
- `entry_date` / `effective_from` 为 `YYYY-MM-DD` 字符串，字典序即区间序。
- JSON 列（`config` / `fields` / `scope` / `form_data` / `detail` / `workspace_ids`）由 `db.py` 自动序列化，读取时自动反序列化；新增 JSON 列必须同步 `db.JSON_COLUMNS`。
- **归档表访问决策（P10，已决）**：`audit_logs_archive` / `notification_logs_archive` 短期无读取入口，**仅允许原生 SQL 访问**，不纳入 `db.JSON_COLUMNS`（`detail` / `payload` 不会经 `row_to_dict` 自动反序列化），也不进入 `db._ALLOWED_TABLES`（`get_doc` / `insert` / `update` 拒绝归档表）。该决策由 `tests/test_contract.py::test_archive_tables_excluded_from_json_whitelist` 固化，防止「为白名单而白名单」。**若后续确定要做归档查询**，必须同步把两张归档表纳入 `db.JSON_COLUMNS` 并补 `detail` / `payload` 反序列化回归测试，契约测试与本文档同步更新。
- 字段新增 `statType`(none/sum/count/avg)、`unit`、`analysisCategory`；`aggregate` 由 `statType` 派生，二者不得出现不一致。
- 写入字段走白名单：客户端不能改写 `id`、`team_id`、`template_id`、`version`、`user_id`、`created_by` 等归属字段。

**填报任务与应提交口径（P2）**

- 模板回答「填什么」；任务回答「谁、哪天、什么时候前填」。
- 当日有覆盖该日期的 `active` 任务时：应提交 = 任务 `scope` 并集；`workdays_only=1` 的任务在周末不产生应提交人（不回退模板口径）。
- 当日没有任务时：回退到「所有已生效模板 `scope` 并集」；两种情况都只统计 `status='active'` 成员。
- 成员状态：`pending` 待提交 / `submitted` 已提交 / `late` 已逾期 / `backfilled` 已补录 / `closed` 已关闭；补录按提交时间换算东八区日期后与 `entry_date` 比较。
- 唯一实现：`server/app/services/expected.py` 的 `compute_expected_submitters`，handler 与小程序端不得另写一套统计口径。

**确定性分析引擎（P3）**

指标只允许在 `server/app/services/metrics.py` 实现一份，看板/报表/分析/导出后续必须复用：

| code | 名称 | 口径 | 空值行为 |
|---|---|---|---|
| `SUBMIT_RATE` | 提交率 | 应提交范围内已提交人次 / 应提交人次 | 分母为 0 → `null`，展示「数据不足」 |
| `SUBMIT_COUNT` | 已提交人数 | 每日应提交范围内 `status='submitted'` 去重人数，周期内累加为人次 | 无记录 → 0 |
| `EXPECTED_COUNT` | 应提交人数 | 每日 `expected_for_day` 结果累加成人次 | 无模板/任务 → 0 |
| `FIELD_SUM` | 数值字段合计 | 模板 `statType='sum'` 求和；`count` 字段输出计数 | 无有效样本 → `null`，不补零 |
| `FIELD_AVG` | 数值字段均值 | 字段求和 / 有效样本数 | 样本 0 → `null` |
| `PERIOD_GROWTH` | 周期增长率 | (本期 - 上期等长周期) / 上期 | 上期为 0/缺失 → `null`；周期未结束 → `incomplete` |

规则同样只有一份（`server/app/services/rules.py`），阈值存 `analysis_rules.params`：

| code | 级别 | 条件 |
|---|---|---|
| `SUBMISSION_RATE_LOW_01` | warning | 当日提交率 < 阈值（默认 0.8），分母为 0 的日期不触发 |
| `METRIC_DROP_01` | warning | 本期指标 < 上期 × 阈值（默认 0.8），上期为 0/缺失不判断 |
| `MISSING_DATA_01` | info | 周期内应提交但无记录，按成员聚合缺失日期（草稿不算提交） |

执行与追溯：
- 幂等键 `uk_analysis_idem(team_id, analysis_type, period_start, period_end, rule_version)`；重复触发返回既有结果，不产生第二条任务/报告。
- 结果固定记录 `data_snapshot_time`、`metric_version`、`rule_version`、`execution_id`，可从任务回放到具体指标与规则版本。
- 执行器写操作白名单仅 `analysis_*`；`services/dataset.py` 只有 SELECT，禁止引用 `db.insert/update/remove/execute`。
- 报告为确定性拼接，不含模型推断；无数据时明确输出「数据不足，暂不生成结论」，不补零。

样例报告（格式示例，非线上数据）：

```text
【分析报告】销售一队 · 2026-11-10 至 2026-11-16
数据快照：2026-11-16T10:00:00.000Z · 指标版本 v1 · 规则版本 v1 · 执行号：<24位hex>

一、提交情况
应提交 105 人次，已提交 90 人次，提交率 85.7%。

二、字段指标
- 到访（次）：1234（有效样本 90）

三、趋势
- 提交率：本期 0.86，上期 0.92，增长率 -6.5%

四、异常与提醒
- [预警] 2026-11-12 提交率 66.7%，低于阈值 80%
- [提示] 张三 有 3 天应提交但无记录

五、数据质量
- 应提交但无提交记录 15 人次

本报告由确定性规则拼接生成，不含模型推断。
```

**组织与多工作空间（P4）**

- 层级：`workspaces` → `teams`（可挂 `departments`）→ `members`；`workspace_members` 记录空间级角色，一人可同时属于多个空间。
- 存量迁移：每个团队生成独立空间 `workspace_code='W'+team_id`、名称「团队名 工作空间」；`workspace_members` 由 `members` 去重生成（角色取最高），表单/录入/任务/审计按 `teams.workspace_id` 回填。
- 部门唯一键用生成列 `parent_key = IFNULL(parent_id,'')`，使「同空间同上级同名称」唯一；`depth` 由服务端维护，最大 3 级，移动时递归更新后代。
- 成员退出为软移除：`status='disabled'` + `left_at`；`joinTeam` 遇到 `left_at` 非空的原行会重新激活，不新增行。
- 有效角色与读写判定只在 `server/app/services/org.py` 实现；handler 只接收 `common.team_access()` 组装的访问上下文，禁止自行拼角色。
- 回滚脚本 `sql/migrate_p4_rollback.sql` 有损，仅回滚结构；执行前必须备份并先把应用回退到 P3。

---

## 7. 前端分层约定

1. 页面只调用 `store.js` 与 `session.js`，**禁止直接 `wx.request` / 直接拼 URL**。
2. `store.js` 每个函数只做 `callApi(action, payload)`；跨请求组合逻辑（如 `getActiveTemplate`）也放在这一层。
3. 身份相关：页面可用 `ctx.uid` 做展示，但**不得把 uid 当作权限依据**；权限判定用 `session.isManager(member)`（内部看 `effective_role`），最终以服务端校验为准。
4. `loadContext()` 有缓存（`globalData.loaded`）；创建/加入团队后调用 `session.switchTeam(teamId)`，切换空间用 `session.switchSpace(workspaceId)`，二者会刷新缓存并写入本地 `active_team_id`。
5. 登录竞态：多个页面 `onShow` 可能并发调用 `loadContext()`，不要在页面里自行触发重复登录。
6. **补录链路**：填报页 `entryDate` 默认今天；`records` 页的「补录昨日」或点击记录日期，通过 `navigateTo('/pages/report/report?date=YYYY-MM-DD')` 把目标日期传给填报页。填报页每次 `onShow` 默认回今天，只有读到合法日期参数才切换；旧版 Storage key `backfill_date` 仍兼容。补录沿用**当前生效模板**（旧版本发布时已归档），`source` 标记为 `backfill`。

---

## 8. 服务端分层约定

1. `main.py` 只做路由、验签、响应包装；业务逻辑一律在 `handlers/`。
2. 每个 handler 签名 `(conn, uid, payload)`；`uid` 来自 JWT，**不得从 payload 读取身份**。
3. 写操作先 `require_member` / `require_manager`，再校参数，最后落库；涉及团队归属必须先校验。
4. SQL 全部参数化；动态表名/列名经 `db._check_ident()` 白名单校验。
5. 抛 `BusinessError("用户可读文案")` 表示业务失败；其他异常由 `main.py` 统一记日志并返回通用错误。
6. 新增 action：在对应模块实现并加入 `HANDLERS` → 在 `app/handlers/registry.py` 的 `_ROWS` 增加一行元数据（模块 / Web 可用 / 是否写操作 / 摘要）→ `store.js` 加包装函数 → 更新单测期望集合。
7. 组织与权限：涉及团队归属的 handler 必须走 `common.require_member/require_manager/require_writer` 或 `common.team_access()`，**不得直接读 `members.role` 判权**；跨空间列表必须显式追加 `workspace_id`；写入的 `workspace_id` 由服务端按团队反查，忽略客户端传值。

---

## 9. 安全约定与回归风险

| # | 风险 | 约束 / 检查方式 |
|---|---|---|
| R1 | **身份伪造（高危）** | 身份只取 JWT `sub`；客户端 `uid` / `openid` / `user_id` 一律忽略；`saveEntry` 强制覆盖 `user_id` |
| R2 | 真机联调硬约束 | `request` 合法域名必须 HTTPS + ICP 备案；IP/localhost 真机不可用；AppSecret 只在服务端 |
| R3 | 字段契约 | 保留 24 位 hex `id`，否则页面 `.id` 全断 |
| R4 | 时区 | 服务端 UTC ISO 字符串，前端 `today()` 本地日期，格式不可变 |
| R5 | 幂等 | `daily_entries(team_id,user_id,entry_date)` 唯一索引必须存在 |
| R6 | 登录竞态 | 登录态以 token 为准；401 由 `session.js` 统一清理并 `reLaunch('/pages/auth/auth')` 回登录页；页面不重复触发登录 |
| R7 | **多工作空间** | 一人可属多空间；当前团队以本地 `active_team_id` 为提示，切换必须经服务端 `switchWorkspace` 校验归属；`find_member_by_uid` 按 `joined_at ASC, id ASC` 取确定性结果 |
| R8 | 服务端提交复核 | `saveEntry` 校验模板归属，并对 `submitted` 按模板 fields 复核必填/类型/范围/选项；前端模板新鲜度校验失败时提交必须阻断（草稿可离线暂存） |
| R9 | 停用成员 | `getMyMember` 对 `status != active` 直接报「已被停用」，前端保留登录态以显示退出入口 |
| R10 | **补录窗口** | 前端 `date.js BACKFILL_DAYS=31` 与服务端 `entries.py BACKFILL_DAYS=31` 必须一致；服务端 UTC、前端本地时区，服务端上下各放宽 1 天避免凌晨误拒。两处任一改动都要同步 |
| R11 | 大数据静默截断 | `list_team_entries` 分页 SQL 的 `ORDER BY entry_date DESC, id DESC` 必须保留（同日多条翻页不重不漏）；前端 50 页上限触发时抛业务错误，不得降级为部分数据 |
| R12 | 应提交口径 | 管理端 `dashboard` / `reports` 必须调用服务端 `getReportTaskStatus`；口径实现只在 `app/services/expected.py`：有任务按任务 scope 并集，无任务回退全部已生效模板范围并集 |
| R13 | 并发发布与预览 | `publishTemplate` 先 `SELECT ... FOR UPDATE` 锁团队行，再按冲突顺延 `version`（`uk_tpl_team_id_ver` 不再撞键）；草稿/归档 `getTemplate` 只放行管理员 |
| R14 | **跨空间越权（高危）** | 所有读写先 `team_access`：团队成员、空间 owner/admin、部门负责人之一才可读；写额外拒绝 viewer；空间管理员不得修改/移除团队 owner，也不得停用空间 owner；列表在 `team_id` 外追加 `workspace_id` |
| R15 | **部门层级** | `depth ≤ 3`；移动部门先判环路（新上级不在本部门子树内）再判深度；唯一键 `(workspace_id,parent_key,name)`，`parent_key` 为生成列 |

另：模板状态只能经 `publishTemplate` 变成 `published`；`createDraft` 强制 draft；`updateTemplateRow` 只允许把状态改为 `archived`（停用），且允许停用已发布模板。停用**不会**回退到上一版本（旧版本发布时已归档），管理端弹窗按实际剩余的已生效模板数量提示。审计 `log` 需校验团队归属，防止跨团队写入。

---

## 10. 本地开发流程

### 环境变量（`server/.env`，参考 `.env.example`）

| 变量 | 默认 | 说明 |
|---|---|---|
| `DB_HOST` / `DB_PORT` | `127.0.0.1` / `3306` | MySQL 地址 |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | `jinribao` / 空 / `jinribao` | 库名沿用内部标识 |
| `WX_APPID` / `WX_SECRET` | 空 | 服务端专用，启动时强制校验非空 |
| `JWT_SECRET` | 空 | 随机长串，启动时强制校验非空且 **≥32 字符** |
| `JWT_TTL_DAYS` | `30` | 小程序 token 有效期 |
| `WEB_ORIGIN` | `https://api.modouyu.top` | Web 管理后台来源，CORS 白名单 |
| `WEB_TOKEN_TTL_HOURS` | `12` | Web token 有效期（`aud=web`） |
| `WX_HTTP_TIMEOUT` | `5` | 微信接口超时（秒） |
| `WX_TMPL_DAILY_REMIND` / `WX_TMPL_DUE_REMIND` / `WX_TMPL_MISSING_REMIND` / `WX_TMPL_ANOMALY_ALERT` / `WX_TMPL_SUBSCRIPTION_EXPIRY` | 空 | 五类订阅消息模板 ID，**唯一配置源**（小程序通过 `getSubscribeTemplates` 拉取）；留空只记录 skipped，不调微信 |
| `PLATFORM_ADMIN_UIDS` | 空 | 平台管理员 openid 白名单（逗号分隔）；可只读查看全局套餐目录、跨空间订阅与订单，需同时是某个空间的管理者才能 Web 登录 |
| `PAY_OFFER_ID` | 空 | P16 虚拟支付应用 ID |
| `PAY_APP_KEY` | 空 | 支付签名 AppKey，仅服务端保存，不下发或写日志 |
| `PAY_NOTIFY_TOKEN` / `PAY_NOTIFY_AES_KEY` | 空 | 公网消息推送验签 Token 与安全模式 EncodingAESKey，仅服务端保存 |
| `PAY_PRODUCT_MAP` | `{}` | JSON 对象：套餐 `code` → 已发布月付道具 ID，例如 `{"pro":"pro_month"}` |
| `PAY_QUERY_BATCH_SIZE` | `100` | scheduler 每 5 分钟查单的单批数量，范围 1～500；支付 `env` 固定为 0，无沙箱配置项 |
| `SCHEDULER_ENABLED` | `0` / `1` | 调度开关；compose 中 backend 固定 `0`、scheduler 容器固定 `1`，手工运行时按需设置 |
| `SCHEDULER_TZ` | `Asia/Shanghai` | 调度时区 |
| `SCHEDULER_CRON_TZ_MODE` | `fixed` | `fixed`=所有 cron 显式使用 `SCHEDULER_TZ`；`legacy`=仅回滚旧行为 |
| `SCHEDULER_TZ_FAIL_FAST` | `0` | `1`=启动时区自检不一致直接失败；`0`=记录 error 心跳后继续 |
| `SCHEDULER_ZERO_ARCHIVE_DAYS` | `3` | P10 连续零归档告警阈值（天） |
| `INTERNAL_HEALTH_TOKEN` | 空 | `/internal/scheduler/health` 的 `X-Internal-Token`；留空时接口返回 503 |
| `DAILY_REMIND_TIME` / `MISSING_REMIND_TIME` / `SUBSCRIPTION_REMIND_TIME` | `09:00` / `20:00` / `10:00` | 每日填报 / 未提交 / 套餐到期提醒时间（HH:MM） |
| `REMIND_BEFORE_MINUTES` | `30` | 截止提醒提前量（分钟） |
| `AUDIT_LOG_RETENTION_DAYS` / `NOTIFICATION_LOG_RETENTION_DAYS` | `180` | 审计/通知日志保留天数，超期先归档再删除；`0` 关闭该表清理 |
| `RETENTION_RUN_TIME` | `03:30` | 每日归档清理执行时间（HH:MM） |
| `RETENTION_BATCH_SIZE` | `100` | 归档清理单批行数（每批独立提交），有效范围 `1～500`，与 `PAY_QUERY_BATCH_SIZE` 对齐上限 |
| `RETENTION_DRY_RUN` | `0` | `=1` 时只统计过期行数、不归档不删除，供演练与首次生产观察 |
| `PORT` | `8000` | 服务端口 |

> P10 演练与首次生产启用步骤见 [`docs/release/p10-retention-drill.md`](release/p10-retention-drill.md)；演练脚本 `server/scripts/p10_retention_drill.py` 仅操作 `id` 以 `drill` 开头的标记行并拒绝生产库，`run` 默认 DRY-RUN、需 `--apply` 才真写删。

### 步骤

```bash
cd server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # 填真实值
python -m app.init_db       # 幂等建库建表
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
python -m pytest -q         # 契约与鉴权单测（不依赖真实 MySQL）
```

前端：改 `utils/config.js` 的域名 → 微信开发者工具导入项目根 → 详情/本地设置勾选「不校验合法域名」（仅开发期）。

Web 后台（可选）：

```bash
cd web
npm ci
npm run dev                 # http://localhost:5173，/api 与 /auth 代理到 127.0.0.1:8001
npm run build               # 类型检查 + 产物 web/dist/
```

---

## 11. 上线清单

- [ ] `server/.env` 配齐 DB / `WX_APPID` / `WX_SECRET` / `JWT_SECRET` / `WEB_ORIGIN`，`.env` 不入库
- [ ] 虚拟支付配齐 `PAY_OFFER_ID` / `PAY_APP_KEY` / `PAY_NOTIFY_TOKEN` / `PAY_NOTIFY_AES_KEY` / `PAY_PRODUCT_MAP` / `PAY_QUERY_BATCH_SIZE`；道具已发布且映射、单价与套餐一致，支付 `env=0`
- [ ] 微信支付后台配置公网回调 `https://api.modouyu.top/pay/wechat/notify`，GET 验签与 POST 安全模式推送均到达 backend
- [ ] `python -m app.init_db` 成功，27 张表与唯一索引齐全（全新安装）
- [ ] 存量环境按顺序执行 `server/sql/migrate_p2_report_tasks.sql` → `migrate_p3_analysis.sql` → `migrate_p4_workspaces.sql` → `migrate_p5_web_tickets.sql` → `migrate_p6_notifications.sql` → `migrate_p6_heartbeat.sql` → `migrate_p7_notify_scope.sql` → `migrate_p8_analysis_workspace.sql` → `migrate_p9_analysis_comparisons.sql` → `migrate_p10_log_archive.sql` → `migrate_p10_heartbeat_metrics.sql` → `migrate_p11_home_banners.sql` → `migrate_p12_banner_stats.sql` → `migrate_p13_billing.sql` → `migrate_p16_virtual_payment.sql`（均幂等，脚本末尾自检数字需符合 README 说明）
- [ ] P16 迁移后核对 `p16_tables=2`、`invalid_order_statuses=0`，并检查订单唯一键、查单/重放索引与订阅基线空间唯一键
- [ ] P11/P12 迁移后核对 `home_banners_exists=1`、`uk_home_banner_slot_exists=1`、`home_banners_seeded=3`、`banner_daily_stats_exists=1`、`uk_banner_stat_date_columns=2`
- [ ] 公网 `GET /marketing/home-banners` 返回后端 JSON，`POST /marketing/banner-events` 不再被 Web 静态站点接管
- [ ] P4 迁移后核对：`teams_without_workspace=0`、四张子表 `*_null_workspace=0`、`workspace_count=team_count`、`departments_depth_over_3=0`
- [ ] P5 迁移后核对 `web_login_tickets_exists=1`
- [ ] P6 迁移后核对 `notification_tables_exists=2`、`uk_notify_dedupe_exists=3`、`uk_notification_setting_exists=3`
- [ ] P7 迁移后核对 `scope_key_column_exists=1`、`uk_notify_dedupe_has_scope=1`、`backfill_pending_rows=0`
- [ ] P8 迁移后核对 `analysis_workspace_column_exists=1`、`idx_analysis_ws_time_exists=1`、`backfill_pending_rows=0`
- [ ] 微信公众平台申请五类订阅消息模板并填入服务端 `WX_TMPL_*`；小程序无需再填模板 ID，填报页会通过 `getSubscribeTemplates` 自动拉取，小程序后台仍需把模板加入本小程序
- [ ] `utils/config.js` 的 `RELEASE_BASE` / `DEV_BASE` 指向已备案 HTTPS 域名
- [ ] 微信公众平台配置 **request 合法域名**
- [ ] 小程序已发布包含 `pages/login-confirm/login-confirm` 的版本
- [ ] `web/.env.local` 配 `VITE_API_BASE=https://api.modouyu.top`（同源可留空），`npm run build` 通过，`web/dist` 部署到 `/var/www/jinribao-admin`（`api.modouyu.top` 的 Nginx SPA 回退）
- [ ] Nginx 终止 TLS + gunicorn/systemd 托管，生产配置统一使用 `server/deploy/nginx-full.conf`（含 `/api`、`/auth/`、`/marketing/`、`/pay/wechat/notify` 与 SPA 回退）；旧 `nginx.conf` / `nginx-http-only.conf` 已删除；`/health` 可访问
- [ ] `python -m pytest -q` 通过；`bash server/finish.sh` 的验证项全部通过
- [ ] 按 [§16 真机联调清单](#16-真机联调清单) 复核 T0–T21（T21 待执行）

---

## 12. 回归检查清单

| 检查项 | 方法 | 期望 |
|---|---|---|
| action 对账 | `cd server && python -m pytest -q tests/test_contract.py`（即 finish.sh 验证 3 的单测） | 68 个，名称严格一一对应 |
| 云开发残留 | 检索 `wx.cloud` / `cloud-config` / `cloudbaserc` | 活跃 JS 中 0 命中 |
| 名称一致性 | 检索历史项目名字面（模式见 `server/finish.sh` 验证 5） | 活跃代码中 0 命中 |
| Python 语法 | `python -m compileall -q server/app server/tests` | 全通过 |
| Python 静态检查 | `cd server && python -m ruff check app tests && python3 -m mypy app`（即 finish.sh 验证 7） | 0 error；未安装 dev 依赖时该步跳过 |
| 前端/小程序语法 | `find app.js utils pages components -name '*.js' -exec node --check {} \;`（即 finish.sh 验证 4） | 31 个文件全通过 |
| 小程序样式口径 | `node .github/scripts/check-mini-program-styles.js` | WXSS 导入闭环、token 定义/引用、颜色 fallback、JS 展示颜色、原生配置映射一致 |
| Web 类型检查 | `cd web && npm run type-check` | `vue-tsc --noEmit` 0 error |
| Web 单元测试 | `cd web && npm test`（即 finish.sh 验证 8） | 6 个文件 35 项通过：`client` 请求/401/导出端点、`date` 本地日期与跨月跨年、`auth` 登录态、`templateFields` 字段校验与历史字段兼容、`departments` 部门树、`BillingView` 空间切换订单隔离 |
| 安全响应头与限制 | `curl -sI .../health`；连续 21 次 `/auth/login`；发送 >1MB 定长或 chunked 请求体 | 响应含 `nosniff` / `DENY` / `no-store`（HTTPS 含 HSTS）；第 21 次返回 429 且带 CORS 头；超限返回 413 |
| 单测 | `cd server && python -m pytest -q` | 全通过 |
| DB 集成测试（可选） | 起一次性 MySQL 后 `TEST_MYSQL_URL=mysql://root:test@127.0.0.1:3308/jinribao_it python -m pytest -q tests/test_db_integration.py`（命令见 `server/README.md`） | 断言覆盖：schema 27 表、p2–p16 迁移各跑两次仍成功、关键唯一索引列顺序、通知去重按团队隔离、订阅设置只留一行、分析任务空间列与索引、对比幂等键、P10 归档表索引、P10 心跳指标列、P11 Banner slot 唯一键、P12 `(banner_id, stat_date)` 唯一键、P13 套餐 `code` 与订阅 `workspace_id` 唯一键、P16 订单/平台单号唯一键与订阅基线索引；未设置变量时自动跳过 |
| 小程序语法 | 关键 JS 逐文件 `node --check` | 全通过 |
| 字段/时间/幂等 | 见 §6 | 格式不变、唯一索引存在 |
| 业务单测 | `cd server && python -m pytest -q` | 含发布生效日、多空间、停用成员与空间 owner 保护、提交字段复核、补录窗口、分页 SQL、预览权限、版本号并发等流程用例 |
| 组织隔离 | `cd server && python -m pytest -q tests/test_org.py` | 跨空间读写拒绝、空间管理员非团队成员、owner 保护、viewer 读写、一人两空间、部门 ≤3 级/环路、left_at 重加入 |
| Web 扫码登录 | `cd server && python -m pytest -q tests/test_web_auth.py` | ticket 一次性/过期、web-mini 令牌互斥、白名单、refresh、微信错误不外泄 |
| Web 业务动作与导出 | `cd server && python -m pytest -q tests/test_web_actions.py` | 工作台复用 metrics、审计强制 workspace 过滤、导出列头/权限/5 万行上限 |
| B3 报表导出 | `cd server && python -m pytest -q tests/test_report_export.py` | 团队周期 6 个 Sheet、个人统计空分母「数据不足」、排行 null 置底、对比快照、权限与非法类型 |
| B4 模板 Diff/字典 | `cd server && python -m pytest -q tests/test_template_diff.py` | 字段新增/删除/修改、元信息变更、同模板校验、权限、字段字典冲突与使用计数 |
| P13 套餐与席位 | `cd server && python -m pytest -q tests/test_billing.py` | 状态到期推导、试用结束、席位覆盖优先、满员拒绝、已占席放行、无订阅回退 free |
| P14 平台套餐与到期提醒 | `cd server && python -m pytest -q tests/test_billing.py` | 平台管理员白名单、套餐/订阅只读总览、到期天数与剩余天数、到期提醒收件人与去重键 |
| 调度时区 | `cd server && python -m pytest -q tests/test_scheduler_tz.py` | fixed 模式全部 cron 显式使用 `SCHEDULER_TZ`；legacy 可回滚；`next_run_time`/trigger 不一致记录 error 心跳；fail-fast 可退出 |
| P16 微信小程序虚拟支付 | `cd server && python -m pytest -q tests/test_billing_orders.py` | 签名与 env=0、月数白名单、2/3/4 发货、6 关闭、8 整单退款、部分退款告警保留权益、回调验签解密、5 分钟查单与补发、Web 只读及小程序专属权限 |
| Web 构建 | `cd web && npm run build` | 类型检查与构建通过 |
| 跳转方式 | 检索 `navigateTo.*pages/index/index` | 0 命中（index 是 tabBar 页，必须用 `switchTab`） |
| 占位域名 | 检索 `example.com` 在 `utils/config.js` | 上线前已替换；未替换时前端会明确报错 |
| 补录窗口一致 | 对比 `utils/date.js` 与 `entries.py` 的 `BACKFILL_DAYS` | 两侧同为 31 |
| 应提交口径 | 检索 `inAnyScope` / `getActiveTemplate(..., true)` / `ignoreScope` | 0 命中；管理端只用 `getReportTaskStatus` |
| 死字段 | 检索 `hasTeam` / `myTeams` / `ignoreScope` | 仅历史注释可命中，代码 0 命中 |

> `server/finish.sh` 为**纯验证脚本**：一次跑完 8 项验证（依赖预检 / compileall / pytest / `node --check` / 残留与名称一致性 / 首次启动配置自检 / `ruff` + `mypy` / Web `vitest`），任一失败项汇总为 `FAIL=1` 退出码；只验证，不修改或删除任何文件，`--verify-only` 为兼容旧用法的等价参数。`ruff`/`mypy` 或 `web/node_modules` 缺失时对应项提示跳过，不判失败。
> 最近一次验证（`bash server/finish.sh`）：8/8 通过；服务端 `325 passed, 10 skipped`，Web `vitest` `35 passed`，`ruff` + `mypy` 全通过。`docs/archive/` 为历史存档，不参与当前名称一致性判定。
> 契约对账口径：前端 68 个 action ↔ 后端 68 个 `HANDLERS`；云开发引用、旧名称与死字段在活跃代码中均为 0 命中。

---

## 13. 代码规范

- 小程序端 CommonJS（`require` / `module.exports`），ES6 async/await，不使用 npm 构建。
- 服务端 Python 3，类型注解，模块级 docstring；配置只从 `app/config.py` 读取。
- 命名：展示文案统一用「MDY报数」；action 用驼峰；数据库列用 snake_case；日期变量 `entry_date` / `effective_from`。
- 小程序视觉：颜色、渐变、阴影、圆角、状态语义统一从 `styles/tokens.wxss` 派生；页面可保留布局私有样式，但不得在 JS 中保存 hex/rgb/gradient；新增视觉常量必须先落 token，再由页面引用。
- 注释说明「为什么」而非「做什么」；禁止在前端注释或代码中出现密钥。
- 改动 `store.js` 签名、`HANDLERS` 集合、`schema.sql` 字段时，必须同步 §4 / §6 与单测。

---

## 14. 无效文件清理结果

项目早期由 CloudBase 脚手架生成，这些文件与当前自有服务端架构方向相反。**本轮已物理删除**，`git ls-files` 中不再包含任何云开发路径（`utils/cloud.js`、`utils/cloud-config.js`、`cloudbaserc.json`、`cloudfunctions/**`、`.cloudbase/**`、`rules/`、`codebuddy-plugin/`）。

| 类别 | 路径 | 处理结果 |
|---|---|---|
| 云开发调用层 | `utils/cloud.js`、`utils/cloud-config.js` | 已删除 |
| 云环境/云函数 | `cloudbaserc.json`、`cloudfunctions/**`、`.cloudbase/container/debug.json` | 已删除 |
| 过时规则目录 | `rules/`、`codebuddy-plugin/` | 已删除（整目录） |
| 旧 Nginx 配置 | `server/deploy/nginx.conf`、`server/deploy/nginx-http-only.conf` | 已删除；生产统一使用 `server/deploy/nginx-full.conf` |
| **保留并改写** | `CODEBUDDY.md` | 已从 CloudBase 规则改写为**自有服务端开发约定**（§0 强制约束），是防止后续开发跑偏的关键入口，**务必保留** |

`project.config.json` → `packOptions.ignore` 保留 `server` / `docs` / `web` / `.github` / `.trae` / `.codebuddy` / `.DS_Store` / `README.md` / `CODEBUDDY.md` 等排除项（这些是源码与文档，不属于小程序包内容）。

`bash server/finish.sh` 不修改源码文件，仅生成工具缓存并执行验证（云开发引用 / 旧名称 / 死字段检索、单测与 Web 测试），**不包含任何删除逻辑**。

**其它保留**：`.workbuddy/`（项目数据）、`.wbapp_*.genie` 与 `.wbapp_*.privacy.json`（应用卡/隐私配置）、`project.private.config.json`（开发者工具私有设置）、`sitemap.json`。`.workbuddy/mcp.json` 已清空 MCP 服务器配置，禁止接入 CloudBase。

---

## 15. 变更记录

| 日期 | 变更 |
|---|---|
| 2026-11-09 | 从微信云开发迁移到自有服务端：FastAPI + MySQL 8，22 个 action 全量平移，JWT 鉴权替代 `getWXContext().OPENID` |
| 2026-11-09 | 清理无效函数与越权写入口；修复「停用已发布模板」被拦截的既有缺陷 |
| 2026-11-09 | 项目名称统一为「报数机器人AI」；文档整合为 README + 本开发文档 + 服务端部署专题；输出无效文件清理脚本 |
| 2026-11-09 | 全链路操作场景走查后修 P0/P1：修复 records 跳 tabBar 断点、限制一人一团队、发布保留生效日、401 统一回登录页、停用成员明确提示、占位域名诊断、服务端提交字段复核与成员校验，并补业务流程单测 |
| 2026-11-09 | 走查 P2 边界项：补录入口贯通（首页日期切换 + records 跳转 + 服务端 31 天窗口）、listTeamEntries 自动分页、多模板 scope 并集、停用文案纠偏、草稿预览仅管理员、清理 hasTeam/myTeams 死字段、发布版本号并发加锁顺延；新增 5 个流程单测 |
| 2026-11-09 | 处理遗留项：内容中和 8 个云开发残留文件 + 3 个自动加载规则入口；`CODEBUDDY.md` 改写为自有服务端开发约定并移出删除清单；`finish.sh` 重写为三模式 + 6 项验证（action 契约改由 pytest 校验）；新增 §16 真机联调清单 |
| 2026-11-16 | P2 填报任务：`report_tasks` + 5 个 action + 服务端应提交口径单点实现，看板/报表改调 `getReportTaskStatus` |
| 2026-11-16 | P3 确定性分析：5 张 `analysis_*` 表 + 6 指标/3 规则单点实现 + 幂等执行与只读护栏 + 8 个 action + 小程序分析页；测试覆盖空分母、缺失不补零、阈值边界、幂等复用与写权限断言 |
| 2026-11-16 | 部署化与死代码清理：P2/P3 迁移脚本补部署说明、`SET NAMES utf8mb4` 与 `information_schema` 自检（MySQL 8 实测幂等）；`finish.sh` 改为纯验证脚本；删除 `metrics.definition_map()`、精简 `utils/stats.js` 导出、清理 handlers 注释中的云函数引用 |
| 2026-11-16 | P4 组织与多工作空间：`workspaces`/`departments`/`workspace_members` 三表 + 六表冗余 `workspace_id`；`services/org.py` 统一有效角色与读写判定；9 个 action；只读 viewer、部门 ≤3 级、空间 owner 非团队成员、跨空间隔离；`pages/team` 改为空间/团队切换 + 新建/加入，`pages/profile` 增加切换入口；P4 迁移与有损回滚脚本 |
| 2026-11-16 | P5 Web 管理后台：`web_login_tickets` + 扫码登录（小程序码 + 轮询 + 一次性 ticket）；`aud=web` 12 小时令牌与 `aud=mini` 隔离；`WEB_ACTIONS` 白名单；`confirmWebLogin`/`getWorkspaceOverview`/`listAuditLogs` 3 个 action（44→47）；Excel 导出；小程序 `pages/login-confirm`；`web/` Vue 3 后台（登录/工作台/组织/模板/任务/数据/分析/审计） |
| 2026-11-18 | P6 消息通知与运行验收：`notification_settings`/`notification_logs` 两表；四类微信订阅消息（模板可配置，未配置时 skipped）；提交后订阅授权；APScheduler 应用内调度 + 唯一键去重；分析异常预警；`getNotificationSettings`/`saveNotificationSettings`/`listNotificationLogs`/`getRuntimeMonitor` 4 个 action（47→51）；Web 工作台运行监控面板；修复工作台异常统计误用 `analysis_tasks.workspace_id` 的查询 |
| 2026-11-18 | 调度解耦 + 通知去重隔离：新增独立 `scheduler` 容器（`app/scheduler_worker.py`，backend 固定 `SCHEDULER_ENABLED=0`）与 `scheduler_heartbeats` 心跳表（60s 刷新、180s 判超时，工作台可区分运行中/心跳超时/已关闭）；通知唯一键加入 `scope_key`（团队 id 优先），修复同一用户跨团队互相吞通知；P6 心跳与 P7 去重迁移脚本及回滚 |
| 2026-11-18 | 工程护栏（G1）：新增 `handlers/registry.py` 集中 action 元数据并派生 `HANDLERS`/`WEB_ACTIONS`/`MINI_ONLY_ACTIONS`；订阅消息模板改为服务端 `WX_TMPL_*` 单一来源（`getSubscribeTemplates`，52 个 action），小程序授权按每批 ≤3 个轮换；新增 `tests/test_db_integration.py`（真实 MySQL，`TEST_MYSQL_URL` 门控）覆盖建表、p2–p8 迁移幂等与通知去重隔离，`finish.sh` 增加可选集成测试入口 |
| 2026-11-18 | 租户字段补齐（G1）：`analysis_tasks` 增加 `workspace_id`（创建任务时按团队反查固化）与 `idx_analysis_ws_time`，工作台运行监控改为直接按空间过滤、去掉 `JOIN teams`；P8 迁移与回滚脚本，回填存量任务空间归属 |
| 2026-11-18 | 静态检查（G2）：服务端新增 `pyproject.toml`（ruff 只开 E4/E7/E9/F/I；mypy 渐进式基线）与 `requirements-dev.txt`；修复 mypy 报出的类型问题（微信缓存/定时解析/组织环检测/令牌 sub 校验）；新增 `.github/workflows/ci.yml`（服务端静态检查 + 单测 + 真实 MySQL 集成测试、小程序语法、Web 构建）；`finish.sh` 增加第 7 项 ruff+mypy，未安装 dev 依赖时跳过 |
| 2026-11-18 | 前端测试（G2）：Web 工作台接入 `vitest` + `jsdom`，新增 `vitest.config.ts` 与 `npm test`；覆盖 `api/client`（action/payload、Bearer、401 清 token、业务错误、导出二进制/JSON 错误）、`utils/date`（本地日期、跨月跨年、格式化）、`stores/auth`（初始化、登录态、logout 清缓存）；CI 增加 `npm test`，`finish.sh` 增加第 8 项（无 `node_modules` 时跳过） |
| 2026-11-18 | 安全加固（G2）：新增 `app/security.py` 与 HTTP 中间件——统一安全响应头（HTTPS 才发 HSTS）、1MB 请求体上限（413）、`/auth/login` 等敏感端点进程内限流（429，带 `Retry-After` 与 CORS 头）、仅内网反代信任 `X-Real-IP`；`JWT_SECRET` 启动时要求 ≥32 字符；`/auth/web/refresh` 与 `/api/export/entries` 增加 `aud`/`sub` 校验；新增 9 项安全测试 |
| 2026-11-18 | 订阅授权修复：授权调用从「提交成功后」改到「提交点击」同步链路（异步之后再调会被微信判为非法触发）；模板超过微信单次 3 个上限时按优先级分批、每次点击只弹一组并按团队轮换游标，避免整次授权失败 |
| 2026-11-18 | 模板单一配置源：新增 `getSubscribeTemplates` action（52），模板 ID 只保留在服务端 `WX_TMPL_*`；小程序删除 `utils/config.js` 的 `SUBSCRIBE_TEMPLATES`，改为首页 `onShow` 拉取并缓存，消除两侧手工同步漂移 |
| 2026-11-18 | action 元数据：新增 `handlers/registry.py`，集中声明 52 个 action 的模块归属、Web 可用性、是否写操作与摘要；`HANDLERS` / `WEB_ACTIONS` / `MINI_ONLY_ACTIONS` 改为派生并在导入时双向校验，新增 action 不再需要三处同步白名单 |
| 2026-11-18 | 细节治理（G2）：`@app.on_event` 迁移为 `lifespan`（消除自有弃用警告）；新增统一异常处理器，404/405/413/422/500 一律返回 `{ok:false,message}` 契约（前端可直接展示）；版本号收敛为 `main.APP_VERSION` 单一来源并用于 OpenAPI 与 `/health`；`.gitignore` / `.dockerignore` 补 `.ruff_cache`、`.mypy_cache`、`.DS_Store`；新增 `tests/test_http_errors.py`（3 项） |
| 2026-11-18 | 调度启动竞态（G2）：MySQL 初始化期的临时实例只监听 socket，`mysqladmin ping -h localhost` 会误判健康，导致调度器首个心跳撞 `Connection refused`。compose 健康检查改为走 TCP 且执行真实 `SELECT 1`（含 30s `start_period`）；`scheduler_worker` 启动前调用 `wait_for_db()`（30s 内每 2s 重试，超时退出交由重启策略），新增 2 项单测 |
| 2026-11-27 | 首页改为功能介绍页，新增 `pages/auth`（微信登录 + 创建/加入团队注册）与 `pages/report`（承接原首页填报逻辑）；records 补录改走 URL 日期参数，各页跳转同步指向填报页；真机联调清单标记已执行 |
| 2026-11-27 | 全量代码清理：统一玻璃拟态风格与展示首页、全功能登录门禁、清理死代码、Web 存储键集中、服务端日期/成员态修复、配置与文档同步；高风险项补齐空间 owner 停用保护与 chunked 请求体上限；静态验证全通过，真机回归待执行 |
| 2026-12-01 | 真机调试：使用微信开发者工具真机调试，按 §16 清单 T0–T20 完成 UI 改版、权限调整与死代码清理后的回归，全部通过 |
| 2026-12-01 | 批次 A：小程序新增通知设置页并接入 `getNotificationSettings`，订阅授权抽到 `utils/subscribe.js` 共用；Web 新增通知记录页；Web 放开团队成员管理（`listMembers`）与分析执行/重试（`runAnalysis`/`retryAnalysisTask`）白名单；模板中心新增结构化字段设计器并保留 JSON 源码；补服务端与前端单测 |
| 2026-12-01 | 批次 B：B1 横向对比新增 `analysis_comparisons` 表 + P9 迁移与回滚、`services/compare.py`（空间管理员全空间/部门负责人部门子树、逐团队复用 `engine.run`、空分母 null、确定性排序与幂等复用）与 3 个 Web action，分析页增加「横向对比」标签；B2 个人统计新增 `services/personal.py` 与 `getMyStats`，小程序新增 `pages/stats`（近 7 天/近 30 天/本月、连续天数、逾期补录、数值日趋势），`profile` 增加入口；action 52→56 |
| 2026-12-01 | 批次 B3：新增 `/api/export/report` 与 `services/report_export.py`，支持团队周期报表（汇总/每日/成员/字段/数据质量/异常发现）、个人统计明细、空间/部门排行、横向对比快照四类 Excel；报表中心新增 Web `/reports` 页；`personal.compute_members_stats` 批量口径复用；无新增表与 action |
| 2026-12-01 | 批次 B4：新增 `services/template_diff.py` 与 `diffTemplateVersions` / `getTemplateFieldDictionary` 两个只读 action（Web 模板中心「版本对比」「字段字典」抽屉）；支持字段新增/删除/修改、模板元信息差异、跨模板字段冲突检测；action 56→58，无新增表 |
| 2026-12-08 | P11 首页 3 图 Banner：新增 `home_banners` 表（slot 唯一，固定三位）与 `GET /marketing/home-banners` 公开只读接口；小程序新增 `utils/banners.js`（5 分钟缓存 + 兜底内容）并在未登录与登录后首页展示，移除原文字轮播；无新增 action |
| 2026-12-08 | P12 Banner 管理与统计：新增 `banner_daily_stats` 表（`banner_id + stat_date` 唯一，不存用户标识）与 `POST /marketing/banner-events` 匿名埋点；新增 `listHomeBanners` / `saveHomeBanner` / `getBannerStats` / `trackBannerEvent` 4 个 action（58→62）；Web 新增「首页 Banner」页（3 位编辑/上下线/排序/定时/预览/曝光点击统计）；小程序每 Banner 每会话上报一次曝光、点击即上报且失败静默 |
| 2026-12-08 | P13 套餐与席位：新增 `plans`（code 唯一，种子 legacy/free/pro/enterprise）与 `workspace_subscriptions`（workspace_id 唯一）两表，P13 迁移把存量空间回填 legacy、无订阅回退 free；`services/billing.py` 单点实现生效套餐、权益、席位用量与校验；`joinTeam` 接入席位上限校验；Web 新增「套餐与席位」页（状态/到期/席位进度/权益） |
| 2026-12-08 | P14 平台套餐/订阅总览与到期提醒：新增 `PLATFORM_ADMIN_UIDS` 白名单及套餐目录、跨空间订阅总览；Web「套餐与席位」增加平台只读页签、到期横幅与剩余天数；新增第五类通知 `subscription_expiry` 与 `WX_TMPL_SUBSCRIPTION_EXPIRY`，调度每日 `SUBSCRIPTION_REMIND_TIME` 扫描未来 7 天内到期订阅，按「用户 + 空间 + 截止日期」去重并复用小程序订阅授权；无新增表 |
| 2026-12-09 | P16 微信小程序虚拟支付：新增 `billing_orders` / `billing_subscription_baselines` 与 `migrate_p16_virtual_payment.sql` / `migrate_p16_virtual_payment_rollback.sql`（27 张表）；套餐、订阅、订单 Web 全部只读，新增 `listBillingOrders` / `createBillingOrder` / `getBillingOrder` 订单 action（总数 68）；一次性购买 1/3/6/12 个月，Android 与 iOS Apple IAP 共用服务端订单，支付 env 固定 0；新增六项 `PAY_*` 配置、公网安全模式回调与每 5 分钟查单补发；平台 2/3/4 发货、6 关闭、8 整单退款，部分退款告警并保留权益 |
| 2026-12-10 | P11/P12 签收核查：22 项 Banner 聚焦测试及真实 MySQL 迁移集成回归通过，完成代码与本地测试签收。生产只读确认 `home_banners` / `banner_daily_stats` 已存在，Banner 共 3 条且均启用，统计表为 0 行；后端直连 `GET /marketing/home-banners` 返回 200，公网同路径仍被 SPA 接管。按本轮授权仅更新本地文件，未执行生产备份落盘、迁移复跑、Nginx 修改或 reload；生产落地与公网验收保留为待办，不核销 |
| 2026-12-10 | P10 生产只读核查：确认 `audit_logs_archive` / `notification_logs_archive` 共 2 张、scheduler 镜像与运行进程含 `p10_retention`、P6/P7 就绪、心跳 `ok`、180 天前过期行均为 0；生成生产库备份 `jinribao_pre_p10_verify_20261210_175257.sql.gz`。同时发现 P6/P13 的 `CronTrigger` 未显式传时区，实际按容器 UTC 执行，已登记待独立修复；本轮未改代码、未重启服务 |
| 2026-12-10 | 心跳增强与健康接口：`scheduler_heartbeats` 新增 `tz` / `expected_run_at` / `duration_ms` / `archived_count` / `source_deleted_count` / `consecutive_failures` / `zero_archive_days`；新增 `GET /internal/scheduler/health`（`X-Internal-Token`）；实现连续失败、时区漂移、执行偏离、归档不一致/单批上限、长期零归档 6 类告警；新增幂等迁移 `migrate_p10_heartbeat_metrics.sql` 与 9 项健康/告警测试 |
| 2026-12-10 | 调度时区统一：新增 `CronJobSpec` / `register_cron_job`，P6/P13/P10 的 cron 全部显式传 `SCHEDULER_TZ`；新增 `validate_job_timezones` 启动自检与 `scheduler_tz_check` 心跳；新增 `SCHEDULER_CRON_TZ_MODE=legacy` 回滚开关与 `SCHEDULER_TZ_FAIL_FAST`；修复 P6/P13 因 `CronTrigger` 未传时区而按容器 UTC 执行的问题；新增 8 项调度时区测试 |
| 2026-12-10 | 文档整理与口径统一：删除 P15 失效计划，历史计划归档到 `docs/archive/`，新增 `docs/PROJECT_STATUS.md` 遗留台账；统一 68 个 action、服务端 325 项测试、Web 6 文件 35 项、P0–P16 + G0–G2 阶段范围与端点清单；删除旧 `nginx.conf` / `nginx-http-only.conf`，生产配置收敛为 `nginx-full.conf`；未执行任何生产写入或部署 |
| 2026-12-10 | P11 开发收口：`/marketing/home-banners` 响应体文档修正为 `data.banners`；`link_type` 全链路收敛为 `none/page`（schema/migrate 注释、后端校验文案、数据模型文档一致），`web/contact` 明确拒绝并另立需求；补契约测试（响应结构、允许值集合、`page` 缺值拒绝）；新增运营配图要求说明与生产 Nginx 变更 runbook `docs/release/p11-banner-nginx-runbook.md`；未执行任何生产变更 |

---

## 16. 真机联调清单

> T0–T20 已执行；T21 待执行。

> 2026-11-27：当时已按下列场景完成真机联调。页面路由调整为「首页功能介绍 → 登录 / 注册页 → 填报页」，原首页填报逻辑整体迁移到 `pages/report/report`，其余页面通过跳转进入填报页。
> 2026-12-01：UI 改版、权限调整与死代码清理后，已使用微信开发者工具真机调试按本清单 T0–T20 重新回归，全部通过。
> T21 为批次 A（通知设置与记录）新增，待下一次真机回归。

| # | 场景 | 操作步骤 | 预期结果 | 关联修复 |
|---|---|---|---|---|
| T0 | 环境准备 | 配好 `server/.env` 与 `utils/config.js` 域名，执行 `init_db`，启动 uvicorn；开发者工具勾选「不校验合法域名」 | `/health` 返回 200；域名仍是占位符时小程序明确报「服务端地址尚未配置」 | P1 配置诊断 |
| T1 | 冷启动登录 | 首页点「登录 / 注册」→ 微信一键登录 | 登录成功进入填报页；Storage 中只有 token，无明文 openid | JWT 身份链 |
| T2 | 多空间团队 | 创建团队 A → 在 team 页「新建空间」并建团队 B → 在空间/团队列表来回切换 | 两次均成功；切换后首页数据属于对应团队；`active_team_id` 随切换更新 | P4 多空间 |
| T3 | 模板发布 | 新建草稿 → 设**未来生效日** → 「保存并发布」 | toast 显示「YYYY-MM-DD 起生效」而非 `vundefined`；生效日前成员端不展示该模板 | P1 生效日保留 |
| T4 | 填报与幂等 | 填报页提交当天数据 → 修改后再提交 → 刷新 | 同一天只有一条记录（覆盖而非新增）；草稿可暂存 | 幂等 upsert |
| T5 | 服务端复核 | 绕过前端直接提交缺必填 / 超范围 / 跨团队 `template_id` 的数据 | 服务端拒绝并给出具体字段错误；草稿不校验必填 | P1 提交校验 |
| T6 | 补录 | records 页点「补录昨日」→ 填报页日期变为昨天 → 提交 → 回 records | 昨天记录出现；选 32 天前日期被服务端拒「超出可补录范围」 | P2-1 |
| T7 | 大报表 | 造 > 1000 条录入，报表切「本年」 | 数据完整不静默截断；超 5 万条明确报错 | P2-2 |
| T8 | 多模板范围 | 发布两个模板，分别按成员 / 角色下发 | 看板「应提交名单」为两者并集，催填文案列出两个模板名 | P2-3 |
| T9 | 停用与预览 | 停用最后一个生效模板；普通成员尝试预览草稿 | 弹窗提示「暂无其它生效模板」；普通成员预览被拒 | P2-4 / P2-5 |
| T10 | 并发发版 | 两个管理员同时基于同一版本点「发新版本」 | 版本号顺延不撞唯一键，两者均成功 | P2-6 |
| T11 | 停用成员 | 管理员停用某成员 → 该成员切到 profile | 明确显示「你已被管理员停用」，退出按钮仍可见可点 | P1 停用出口 |
| T12 | 登录过期 | 改 `JWT_SECRET` 或等 token 过期后触发任意请求 | 回到登录页，不出现空壳主界面 | P1 401 错误态 |
| T13 | 迁移与验证 | 存量库按 P2 → P3 → … → P16 顺序执行迁移并核对自检数字；终端执行 `bash server/finish.sh` | 迁移自检数字符合 `server/README.md` 说明（含 P4 `*_null_workspace=0`、P5 `web_login_tickets_exists=1`、P6 `notification_tables_exists=2`、P7/P8 `backfill_pending_rows=0`、P16 `p16_tables=2`）；8 项验证全绿、退出码 `FAIL=0` | 本轮清理 |
| T14 | 只读成员 | 空间管理员把某成员设为 viewer → 该成员登录 | 可看填报页/记录/模板/历史；提交、建模板、建任务均被拒「只读成员不能进行此操作」 | P4 viewer |
| T15 | 部门层级 | 空间内连续建 3 级部门 → 尝试建第 4 级 → 尝试把上级部门拖到自己的下级 | 第 4 级被拒「部门最多 3 级」；环路移动被拒「不能把部门移动到自己的下级」 | P4 部门 |
| T16 | 跨空间越权 | 用 A 空间账号直接请求 B 空间团队的 `teamId`（改包或改用例） | 读、写均返回业务错误，不泄露 B 空间数据 | P4 隔离 |
| T17 | 通知骨架 | 不配 `WX_TMPL_*` 提交一条日报 → 查看 `notification_logs` | 记录 `status=skipped`、原因为「未配置订阅消息模板」，填报本身成功不受影响 | P6 通知 |
| T18 | 通知去重 | 两个 gunicorn worker 同时触发同一周期提醒 | 同一 `(user_id, notify_type, period_key)` 只有一条记录，微信只收到一次 | P6 调度 |
| T19 | Web 扫码登录 | 打开 `https://api.modouyu.top/` → 微信扫码 → 小程序内点「确认登录」 | 空间 owner/admin 或团队 owner/manager 自动进入工作台；普通 member/viewer 提示「仅团队创建人及以上权限人员可登录管理后台」；同一二维码重复轮询只发一次令牌；5 分钟后过期自动换码 | P5 登录 |
| T20 | Web 白名单与导出 | Web 登录后切换空间/团队，浏览组织/模板/任务/数据/报表中心/首页 Banner/套餐与席位/分析/通知记录/审计；平台管理员额外查看套餐目录与空间订阅总览；在数据中心导出明细，在报表中心导出四类报表 | 数据与小程序一致；导出列头/权限与列表一致；空分母显示「数据不足」；用 Web 令牌直接调 `saveEntry` 返回「Web 端无权调用该操作」；非空间 owner/admin 保存套餐被拒；非平台管理员访问套餐目录被拒 | P5 白名单 / 导出 / B3 / P12 / P13 / P14 |
| T21 | 通知设置与记录 | 小程序「我的 → 通知设置」查看五类开关与模板状态，关闭一类后触发提醒；Web「通知记录」按类型/状态筛选 | 设置落库并影响发送；未配置模板显示未配置；Web 可看到 sent/skipped/failed 与原因 | 批次 A 通知闭环 / P14 |

> T13 的输出建议整段贴回对话，便于按具体报错逐条收尾。
> T21 尚未执行真机回归；P16 的微信开发者工具预览、真机与真实扣款另见 `docs/release/p16-virtual-payment-checklist.md`，不得用自动化结果替代。

