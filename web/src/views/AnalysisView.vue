<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import { useWorkspaceStore } from '../stores/workspace'
import type {
  AnalysisComparison,
  AnalysisOverview,
  AnalysisTaskRow,
  AnalysisTaskView,
  ComparisonTeam,
  DepartmentNode,
} from '../api/types'
import { daysAgo, today } from '../utils/date'

const ws = useWorkspaceStore()
const activeTab = ref<'team' | 'compare'>('team')

const overview = ref<AnalysisOverview | null>(null)
const detail = ref<AnalysisTaskView | null>(null)
const loading = ref(false)
const running = ref(false)
const runDialog = reactive({
  visible: false,
  range: [daysAgo(6), today()] as string[],
})

const comparisons = ref<AnalysisComparison[]>([])
const compareDetail = ref<AnalysisComparison | null>(null)
const compareLoading = ref(false)
const compareRunning = ref(false)
const compareDialog = reactive({
  visible: false,
  range: [daysAgo(6), today()] as string[],
  departmentId: '',
  teamIds: [] as string[],
})

const teamOptions = computed(() => ws.teams.map((t) => ({ label: t.name, value: t.team_id })))
const departmentOptions = computed(() => {
  const out: Array<{ label: string; value: string }> = []
  const walk = (nodes: DepartmentNode[], depth: number) => {
    nodes.forEach((node) => {
      out.push({ label: `${'　'.repeat(depth)}${node.name}`, value: node.id })
      walk(node.children || [], depth + 1)
    })
  }
  walk(ws.departments, 0)
  return out
})

async function load() {
  if (!ws.currentTeamId) {
    overview.value = null
    detail.value = null
    return
  }
  loading.value = true
  try {
    overview.value = await callApi<AnalysisOverview>('getAnalysisOverview', {
      teamId: ws.currentTeamId,
    })
    detail.value = overview.value.latest
  } catch (e: any) {
    ElMessage.error(e?.message || '分析数据加载失败')
  } finally {
    loading.value = false
  }
}

async function loadCompare() {
  if (!ws.currentWorkspaceId) {
    comparisons.value = []
    compareDetail.value = null
    return
  }
  compareLoading.value = true
  try {
    comparisons.value = await callApi<AnalysisComparison[]>('listAnalysisComparisons', {
      workspaceId: ws.currentWorkspaceId,
      limit: 30,
    })
    const current = compareDetail.value
    if (current) {
      compareDetail.value = comparisons.value.find((item) => item.id === current.id)
        || comparisons.value[0]
        || null
    } else {
      compareDetail.value = comparisons.value[0] || null
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '横向对比加载失败')
  } finally {
    compareLoading.value = false
  }
}

onMounted(async () => {
  if (!ws.spaces.length) {
    try {
      await ws.loadSpaces()
    } catch {
      return
    }
  }
  await load()
})

watch(() => ws.currentTeamId, load)

watch(() => ws.currentWorkspaceId, async () => {
  await load()
  if (activeTab.value === 'compare') await loadCompare()
})

watch(activeTab, async (tab) => {
  if (tab !== 'compare') return
  if (!ws.departments.length) {
    try {
      await ws.loadDepartments()
    } catch {
      /* 部门筛选可选，加载失败不阻断对比 */
    }
  }
  await loadCompare()
})

async function openTask(id: string) {
  try {
    detail.value = await callApi<AnalysisTaskView>('getAnalysisTask', { id })
  } catch (e: any) {
    ElMessage.error(e?.message || '分析结果加载失败')
  }
}

function openRunDialog() {
  if (!ws.currentTeamId) {
    ElMessage.warning('请先选择团队')
    return
  }
  runDialog.range = [daysAgo(6), today()]
  runDialog.visible = true
}

async function runAnalysis() {
  if (!ws.currentTeamId) return
  const [from, to] = runDialog.range || []
  if (!from || !to) {
    ElMessage.warning('请选择分析周期')
    return
  }
  running.value = true
  try {
    await callApi('runAnalysis', { teamId: ws.currentTeamId, from, to })
    ElMessage.success('分析已完成')
    runDialog.visible = false
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '分析执行失败')
  } finally {
    running.value = false
  }
}

async function retryTask(row: AnalysisTaskRow) {
  running.value = true
  try {
    await callApi('retryAnalysisTask', { id: row.id })
    ElMessage.success('重试已完成')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '重试失败')
  } finally {
    running.value = false
  }
}

async function openCompareDialog() {
  if (!ws.currentWorkspaceId) {
    ElMessage.warning('请先选择工作空间')
    return
  }
  compareDialog.range = [daysAgo(6), today()]
  compareDialog.departmentId = ''
  compareDialog.teamIds = []
  compareDialog.visible = true
  if (!ws.departments.length) {
    try {
      await ws.loadDepartments()
    } catch {
      /* 部门筛选可选 */
    }
  }
}

async function runCompare() {
  if (!ws.currentWorkspaceId) return
  const [from, to] = compareDialog.range || []
  if (!from || !to) {
    ElMessage.warning('请选择对比周期')
    return
  }
  compareRunning.value = true
  try {
    const payload: Record<string, unknown> = {
      workspaceId: ws.currentWorkspaceId,
      from,
      to,
    }
    if (compareDialog.departmentId) payload.departmentId = compareDialog.departmentId
    if (compareDialog.teamIds.length) payload.teamIds = compareDialog.teamIds
    const result = await callApi<AnalysisComparison>('runAnalysisCompare', payload)
    ElMessage.success(result.reused ? '已复用既有对比结果' : '横向对比已完成')
    compareDialog.visible = false
    await loadCompare()
    compareDetail.value = result
  } catch (e: any) {
    ElMessage.error(e?.message || '横向对比失败')
  } finally {
    compareRunning.value = false
  }
}

function levelType(level: string): string {
  return level === 'critical' ? 'danger' : level === 'warning' ? 'warning' : 'info'
}

function compareStatusType(status: string): string {
  if (status === 'success') return 'success'
  if (status === 'partial') return 'warning'
  if (status === 'failed') return 'danger'
  return 'info'
}

function findingText(row: ComparisonTeam): string {
  const counts = row.findings || { critical: 0, warning: 0, info: 0 }
  return `${counts.critical}/${counts.warning}/${counts.info}`
}
</script>

<template>
  <div class="page">
    <PageHeader title="分析结果" description="确定性指标与规则执行结果">
      <el-button
        v-if="activeTab === 'team'"
        type="primary"
        :disabled="!ws.currentTeamId"
        @click="openRunDialog"
      >执行分析</el-button>
      <el-button
        v-else
        type="primary"
        :disabled="!ws.currentWorkspaceId"
        @click="openCompareDialog"
      >新建横向对比</el-button>
    </PageHeader>

    <el-tabs v-model="activeTab" class="analysis-tabs">
      <el-tab-pane label="团队分析" name="team">
        <div v-loading="loading">
          <el-row :gutter="16" class="page-card">
            <el-col :span="8">
              <el-card shadow="never">
                <div class="stat-label">分析任务</div>
                <div class="stat-value">{{ overview?.taskCount ?? 0 }}</div>
              </el-card>
            </el-col>
            <el-col :span="8">
              <el-card shadow="never">
                <div class="stat-label">发现总数</div>
                <div class="stat-value">{{ overview?.findingCount ?? 0 }}</div>
              </el-card>
            </el-col>
            <el-col :span="8">
              <el-card shadow="never">
                <div class="stat-label">最近执行</div>
                <div class="stat-value small">
                  {{ overview?.latest ? `${overview.latest.task.from} ~ ${overview.latest.task.to}` : '暂无' }}
                </div>
              </el-card>
            </el-col>
          </el-row>

          <el-row :gutter="16">
            <el-col :span="9">
              <el-card shadow="never" header="分析任务">
                <el-table :data="overview?.tasks || []" size="small" empty-text="暂无分析任务">
                  <el-table-column prop="from" label="开始" min-width="100" />
                  <el-table-column prop="to" label="结束" min-width="100" />
                  <el-table-column prop="statusText" label="状态" width="90" />
                  <el-table-column label="操作" width="120">
                    <template #default="{ row }">
                      <el-button link type="primary" @click="openTask(row.id)">查看</el-button>
                      <el-button
                        v-if="row.status === 'failed'"
                        link
                        type="warning"
                        :loading="running"
                        @click="retryTask(row)"
                      >重试</el-button>
                    </template>
                  </el-table-column>
                </el-table>
              </el-card>
            </el-col>

            <el-col :span="15">
              <el-card shadow="never">
                <template #header>
                  <span>发现明细</span>
                  <span v-if="detail" class="muted detail-sub">
                    {{ detail.task.from }} ~ {{ detail.task.to }} · {{ detail.task.statusText }}
                  </span>
                </template>

                <el-table :data="detail?.findings || []" size="small" empty-text="暂无异常发现">
                  <el-table-column prop="levelText" label="级别" width="90">
                    <template #default="{ row }">
                      <el-tag :type="levelType(row.level)" size="small">{{ row.levelText }}</el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column prop="title" label="发现" min-width="200" />
                  <el-table-column prop="findingCode" label="编码" min-width="130" />
                  <el-table-column prop="ruleCode" label="规则" min-width="130" />
                </el-table>

                <div v-if="detail?.result?.reportText" class="report">
                  <div class="report-title">分析报告</div>
                  <pre class="report-text">{{ detail.result.reportText }}</pre>
                </div>
              </el-card>
            </el-col>
          </el-row>
        </div>
      </el-tab-pane>

      <el-tab-pane label="横向对比" name="compare">
        <el-row :gutter="16">
          <el-col :span="9">
            <el-card shadow="never" header="对比记录">
              <el-table
                v-loading="compareLoading"
                :data="comparisons"
                size="small"
                empty-text="暂无对比记录"
              >
                <el-table-column prop="from" label="开始" min-width="100" />
                <el-table-column prop="to" label="结束" min-width="100" />
                <el-table-column label="状态" width="100">
                  <template #default="{ row }">
                    <el-tag :type="compareStatusType(row.status)" size="small">
                      {{ row.statusText }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="操作" width="80">
                  <template #default="{ row }">
                    <el-button link type="primary" @click="compareDetail = row">查看</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-card>
          </el-col>

          <el-col :span="15">
            <el-card shadow="never">
              <template #header>
                <span>团队对比</span>
                <span v-if="compareDetail" class="muted detail-sub">
                  {{ compareDetail.from }} ~ {{ compareDetail.to }} · {{ compareDetail.statusText }}
                </span>
              </template>

              <div v-if="compareDetail?.summary" class="compare-totals">
                <span>团队 {{ compareDetail.summary.totals.teamCount }}</span>
                <span>应提交 {{ compareDetail.summary.totals.expectedCount }} 人次</span>
                <span>已提交 {{ compareDetail.summary.totals.submittedCount }} 人次</span>
                <span>提交率 {{ compareDetail.summary.totals.submitRateText }}</span>
              </div>

              <el-table
                :data="compareDetail?.summary?.teams || []"
                size="small"
                empty-text="请选择一条对比记录"
              >
                <el-table-column prop="teamName" label="团队" min-width="140" />
                <el-table-column label="应提交" width="90">
                  <template #default="{ row }">{{ row.expectedCount ?? '—' }}</template>
                </el-table-column>
                <el-table-column label="已提交" width="90">
                  <template #default="{ row }">{{ row.submittedCount ?? '—' }}</template>
                </el-table-column>
                <el-table-column prop="submitRateText" label="提交率" width="100" />
                <el-table-column label="异常（严/警/提）" width="130">
                  <template #default="{ row }">
                    <span v-if="row.status === 'failed'" class="danger-text">执行失败</span>
                    <span v-else>{{ findingText(row) }}</span>
                  </template>
                </el-table-column>
                <el-table-column prop="errorMessage" label="备注" min-width="150" />
              </el-table>

              <div v-if="compareDetail?.errorMessage" class="muted detail-sub compare-error">
                {{ compareDetail.errorMessage }}
              </div>
            </el-card>
          </el-col>
        </el-row>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="runDialog.visible" title="执行分析" width="420px">
      <el-form label-width="90px">
        <el-form-item label="分析周期">
          <el-date-picker
            v-model="runDialog.range"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
        </el-form-item>
      </el-form>
      <div class="muted run-tip">重复执行同一团队/周期/规则版本会复用既有结果，不会产生重复报告。</div>
      <template #footer>
        <el-button @click="runDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="running" @click="runAnalysis">开始分析</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="compareDialog.visible" title="新建横向对比" width="520px">
      <el-form label-width="90px">
        <el-form-item label="对比周期">
          <el-date-picker
            v-model="compareDialog.range"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
        </el-form-item>
        <el-form-item label="部门筛选">
          <el-select v-model="compareDialog.departmentId" clearable placeholder="不筛选（权限范围内全部团队）">
            <el-option
              v-for="item in departmentOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="选择团队">
          <el-select
            v-model="compareDialog.teamIds"
            multiple
            clearable
            placeholder="不选则自动对比全部可对比团队"
          >
            <el-option
              v-for="item in teamOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <div class="muted run-tip">
        至少需要 2 个团队；同一空间/团队集合/周期/规则版本重复执行会复用既有结果。
      </div>
      <template #footer>
        <el-button @click="compareDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="compareRunning" @click="runCompare">开始对比</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.analysis-tabs {
  margin-top: 4px;
}

.stat-label {
  font-size: 13px;
  color: var(--el-text-color-placeholder);
}

.stat-value {
  margin-top: 8px;
  font-size: 26px;
  font-weight: 600;
}

.stat-value.small {
  font-size: 16px;
  font-weight: 500;
}

.detail-sub {
  margin-left: 12px;
  font-size: 12px;
}

.report {
  margin-top: 16px;
}

.report-title {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 8px;
}

.report-text {
  margin: 0;
  padding: 12px;
  background: var(--glass-bg);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.run-tip {
  font-size: 12px;
  margin-bottom: 8px;
}

.compare-totals {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 12px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.compare-error {
  margin-left: 0;
  margin-top: 10px;
}

.danger-text {
  color: var(--el-color-danger);
}
</style>
