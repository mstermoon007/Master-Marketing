# P10 日志归档留存生产演练与首次启用清单

> 本清单不预设任何验收通过结论。影子库演练、生产首次启用、监控观察与回滚均按实际执行结果勾选。
> 核心原则：**先 DRY-RUN 观察，再小批量实跑；任何生产写入、部署、迁移、配置变更都必须单独授权，授权前不执行。**

## 0. 独立授权边界

- [ ] 影子库 / 一次性库演练已单独授权；演练库名不为 `jinribao`，演练脚本命中生产/系统库黑名单会直接拒绝。
- [ ] 生产首次执行 retention 实跑已单独授权（含执行时间窗口）；授权前未在生产开启 `RETENTION_DRY_RUN=0` 之外的任何写入。
- [ ] 生产索引迁移（`migrate_p10_log_retention_index.sql`）若尚未执行，已单独授权并在低峰窗口执行；未与 retention 首次实跑合并为同一未经拆分的操作。
- [ ] 生产 `RETENTION_BATCH_SIZE`、`AUDIT_LOG_RETENTION_DAYS`、`NOTIFICATION_LOG_RETENTION_DAYS`、`RETENTION_DRY_RUN` 的变更已单独授权；授权前未修改生产 `.env` / 容器环境变量。
- [ ] 未以「单元测试通过」「集成测试通过」「配置检查」替代生产实跑的真实验收结论。
- [ ] 演练与生产操作均有可追溯的命令记录与输出截图/日志留存。

## 1. 演练目标与验收口径

在一次性库上用标记数据完整走通归档链路，确认生产同一段代码（`app/services/retention.py`）满足：

- 过期行从源表迁入归档表，**归档新增数 = 源表减少数**；
- 重跑不重复归档、不重复删除（幂等）；
- 归档表结构漂移导致 `INSERT IGNORE` 静默写 0 行时，**源表不被删除**（批次 3 校验生效）；
- `RETENTION_DRY_RUN=1` 时只统计、不写不删。

标记约定：演练脚本插入的行 `id` 均以 `drill` 开头（`actor=drill-actor`、`user_id=drill-user`），`cleanup` 按此前缀清理源表与归档表，幂等、不影响其它数据。

## 2. 影子库 / 一次性库演练（脚本驱动）

脚本：[`server/scripts/p10_retention_drill.py`](../../server/scripts/p10_retention_drill.py)。复用 `app.services.retention`，演练即验证生产实际执行路径。

### 2.1 准备一次性库

```bash
docker run -d --name p10-drill -e MYSQL_ROOT_PASSWORD=test -e MYSQL_DATABASE=jinribao_drill \
  -p 3309:3306 --health-cmd="mysqladmin ping -h 127.0.0.1 -ptest --silent" \
  --health-interval=5s --health-timeout=5s --health-retries=40 mysql:8
# 等 healthy 后导入 schema + 正向迁移（与生产结构一致）。
cd server
# schema.sql / 迁移脚本硬编码了 `jinribao` 库名，必须替换为演练库名；
# 只导入正向迁移，排除 *_rollback.sql（回滚脚本引用生产库，演练不执行）。
sed 's/`jinribao`/`jinribao_drill`/g' sql/schema.sql \
  | docker exec -i p10-drill mysql -uroot -ptest jinribao_drill
for m in sql/migrate_p*.sql; do
  case "$m" in *rollback*) continue;; esac
  sed 's/`jinribao`/`jinribao_drill`/g' "$m" \
    | docker exec -i p10-drill mysql -uroot -ptest jinribao_drill
done
```

> ⚠️ `--health-cmd` 等选项必须放在镜像名 `mysql:8` 之前，否则会被当成 mysqld 参数。
> ⚠️ 导入时务必做 `` `jinribao` `` → 演练库名的替换并排除回滚脚本，否则表会建到错误的库或回滚脚本报错。

### 2.2 造数（seed）

```bash
python3 scripts/p10_retention_drill.py \
  --db-url mysql://root:test@127.0.0.1:3309/jinribao_drill \
  seed --audit 50 --notify 50 --days-ago 400 --yes
```

- [ ] 输出源表标记行 audit=50、notification=50；归档表标记行均为 0。
- [ ] `--days-ago 400` 大于默认保留期 180 天，确认造的数据确实过期。

### 2.3 DRY-RUN 观察（observe）

```bash
python3 scripts/p10_retention_drill.py \
  --db-url mysql://root:test@127.0.0.1:3309/jinribao_drill observe
```

- [ ] 输出过期行数与 `run_retention` 预测值，`dry_run: True`，归档表与源表数据未变。

### 2.4 小批量实跑（run --apply）

```bash
python3 scripts/p10_retention_drill.py \
  --db-url mysql://root:test@127.0.0.1:3309/jinribao_drill \
  run --batch-size 20 --apply --yes
```

- [ ] `run_retention` 结果 `archived_count == source_deleted_count == 100`（两表合计）。
- [ ] 输出实跑后源表标记行 audit=0、notification=0；归档表标记行 audit=50、notification=50。
- [ ] 用 `--batch-size 20` 验证分批提交不丢数据、不超长事务。

### 2.5 验收（verify）

```bash
python3 scripts/p10_retention_drill.py \
  --db-url mysql://root:test@127.0.0.1:3309/jinribao_drill verify
```

- [ ] 重跑 `archived_count == source_deleted_count == 0`（幂等，无 `archive_mismatch`）。
- [ ] 重跑前后标记行计数不变（归档表 50/50、源表 0/0）。
- [ ] 脚本退出码 0（任一 FAIL 会退出 1）。

### 2.6 漂移回归（手动，验证批次 3 校验）

```bash
mysql -h127.0.0.1 -P3309 -uroot -ptest jinribao_drill -e "
  ALTER TABLE audit_logs_archive ADD COLUMN drift_marker VARCHAR(10) NOT NULL,
    ADD CONSTRAINT chk_drift_marker CHECK (drift_marker <> '');
"
# 重新造数后实跑，预期抛 RuntimeError 且源表标记行未减少
python3 scripts/p10_retention_drill.py --db-url ... seed --audit 3 --notify 0 --days-ago 400 --yes
python3 scripts/p10_retention_drill.py --db-url ... run --apply --yes   # 应报错
# 恢复结构并清理
mysql ... -e "ALTER TABLE audit_logs_archive DROP CONSTRAINT chk_drift_marker, DROP COLUMN drift_marker;"
python3 scripts/p10_retention_drill.py --db-url ... cleanup --yes
```

- [ ] `run --apply` 抛 `归档完整性校验失败` 类 `RuntimeError`，源表标记行仍为 3（未删）。
- [ ] 结构恢复后 `cleanup` 成功，库回到干净状态。

> 该漂移场景已由 [`test_db_integration.py::test_retention_structure_drift_does_not_delete_source`](../../server/tests/test_db_integration.py) 在 CI 固化，本节为演练时的人工复核。

### 2.7 清理（cleanup）

```bash
python3 scripts/p10_retention_drill.py \
  --db-url mysql://root:test@127.0.0.1:3309/jinribao_drill cleanup --yes
docker rm -f p10-drill
```

- [ ] 源表与归档表的 `drill%` 标记行全部删除，计数为 0。
- [ ] 演练容器已销毁，无残留连接指向演练库。

## 3. 生产首次启用（仅在第 0 节授权后执行）

适用：生产从未实跑过 retention，或需要首次开启归档清理。**以下步骤必须在授权的低峰窗口内、按顺序执行，每步确认后再进入下一步。**

1. **先 DRY-RUN 观察**：在生产 scheduler 临时设 `RETENTION_DRY_RUN=1`（仅当前容器/进程，重启失效；或经授权改 `.env` 后重启），等待一次调度周期（`RETENTION_RUN_TIME` 默认 03:30），从 `/internal/scheduler/health` 或日志读取 `archived_count` / `source_deleted_count` 预测值与 `expired_total`。
   - [ ] 记录过期量预测；确认无异常后关闭 dry-run。
2. **小批量限幅**：经授权将生产 `RETENTION_BATCH_SIZE` 调小（如 50～100），避免首次实跑长事务持锁。
3. **首次实跑**：在低峰窗口关闭 `RETENTION_DRY_RUN`（=0），触发或等待调度执行。
   - [ ] 实跑后 `archived_count == source_deleted_count`（归档表新增 = 源表减少）。
   - [ ] 心跳 `consecutive_failures=0`、无 `archive_mismatch` 告警。
4. **监控观察**：实跑后至少观察一个完整调度周期 + 业务低峰时段，确认：
   - [ ] 源表 `created_at` 范围查询走 `idx_*_created_at` 索引（`EXPLAIN` 复核，慢日志无全表扫描）；
   - [ ] 无新增错误日志、无锁等待告警；
   - [ ] 归档表持续增长符合预期，源表对应过期数据已清除。
5. **恢复配置**：确认稳定后，经授权将 `RETENTION_BATCH_SIZE` 恢复到目标稳态值（≤500）。
   - [ ] 恢复后再次观察一个周期无异常。

## 4. 验收口径（生产实跑后）

- [ ] 实跑当次 `archived_count == source_deleted_count`，且与 DRY-RUN 预测量级一致（允许小量差异：实跑与观察之间新到期的行）。
- [ ] 次日重跑（或手动触发）`archived_count == source_deleted_count == 0` 或仅等于新到期量，无重复归档。
- [ ] `/internal/scheduler/health` 无 `archive_mismatch`、`retention_failed`、`zero_archive_with_backlog` 告警。
- [ ] 归档表 `SELECT COUNT(*)` 增量等于源表减少量（可按天 `created_at` 分区核对）。
- [ ] 慢查询日志无 `audit_logs` / `notification_logs` 全表扫描。

## 5. 异常与回滚

- **校验抛错（`归档完整性校验失败`）**：源表数据未动（校验在 DELETE 之前）。排查归档表结构是否漂移（新增 NOT NULL 列 / CHECK / 唯一约束），修复后重跑即可，无需回滚。
- **`archived_count != source_deleted_count`（`archive_mismatch`）**：仅当 `archived > deleted` 才告警。先确认是否有外部程序同时写源表；若非预期，停止调度、保留现场，按归档表 id 与源表 id 对账后再处理。
- **索引迁移未执行**：`created_at` 全局查询可能退化为全表扫描。先在低峰执行 `migrate_p10_log_retention_index.sql`（`ALGORITHM=INPLACE, LOCK=NONE`），再开启 retention 实跑。
- **需要回滚归档**：归档行仍保留主键，可用 `INSERT IGNORE` 回灌源表后删除归档表对应行；该操作需单独授权并先备份。
- [ ] 任何异常均已停止进一步操作、记录现场并重新获取授权后再继续。

## 6. 收尾

- [ ] 演练脚本与本文档已入库；生产 `.env` 变更（如有）已记录版本与回滚方式。
- [ ] 生产首次实跑的 DRY-RUN 预测量、实跑计数、监控观察结果已记录到发布记录。
- [ ] `docs/PROJECT_STATUS.md` 中 P10 债务已按实际执行结果更新；未执行的项保持「待授权」，不标记完成。
