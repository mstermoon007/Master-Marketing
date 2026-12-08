<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import { useWorkspaceStore } from '../stores/workspace'
import type { BillingResponse, PlanSummary, WorkspaceBilling } from '../api/types'

const ws = useWorkspaceStore()

const STATUS_TEXT: Record<string, string> = {
  active: '生效中',
  trial: '试用中',
  expired: '已过期',
  suspended: '已暂停',
}
const STATUS_TYPE: Record<string, string> = {
  active: 'success',
  trial: 'warning',
  expired: 'danger',
  suspended: 'info',
}
const SOURCE_TEXT: Record<string, string> = {
  offline: '线下签约',
  manual: '手动分配',
  trial: '试用',
}
const FEATURE_TEXT: Record<string, string> = {
  teams: '团队管理',
  members: '成员管理',
  templates: '模板中心',
  entries: '数据填报',
  tasks: '填报任务',
  notifications: '消息通知',
  analysis: '数据分析',
  compare: '横向对比',
  export: '数据导出',
  audit: '操作审计',
  banners: '首页 Banner',
  api: '开放接口',
}

interface BillingForm {
  planCode: string
  status: string
  source: string
  usePlanSeat: boolean
  seatLimit: number
  startedLocal: string
  expiresLocal: string
  trialLocal: string
  note: string
}

const billing = ref<WorkspaceBilling | null>(null)
const plans = ref<PlanSummary[]>([])
const loading = ref(false)
const saving = ref(false)

const form = reactive<BillingForm>({
  planCode: '',
  status: 'active',
  source: 'manual',
  usePlanSeat: true,
  seatLimit: 10,
  startedLocal: '',
  expiresLocal: '',
  trialLocal: '',
  note: '',
})

const canManage = computed(() => ['owner', 'admin'].includes(ws.currentSpace?.role || ''))
const statusText = computed(() => STATUS_TEXT[billing.value?.status || ''] || billing.value?.status || '—')
const statusType = computed(() => (STATUS_TYPE[billing.value?.status || ''] || 'info') as any)
const seatPercent = computed(() => {
  const value = billing.value
  if (!value || value.seatLimit == null || value.seatLimit <= 0) return 0
  return Math.min(100, Math.round((value.seatsUsed / value.seatLimit) * 100))
})
const seatText = computed(() => {
  const value = billing.value
  if (!value) return '—'
  if (value.seatLimit == null) return `${value.seatsUsed} / 不限`
  return `${value.seatsUsed} / ${value.seatLimit}`
})

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function toIso(local: string): string | null {
  if (!local) return null
  const date = new Date(local.replace(' ', 'T'))
  if (Number.isNaN(date.getTime())) return null
  return date.toISOString()
}

function syncForm(value: WorkspaceBilling) {
  const sub = value.subscription
  const plan = value.plan
  form.planCode = plan?.code || ''
  form.status = sub?.status || 'active'
  form.source = sub?.source || 'manual'
  form.usePlanSeat = sub?.seatLimit == null
  form.seatLimit = sub?.seatLimit ?? plan?.seatLimit ?? 10
  form.startedLocal = toLocalInput(sub?.startedAt)
  form.expiresLocal = toLocalInput(sub?.expiresAt)
  form.trialLocal = toLocalInput(sub?.trialEndsAt)
  form.note = sub?.note || ''
}

async function load() {
  if (!ws.currentWorkspaceId) return
  loading.value = true
  try {
    const data = await callApi<BillingResponse>('getWorkspaceBilling', {
      workspaceId: ws.currentWorkspaceId,
    })
    billing.value = data.billing
    plans.value = data.plans
    syncForm(data.billing)
  } catch (e: any) {
    ElMessage.error(e?.message || '套餐信息加载失败')
  } finally {
    loading.value = false
  }
}

async function save() {
  if (!ws.currentWorkspaceId) return
  if (!form.planCode) {
    ElMessage.warning('请选择套餐')
    return
  }
  saving.value = true
  try {
    const data = await callApi<{ billing: WorkspaceBilling }>('saveWorkspaceBilling', {
      workspaceId: ws.currentWorkspaceId,
      planCode: form.planCode,
      status: form.status,
      source: form.source,
      seatLimit: form.usePlanSeat ? null : form.seatLimit,
      startedAt: toIso(form.startedLocal),
      expiresAt: toIso(form.expiresLocal),
      trialEndsAt: toIso(form.trialLocal),
      note: form.note.trim(),
    })
    billing.value = data.billing
    syncForm(data.billing)
    ElMessage.success('套餐已保存')
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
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

watch(() => ws.currentWorkspaceId, () => {
  load()
})
</script>

<template>
  <div class="page">
    <PageHeader title="套餐与席位" description="按工作空间订阅套餐，支持线下签约与手动分配席位">
      <el-button :loading="loading" @click="load">刷新</el-button>
    </PageHeader>

    <el-card shadow="never" v-loading="loading" class="summary-card">
      <template #header>
        <div class="card-head">
          <span class="card-title">当前套餐</span>
          <el-tag :type="statusType" size="small">{{ statusText }}</el-tag>
        </div>
      </template>

      <div class="metric-row">
        <div class="metric">
          <div class="metric-num">{{ billing?.plan?.name || '免费版' }}</div>
          <div class="metric-label muted">套餐</div>
        </div>
        <div class="metric">
          <div class="metric-num">{{ seatText }}</div>
          <div class="metric-label muted">已用 / 席位上限</div>
        </div>
        <div class="metric">
          <div class="metric-num">{{ billing?.seatRemaining ?? '不限' }}</div>
          <div class="metric-label muted">剩余席位</div>
        </div>
        <div class="metric">
          <div class="metric-num">¥{{ billing?.plan?.priceMonth ?? 0 }}</div>
          <div class="metric-label muted">月费</div>
        </div>
      </div>

      <el-progress
        :percentage="seatPercent"
        :status="billing?.expired ? 'exception' : undefined"
        :show-text="false"
        class="seat-progress"
      />

      <div class="meta">
        <span class="muted">订阅状态：{{ statusText }}</span>
        <span class="muted">到期时间：{{ billing?.subscription?.expiresAt || '长期有效' }}</span>
        <span class="muted">来源：{{ SOURCE_TEXT[billing?.subscription?.source || ''] || '—' }}</span>
      </div>

      <div class="features">
        <el-tag
          v-for="feature in billing?.features || []"
          :key="feature"
          size="small"
          class="feature-tag"
        >
          {{ FEATURE_TEXT[feature] || feature }}
        </el-tag>
        <span v-if="!billing?.features?.length" class="muted">暂无权益配置</span>
      </div>
    </el-card>

    <el-card shadow="never" class="form-card">
      <template #header>
        <div class="card-head">
          <span class="card-title">手动分配</span>
          <span class="muted">不接线上支付，签约后由空间所有者手动登记</span>
        </div>
      </template>

      <el-alert
        v-if="!canManage"
        title="仅工作空间所有者或管理员可以修改套餐"
        type="info"
        :closable="false"
        show-icon
        class="form-alert"
      />

      <el-form label-position="top" :disabled="!canManage" class="form">
        <div class="inline">
          <el-form-item label="套餐">
            <el-select v-model="form.planCode" class="full">
              <el-option v-for="plan in plans" :key="plan.code" :label="plan.name" :value="plan.code" />
            </el-select>
          </el-form-item>
          <el-form-item label="订阅状态">
            <el-select v-model="form.status" class="full">
              <el-option label="生效中" value="active" />
              <el-option label="试用中" value="trial" />
              <el-option label="已过期" value="expired" />
              <el-option label="已暂停" value="suspended" />
            </el-select>
          </el-form-item>
          <el-form-item label="来源">
            <el-select v-model="form.source" class="full">
              <el-option label="线下签约" value="offline" />
              <el-option label="手动分配" value="manual" />
              <el-option label="试用" value="trial" />
            </el-select>
          </el-form-item>
        </div>

        <div class="inline">
          <el-form-item label="席位上限">
            <div class="seat-control">
              <el-switch v-model="form.usePlanSeat" active-text="沿用套餐" inactive-text="自定义" />
              <el-input-number
                v-model="form.seatLimit"
                :min="1"
                :disabled="form.usePlanSeat"
                controls-position="right"
              />
            </div>
          </el-form-item>
          <el-form-item label="开始时间">
            <el-date-picker
              v-model="form.startedLocal"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              placeholder="保存时默认当前时间"
            />
          </el-form-item>
          <el-form-item label="到期时间">
            <el-date-picker
              v-model="form.expiresLocal"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              placeholder="长期有效"
            />
          </el-form-item>
          <el-form-item label="试用结束时间">
            <el-date-picker
              v-model="form.trialLocal"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              placeholder="仅试用状态需要"
            />
          </el-form-item>
        </div>

        <el-form-item label="备注">
          <el-input v-model="form.note" type="textarea" :rows="2" maxlength="255" show-word-limit />
        </el-form-item>

        <el-button type="primary" :loading="saving" :disabled="!canManage" @click="save">
          保存套餐
        </el-button>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.summary-card {
  margin-bottom: 16px;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.card-title {
  font-weight: 600;
}

.metric-row {
  display: flex;
  flex-wrap: wrap;
  gap: 32px;
}

.metric-num {
  font-size: 22px;
  font-weight: 600;
}

.metric-label {
  margin-top: 4px;
  font-size: 12px;
}

.seat-progress {
  margin: 18px 0 12px;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
  font-size: 13px;
}

.features {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.feature-tag {
  margin: 0;
}

.form-alert {
  margin-bottom: 14px;
}

.inline {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
}

.seat-control {
  display: flex;
  align-items: center;
  gap: 12px;
}

.full {
  width: 180px;
}

.form :deep(.el-form-item) {
  margin-bottom: 14px;
}
</style>
