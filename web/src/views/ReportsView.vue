<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import ExportButton from '../components/ExportButton.vue'
import { useWorkspaceStore } from '../stores/workspace'
import type { AnalysisComparison, DepartmentNode } from '../api/types'
import { daysAgo, today } from '../utils/date'

const ws = useWorkspaceStore()
const activeTab = ref<'team' | 'personal' | 'ranking' | 'compare'>('team')

const period = ref<[string, string]>([daysAgo(6), today()])
const reportTeamId = ref(ws.currentTeamId)
const departmentId = ref('')

const comparisons = ref<AnalysisComparison[]>([])
const comparisonId = ref('')
const comparisonLoading = ref(false)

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
const teamName = computed(() => ws.teams.find((t) => t.team_id === reportTeamId.value)?.name || reportTeamId.value)
const comparison = computed(() => comparisons.value.find((item) => item.id === comparisonId.value))

const dateRange = computed(() => ({
  startDate: period.value?.[0] || '',
  endDate: period.value?.[1] || '',
}))
const hasPeriod = computed(() => Boolean(period.value?.[0] && period.value?.[1]))

const teamPayload = computed(() => ({
  type: 'team',
  teamId: reportTeamId.value,
  ...dateRange.value,
}))
const personalPayload = computed(() => ({
  type: 'personal',
  teamId: reportTeamId.value,
  ...dateRange.value,
}))
const rankingPayload = computed(() => ({
  type: 'ranking',
  workspaceId: ws.currentWorkspaceId,
  departmentId: departmentId.value || undefined,
  ...dateRange.value,
}))
const comparePayload = computed(() => ({
  type: 'compare',
  comparisonId: comparisonId.value,
}))

function suffix() {
  return hasPeriod.value ? `${dateRange.value.startDate}_${dateRange.value.endDate}` : ''
}

const teamFilename = computed(() => `team_${reportTeamId.value}_${suffix()}.xlsx`)
const personalFilename = computed(() => `personal_${reportTeamId.value}_${suffix()}.xlsx`)
const rankingFilename = computed(() => `ranking_${ws.currentWorkspaceId}_${suffix()}.xlsx`)
const compareFilename = computed(() => `compare_${comparisonId.value || 'report'}.xlsx`)

async function loadComparisons() {
  if (!ws.currentWorkspaceId) {
    comparisons.value = []
    comparisonId.value = ''
    return
  }
  comparisonLoading.value = true
  try {
    comparisons.value = await callApi<AnalysisComparison[]>('listAnalysisComparisons', {
      workspaceId: ws.currentWorkspaceId,
      limit: 50,
    })
    if (!comparisons.value.some((item) => item.id === comparisonId.value)) {
      comparisonId.value = comparisons.value[0]?.id || ''
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '对比记录加载失败')
  } finally {
    comparisonLoading.value = false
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
  reportTeamId.value = ws.currentTeamId
  if (!ws.departments.length) {
    try {
      await ws.loadDepartments()
    } catch {
      /* 部门筛选可选 */
    }
  }
})

watch(() => ws.currentWorkspaceId, async () => {
  reportTeamId.value = ws.currentTeamId
  departmentId.value = ''
  comparisons.value = []
  comparisonId.value = ''
  if (!ws.departments.length) {
    try {
      await ws.loadDepartments()
    } catch {
      /* ignore */
    }
  }
  if (activeTab.value === 'compare') await loadComparisons()
})

watch(activeTab, async (tab) => {
  if (tab === 'compare') await loadComparisons()
})

watch(() => ws.currentTeamId, (id) => {
  if (!reportTeamId.value) reportTeamId.value = id
})
</script>

<template>
  <div class="page">
    <PageHeader title="报表中心" description="按统一口径导出 Excel；空分母显示「数据不足」，不补零" />

    <el-card shadow="never">
      <el-form label-width="90px" class="report-form">
        <el-form-item label="统计周期">
          <el-date-picker
            v-model="period"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
        </el-form-item>
      </el-form>

      <el-tabs v-model="activeTab">
        <el-tab-pane label="团队周期报表" name="team">
          <div class="report-row">
            <el-select v-model="reportTeamId" placeholder="选择团队" class="team-select">
              <el-option
                v-for="item in teamOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <ExportButton
              endpoint="/api/export/report"
              :payload="teamPayload"
              :filename="teamFilename"
              :disabled="!reportTeamId || !hasPeriod"
            />
          </div>
          <div class="muted report-tip">
            包含汇总、每日、成员统计、字段合计/均值、数据质量、异常发现（最近一次成功分析）。
          </div>
        </el-tab-pane>

        <el-tab-pane label="个人统计明细" name="personal">
          <div class="report-row">
            <el-select v-model="reportTeamId" placeholder="选择团队" class="team-select">
              <el-option
                v-for="item in teamOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <ExportButton
              endpoint="/api/export/report"
              :payload="personalPayload"
              :filename="personalFilename"
              :disabled="!reportTeamId || !hasPeriod"
            />
          </div>
          <div class="muted report-tip">
            按成员导出应提交/已提交天数、提交率、逾期、补录与连续天数。
          </div>
        </el-tab-pane>

        <el-tab-pane label="空间/部门排行" name="ranking">
          <div class="report-row">
            <el-select v-model="departmentId" clearable placeholder="全部部门" class="team-select">
              <el-option
                v-for="item in departmentOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <ExportButton
              endpoint="/api/export/report"
              :payload="rankingPayload"
              :filename="rankingFilename"
              :disabled="!ws.currentWorkspaceId || !hasPeriod"
            />
          </div>
          <div class="muted report-tip">
            按权限范围导出团队提交率排行；部门负责人仅能看到本人负责的部门子树。
          </div>
        </el-tab-pane>

        <el-tab-pane label="横向对比报表" name="compare">
          <div class="report-row">
            <el-select
              v-model="comparisonId"
              placeholder="选择对比记录"
              class="team-select"
              :loading="comparisonLoading"
              no-data-text="暂无对比记录，请先在分析页创建"
            >
              <el-option
                v-for="item in comparisons"
                :key="item.id"
                :label="`${item.from} ~ ${item.to} · ${item.statusText}`"
                :value="item.id"
              />
            </el-select>
            <ExportButton
              endpoint="/api/export/report"
              :payload="comparePayload"
              :filename="compareFilename"
              :disabled="!comparisonId"
            />
          </div>
          <div class="muted report-tip">
            导出已生成的对比记录快照（含汇总与逐团队指标），不会触发新的分析任务。
            <span v-if="comparison">当前快照：{{ comparison.dataSnapshotTime || '—' }}</span>
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<style scoped>
.report-form {
  max-width: 520px;
}

.report-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 4px;
}

.team-select {
  width: 280px;
}

.report-tip {
  margin-top: 12px;
  font-size: 12px;
}
</style>
