# P16 微信小程序虚拟支付发布说明（发布包已封版，待授权部署）

## 当前状态与授权边界

- 工作分支：`feature/p16-virtual-payment`。
- 当前方案为微信小程序虚拟支付；本文只记录发布范围与门槛，不代表已验收、已上线或已发生真实扣款。
- 当前仅形成本地开发提交，不代表已验收、已上线或已发生真实扣款；未部署、未执行生产命令，也未创建发布标签。自动化与静态检查结果见「发布记录」；开发者工具预览编译、真机验收和真实支付均未完成，不以自动化结果替代。
- 发布版本：`3.0.0`；发布包范围、迁移矩阵与部署顺序见 [`release-3.0.0.md`](release-3.0.0.md)。

| 操作 | 当前状态 | 授权要求 |
|---|---|---|
| 生产数据库迁移 | 未执行 | 单独授权后，先备份再执行 |
| 服务端、scheduler、Web 与 Nginx 部署 | 未执行 | 单独授权 |
| 远端推送 | 未执行 | 单独授权 |
| 小程序上传与提审 | 未执行 | 单独授权 |
| Android 或 iOS 真实扣款 | 未执行 | 每个真实支付场景单独授权 |

## 功能范围

- 按月付道具一次性购买 **1 / 3 / 6 / 12 个月**，`buyQuantity` 等于月数，不是自动续费。
- Android 与 iOS 均调用 `wx.requestVirtualPayment`；iOS 通过 **Apple IAP** 完成支付，并要求 iOS 15+、微信 8.0.68+。
- 小程序创建订单、获取签名参数并轮询本人订单；前端支付成功回调不直接开通权益。
- Web 的套餐、订阅与订单全部只读，下单与本人订单轮询仅小程序令牌可用。
- 本地订单仅有 `pending → delivered → refunded` 与 `pending → closed`。平台状态 **2/3/4 发货、6 关闭、8 整单退款**；不根据本地等待时长关单。
- 独立 scheduler 的 `p16_virtual_payment_sync` 每 **5 分钟**查单与补发；状态 2/3 发货后回执 `notify_provide_goods`，状态 4 表示平台已发货。
- 首次发货保存空间订阅基线；整单退款后按支付时间重放剩余未退款已发货订单并重算权益。
- 部分退款或退款金额异常写入 `refund_exception`、审计和错误日志告警，**保留权益**，不标记为整单退款，等待人工核对。

## 接口与权限

- `listBillingOrders`：空间或平台订单只读分页。
- `createBillingOrder`：小程序专属；参数包含 `workspaceId`、`planCode`、`months`、`loginCode`，返回订单与虚拟支付签名参数。
- `getBillingOrder`：小程序专属；只允许下单本人轮询服务端订单状态。
- 公网支付消息推送：`GET/POST https://api.modouyu.top/pay/wechat/notify`。GET 验证签名并返回 echostr；POST 验签、解密安全模式 XML 后处理事件。

## 外部配置

| 配置 | 发布要求 |
|---|---|
| `PAY_OFFER_ID` | 填写虚拟支付应用 ID |
| `PAY_APP_KEY` | 填写支付签名 AppKey，仅服务端保存 |
| `PAY_NOTIFY_TOKEN` | 与微信支付消息推送配置一致 |
| `PAY_NOTIFY_AES_KEY` | 与安全模式 EncodingAESKey 一致，仅服务端保存 |
| `PAY_PRODUCT_MAP` | JSON 对象：套餐 `code` → 已发布月付道具 ID，例如 `{"pro":"pro_month"}`；核对道具单价与套餐月费 |
| `PAY_QUERY_BATCH_SIZE` | 默认 `100`，范围 `1～500`；scheduler 单轮查单上限 |

- Compose backend 透传除 `PAY_QUERY_BATCH_SIZE` 外的五个支付变量；scheduler 因查单复用完整配置校验而透传全部六项。
- backend 固定 `SCHEDULER_ENABLED=0`，scheduler 固定为 `1`，只由 scheduler 执行定时查单。
- 下单、查单与发货回执的支付 `env` 固定为 **0（现网）**，不提供沙箱开关。
- AppKey、Token、EncodingAESKey 不得写入小程序包、Web 产物或日志。

## 数据库迁移与回滚

- 正向迁移：`server/sql/migrate_p16_virtual_payment.sql`，依赖 P13，新增 `billing_orders` 与 `billing_subscription_baselines`。
- 回滚脚本：`server/sql/migrate_p16_virtual_payment_rollback.sql`。
- 迁移自检：`p16_tables=2`、`invalid_order_statuses=0`，并核对订单号/平台单号唯一键、空间时间/查单/重放索引及基线空间唯一键。
- 生产迁移仍待单独授权；执行前必须完成最新数据库备份并确认目标库。
- 回滚会删除订单与订阅基线，丢失支付核对及退款重放依据，不自动回滚已开通订阅；只能在完整备份、停止服务端与 scheduler、明确数据保留方案后另行授权执行。
- 应用回滚与数据库回滚分别评估；小程序版本回退还涉及重新上传与提审，不等同于服务端即时回滚。

## 发布门槛

- 完成服务端、Web、小程序自动化与静态检查，结果以当次实跑为准。
- 完成 GET 回调验证、POST 加密推送、重复事件、查单补发与异常重试验收。
- 完成平台状态 2/3/4、6、8 及退款金额异常的自动化或隔离环境验收。
- 完成 Android 与 iOS 的 1/3/6/12 月购买、取消、失败、发货与续期验收；真实扣款必须先取得对应授权。
- 验证 Web 全只读、跨空间隔离、小程序专属 action 与本人订单限制。
- 生产迁移、部署、远端推送、提审分别取得授权后，才可按清单逐项执行。

## 发布记录

- 自动化与静态检查（2026-12-10）：`bash server/finish.sh` 通过；服务端 336 项单元/契约测试通过，Ruff、mypy 通过。14 项真实 MySQL 集成测试仅在 `TEST_MYSQL_URL` 指向一次性库 `jinribao_it` 时执行并通过，合计 350 项；业务库 `jinribao` 未执行迁移、回滚或数据修改。
- Web：6 个测试文件、35 项测试通过；`npm run build` 类型检查与生产构建通过，Vite 仅保留既有 circular chunk 非阻塞警告。
- 小程序：31 个入口/页面 JS 的 `node --check`、30 个 WXSS / 21 个 WXML / 32 个 JS / 22 个 JSON 的样式一致性检查，以及 18 个页面注册、必需文件和 JSON 检查通过。
- Compose 与脚本：`docker compose config --quiet`、`bash -n server/finish.sh` 通过。
- 日期回归修复（2026-12-10）：固化前复跑发现 `list_expiring` 的剩余天数使用传入业务日期、状态却读取真实当前时间，导致同一输入跨日期结果不一致；已将显式业务日期同时用于状态判断，原失败反例及修复后全量回归均通过，未改变生产未传日期时的实时状态口径。
- 微信开发者工具预览编译：未完成；CLI 返回服务端口未开启，未上传、未提审。需在开发者工具「设置 → 安全设置」开启服务端口后重跑，或由人工在 IDE 编译。
- 真机验收：未执行，历史真机结果不作为本版验收证据。
- 生产迁移时间与备份位置：待授权、待填写。
- 部署版本与结果：待授权、待填写。
- 远端推送与正式发布标签：待授权、待填写。
- 小程序审核版本与结果：待授权、待填写。
- 真实扣款场景与结果：待授权、待填写。
- 上线后冒烟与回滚记录：待填写。
