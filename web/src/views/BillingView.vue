<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import { useWorkspaceStore } from '../stores/workspace'
import type {
  BillingOrderCreateResponse,
  BillingOrderPage,
  BillingOrderReviewResponse,
  BillingOrderRow,
  BillingPayment,
  BillingPlanRow,
  BillingPlansResponse,
  BillingResponse,
  PlanSummary,
  WorkspaceBilling,
  WorkspaceSubscriptionPage,
  WorkspaceSubscriptionRow,
} from '../api/types'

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
  wechat_personal: '微信收款',
}
const ORDER_STATUS_TEXT: Record<string, string> = {
  pending: '待支付',
  reviewing: '待审核',
  approved: '已开通',
  rejected: '已驳回',
  expired: '已关闭',
}
const ORDER_STATUS_TYPE: Record<string, string> = {
  pending: 'warning',
  reviewing: 'primary',
  approved: 'success',
  rejected: 'danger',
  expired: 'info',
}
const MONTH_OPTIONS = [1, 3, 6, 12]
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

interface PlanForm {
  isNew: boolean
  code: string
  name: string
  usePlanSeat: boolean
  seatLimit: number
  features: string[]
  priceMonth: number
  status: string
  sort: number
}

const billing = ref<WorkspaceBilling | null>(null)
const plans = ref<PlanSummary[]>([])
const platformAdmin = ref(false)
const payment = ref<BillingPayment | null>(null)
const loading = ref(false)
const saving = ref(false)
const activeTab = ref('space')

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
const expiryTips = computed(() => {
  const value = billing.value
  if (!value) return ''
  if (value.expired) return '当前套餐已过期，请联系空间管理员续费或调整套餐'
  if (value.expiringSoon && value.expiresInDays != null) {
    return `套餐将在 ${value.expiresInDays} 天后到期，请及时续费或调整套餐`
  }
  return ''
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
  const workspaceId = ws.currentWorkspaceId
  if (!workspaceId) return
  loading.value = true
  try {
    const data = await callApi<BillingResponse>('getWorkspaceBilling', { workspaceId })
    if (workspaceId !== ws.currentWorkspaceId) return
    billing.value = data.billing
    plans.value = data.plans
    platformAdmin.value = Boolean(data.platformAdmin)
    payment.value = data.payment || null
    syncForm(data.billing)
  } catch (e: any) {
    if (workspaceId !== ws.currentWorkspaceId) return
    ElMessage.error(e?.message || '套餐信息加载失败')
  } finally {
    if (workspaceId === ws.currentWorkspaceId) loading.value = false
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

// ---------------------------------------------------------------- 平台套餐目录

const adminPlans = ref<BillingPlanRow[]>([])
const featureOptions = ref<string[]>([])
const planLoading = ref(false)
const planSaving = ref(false)
const planDialog = ref(false)
const planForm = reactive<PlanForm>({
  isNew: true,
  code: '',
  name: '',
  usePlanSeat: true,
  seatLimit: 10,
  features: [],
  priceMonth: 0,
  status: 'active',
  sort: 0,
})

async function loadPlatformPlans() {
  if (!platformAdmin.value) return
  planLoading.value = true
  try {
    const data = await callApi<BillingPlansResponse>('listBillingPlans', {})
    adminPlans.value = data.plans
    featureOptions.value = data.features
  } catch (e: any) {
    ElMessage.error(e?.message || '套餐目录加载失败')
  } finally {
    planLoading.value = false
  }
}

function openCreatePlan() {
  planForm.isNew = true
  planForm.code = ''
  planForm.name = ''
  planForm.usePlanSeat = true
  planForm.seatLimit = 10
  planForm.features = []
  planForm.priceMonth = 0
  planForm.status = 'active'
  const lastPlan = adminPlans.value[adminPlans.value.length - 1]
  planForm.sort = (lastPlan?.sort || 0) + 10
  planDialog.value = true
}

function openEditPlan(row: BillingPlanRow) {
  planForm.isNew = false
  planForm.code = row.code
  planForm.name = row.name
  planForm.usePlanSeat = row.seatLimit == null
  planForm.seatLimit = row.seatLimit ?? 10
  planForm.features = [...row.features]
  planForm.priceMonth = row.priceMonth
  planForm.status = row.status
  planForm.sort = row.sort
  planDialog.value = true
}

async function savePlan() {
  if (!planForm.code.trim() || !planForm.name.trim()) {
    ElMessage.warning('请填写套餐编码与名称')
    return
  }
  planSaving.value = true
  try {
    await callApi('saveBillingPlan', {
      code: planForm.code.trim(),
      name: planForm.name.trim(),
      seatLimit: planForm.usePlanSeat ? null : planForm.seatLimit,
      features: planForm.features,
      priceMonth: planForm.priceMonth,
      status: planForm.status,
      sort: planForm.sort,
    })
    ElMessage.success('套餐已保存')
    planDialog.value = false
    await loadPlatformPlans()
  } catch (e: any) {
    ElMessage.error(e?.message || '套餐保存失败')
  } finally {
    planSaving.value = false
  }
}

// ---------------------------------------------------------------- 跨空间订阅总览

const subLoading = ref(false)
const subRows = ref<WorkspaceSubscriptionRow[]>([])
const subTotal = ref(0)
const subPage = ref(1)
const subPageSize = ref(20)
const subFilters = reactive({ status: '', planCode: '', keyword: '' })

async function loadSubscriptions() {
  if (!platformAdmin.value) return
  subLoading.value = true
  try {
    const data = await callApi<WorkspaceSubscriptionPage>('listWorkspaceSubscriptions', {
      status: subFilters.status,
      planCode: subFilters.planCode,
      keyword: subFilters.keyword.trim(),
      page: subPage.value - 1,
      pageSize: subPageSize.value,
    })
    subRows.value = data.items
    subTotal.value = data.total
  } catch (e: any) {
    ElMessage.error(e?.message || '订阅总览加载失败')
  } finally {
    subLoading.value = false
  }
}

function resetSubFilters() {
  subFilters.status = ''
  subFilters.planCode = ''
  subFilters.keyword = ''
  subPage.value = 1
  loadSubscriptions()
}

// ---------------------------------------------------------------- 空间订单（P15）

const orderLoading = ref(false)
const orderRows = ref<BillingOrderRow[]>([])
const orderTotal = ref(0)
const orderPage = ref(1)
const orderPageSize = ref(10)
const orderStatusFilter = ref('')
const orderDialog = ref(false)
const orderSaving = ref(false)
const orderForm = reactive({ planCode: '', months: 1 })
const payDialog = ref(false)
const payOrder = ref<BillingOrderRow | null>(null)
const proofSaving = ref(false)
const proofForm = reactive({ text: '', note: '' })

const orderAmount = computed(() => {
  const plan = plans.value.find((item) => item.code === orderForm.planCode)
  return plan ? Number((plan.priceMonth * orderForm.months).toFixed(2)) : 0
})

async function loadOrders() {
  const workspaceId = ws.currentWorkspaceId
  if (!workspaceId) return
  orderLoading.value = true
  try {
    const data = await callApi<BillingOrderPage>('listBillingOrders', {
      workspaceId,
      status: orderStatusFilter.value,
      page: orderPage.value - 1,
      pageSize: orderPageSize.value,
    })
    if (workspaceId !== ws.currentWorkspaceId) return
    orderRows.value = data.items
    orderTotal.value = data.total
  } catch (e: any) {
    if (workspaceId !== ws.currentWorkspaceId) return
    ElMessage.error(e?.message || '订单加载失败')
  } finally {
    if (workspaceId === ws.currentWorkspaceId) orderLoading.value = false
  }
}

function openCreateOrder() {
  const firstPaid = plans.value.find((plan) => plan.priceMonth > 0)
  orderForm.planCode = firstPaid?.code || plans.value[0]?.code || ''
  orderForm.months = 1
  orderDialog.value = true
}

async function createOrder() {
  const workspaceId = ws.currentWorkspaceId
  if (!workspaceId) return
  if (!orderForm.planCode) {
    ElMessage.warning('请选择套餐')
    return
  }
  orderSaving.value = true
  try {
    const data = await callApi<BillingOrderCreateResponse>('createBillingOrder', {
      workspaceId,
      planCode: orderForm.planCode,
      months: orderForm.months,
    })
    if (workspaceId !== ws.currentWorkspaceId || data.order.workspaceId !== workspaceId) return
    orderDialog.value = false
    payment.value = data.payment
    openPay(data.order)
    await loadOrders()
  } catch (e: any) {
    if (workspaceId !== ws.currentWorkspaceId) return
    ElMessage.error(e?.message || '订单创建失败')
  } finally {
    if (workspaceId === ws.currentWorkspaceId) orderSaving.value = false
  }
}

function openPay(row: BillingOrderRow) {
  payOrder.value = row
  proofForm.text = row.proofText || ''
  proofForm.note = row.proofNote || ''
  payDialog.value = true
}

async function submitProof() {
  const currentOrder = payOrder.value
  const workspaceId = ws.currentWorkspaceId
  if (!currentOrder) return
  if (!workspaceId || currentOrder.workspaceId !== workspaceId) {
    payDialog.value = false
    payOrder.value = null
    proofForm.text = ''
    proofForm.note = ''
    ElMessage.warning('订单所属空间已变化，请重新打开支付弹窗')
    if (workspaceId) await loadOrders()
    return
  }
  if (!proofForm.text.trim()) {
    ElMessage.warning('请填写微信交易单号')
    return
  }
  proofSaving.value = true
  try {
    const data = await callApi<{ order: BillingOrderRow }>('submitBillingProof', {
      orderId: currentOrder.id,
      proofText: proofForm.text.trim(),
      proofNote: proofForm.note.trim(),
    })
    if (workspaceId !== ws.currentWorkspaceId) return
    payOrder.value = data.order
    payDialog.value = false
    ElMessage.success('凭证已提交，等待平台审核')
    await loadOrders()
  } catch (e: any) {
    if (workspaceId !== ws.currentWorkspaceId) return
    ElMessage.error(e?.message || '凭证提交失败')
  } finally {
    if (workspaceId === ws.currentWorkspaceId) proofSaving.value = false
  }
}

// ---------------------------------------------------------------- 平台订单审核（P15）

const reviewLoading = ref(false)
const reviewRows = ref<BillingOrderRow[]>([])
const reviewTotal = ref(0)
const reviewPage = ref(1)
const reviewPageSize = ref(10)
const reviewStatus = ref('reviewing')
const reviewKeyword = ref('')
const reviewDialog = ref(false)
const reviewRow = ref<BillingOrderRow | null>(null)
const reviewSaving = ref(false)
const reviewForm = reactive({ approve: true, note: '' })

async function loadReviewOrders() {
  if (!platformAdmin.value) return
  reviewLoading.value = true
  try {
    const data = await callApi<BillingOrderPage>('listBillingOrders', {
      status: reviewStatus.value,
      keyword: reviewKeyword.value.trim(),
      page: reviewPage.value - 1,
      pageSize: reviewPageSize.value,
    })
    reviewRows.value = data.items
    reviewTotal.value = data.total
  } catch (e: any) {
    ElMessage.error(e?.message || '订单审核列表加载失败')
  } finally {
    reviewLoading.value = false
  }
}

function openReview(row: BillingOrderRow) {
  reviewRow.value = row
  reviewForm.approve = true
  reviewForm.note = ''
  reviewDialog.value = true
}

async function submitReview() {
  if (!reviewRow.value) return
  if (!reviewForm.approve && !reviewForm.note.trim()) {
    ElMessage.warning('驳回时请填写原因')
    return
  }
  reviewSaving.value = true
  try {
    const data = await callApi<BillingOrderReviewResponse>('reviewBillingOrder', {
      orderId: reviewRow.value.id,
      approve: reviewForm.approve,
      reviewNote: reviewForm.note.trim(),
    })
    if (data.billing && data.order.workspaceId === ws.currentWorkspaceId) {
      billing.value = data.billing
      syncForm(data.billing)
    }
    reviewDialog.value = false
    ElMessage.success(reviewForm.approve ? '已通过并开通套餐' : '已驳回')
    await loadReviewOrders()
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '审核失败')
  } finally {
    reviewSaving.value = false
  }
}

function refreshActive() {
  if (activeTab.value === 'space') load()
  else if (activeTab.value === 'plans') loadPlatformPlans()
  else if (activeTab.value === 'orders') loadOrders()
  else if (activeTab.value === 'review') loadReviewOrders()
  else loadSubscriptions()
}

watch(activeTab, (tab) => {
  if (tab === 'plans') {
    loadPlatformPlans()
  } else if (tab === 'subs') {
    if (!adminPlans.value.length) loadPlatformPlans()
    loadSubscriptions()
  } else if (tab === 'orders') {
    loadOrders()
  } else if (tab === 'review') {
    loadReviewOrders()
  }
})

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
  orderRows.value = []
  orderTotal.value = 0
  orderPage.value = 1
  orderDialog.value = false
  orderSaving.value = false
  payDialog.value = false
  payOrder.value = null
  proofSaving.value = false
  proofForm.text = ''
  proofForm.note = ''
  load()
  if (activeTab.value === 'orders') loadOrders()
})
</script>

<template>
  <div class="page">
    <PageHeader title="套餐与席位" description="按工作空间订阅套餐，支持线下签约、手动分配与平台统一管理">
      <el-button :loading="loading || planLoading || subLoading" @click="refreshActive">刷新</el-button>
    </PageHeader>

    <el-alert
      v-if="expiryTips"
      :title="expiryTips"
      :type="billing?.expired ? 'error' : 'warning'"
      :closable="false"
      show-icon
      class="expiry-alert"
    />

    <el-tabs v-model="activeTab">
      <el-tab-pane label="当前空间" name="space">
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
      </el-tab-pane>

      <el-tab-pane v-if="canManage" label="套餐订单" name="orders">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span class="card-title">空间订单</span>
              <el-button type="primary" size="small" @click="openCreateOrder">新建订单</el-button>
            </div>
          </template>

          <div class="filters">
            <el-select v-model="orderStatusFilter" placeholder="全部状态" clearable class="filter-select">
              <el-option label="待支付" value="pending" />
              <el-option label="待审核" value="reviewing" />
              <el-option label="已开通" value="approved" />
              <el-option label="已驳回" value="rejected" />
              <el-option label="已关闭" value="expired" />
            </el-select>
            <el-button type="primary" @click="orderPage = 1; loadOrders()">查询</el-button>
          </div>

          <el-table v-loading="orderLoading" :data="orderRows" size="small" border>
            <el-table-column prop="orderNo" label="订单号" width="190" />
            <el-table-column prop="planName" label="套餐" width="110" />
            <el-table-column prop="months" label="月数" width="70" />
            <el-table-column label="金额" width="100">
              <template #default="{ row }">¥{{ row.amount }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="ORDER_STATUS_TYPE[row.status] || 'info'" size="small">
                  {{ ORDER_STATUS_TEXT[row.status] || row.status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="创建时间" min-width="170">
              <template #default="{ row }">{{ row.createdAt }}</template>
            </el-table-column>
            <el-table-column label="支付时限" min-width="170">
              <template #default="{ row }">{{ row.expiresAt || '—' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button v-if="row.status === 'pending'" link type="primary" size="small" @click="openPay(row)">
                  去支付
                </el-button>
                <span v-else class="muted">—</span>
              </template>
            </el-table-column>
          </el-table>

          <div class="pager">
            <el-pagination
              v-model:current-page="orderPage"
              :page-size="orderPageSize"
              :total="orderTotal"
              layout="total, prev, pager, next"
              @current-change="loadOrders"
            />
          </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="platformAdmin" label="套餐目录" name="plans">
        <el-card shadow="never" v-loading="planLoading">
          <template #header>
            <div class="card-head">
              <span class="card-title">全局套餐目录</span>
              <el-button type="primary" size="small" @click="openCreatePlan">新增套餐</el-button>
            </div>
          </template>

          <el-table :data="adminPlans" size="small" border>
            <el-table-column prop="code" label="编码" width="130" />
            <el-table-column prop="name" label="名称" width="140" />
            <el-table-column label="席位上限" width="100">
              <template #default="{ row }">{{ row.seatLimit ?? '不限' }}</template>
            </el-table-column>
            <el-table-column label="月费" width="100">
              <template #default="{ row }">¥{{ row.priceMonth }}</template>
            </el-table-column>
            <el-table-column label="权益" min-width="220">
              <template #default="{ row }">
                <el-tag v-for="feature in row.features" :key="feature" size="small" class="feature-tag">
                  {{ FEATURE_TEXT[feature] || feature }}
                </el-tag>
                <span v-if="!row.features.length" class="muted">—</span>
              </template>
            </el-table-column>
            <el-table-column prop="usageCount" label="使用空间" width="90" />
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="row.status === 'active' ? 'success' : 'info'" size="small">
                  {{ row.status === 'active' ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openEditPlan(row)">编辑</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="platformAdmin" label="空间订阅" name="subs">
        <el-card shadow="never">
          <div class="filters">
            <el-input v-model="subFilters.keyword" placeholder="空间名称 / 编码" clearable class="filter-input" />
            <el-select v-model="subFilters.planCode" placeholder="全部套餐" clearable class="filter-select">
              <el-option v-for="plan in adminPlans" :key="plan.code" :label="plan.name" :value="plan.code" />
            </el-select>
            <el-select v-model="subFilters.status" placeholder="全部状态" clearable class="filter-select">
              <el-option label="生效中" value="active" />
              <el-option label="试用中" value="trial" />
              <el-option label="已过期" value="expired" />
              <el-option label="已暂停" value="suspended" />
            </el-select>
            <el-button type="primary" @click="subPage = 1; loadSubscriptions()">查询</el-button>
            <el-button @click="resetSubFilters">重置</el-button>
          </div>

          <el-table v-loading="subLoading" :data="subRows" size="small" border>
            <el-table-column label="空间" min-width="180">
              <template #default="{ row }">
                <div>{{ row.workspaceName }}</div>
                <div class="muted mono">{{ row.workspaceCode }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="planName" label="套餐" width="110" />
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="STATUS_TYPE[row.status] || 'info'" size="small">
                  {{ STATUS_TEXT[row.status] || row.status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="席位" width="100">
              <template #default="{ row }">
                {{ row.seatsUsed }} / {{ row.seatLimit ?? '不限' }}
              </template>
            </el-table-column>
            <el-table-column label="到期时间" min-width="170">
              <template #default="{ row }">{{ row.expiresAt || '长期有效' }}</template>
            </el-table-column>
            <el-table-column label="剩余天数" width="100">
              <template #default="{ row }">
                <span v-if="row.expiresInDays == null" class="muted">—</span>
                <el-tag v-else :type="row.expiresInDays <= 7 ? 'warning' : 'info'" size="small">
                  {{ row.expiresInDays }} 天
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="来源" width="100">
              <template #default="{ row }">{{ SOURCE_TEXT[row.source || ''] || '—' }}</template>
            </el-table-column>
          </el-table>

          <div class="pager">
            <el-pagination
              v-model:current-page="subPage"
              :page-size="subPageSize"
              :total="subTotal"
              layout="total, prev, pager, next"
              @current-change="loadSubscriptions"
            />
          </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="platformAdmin" label="订单审核" name="review">
        <el-card shadow="never">
          <div class="filters">
            <el-input v-model="reviewKeyword" placeholder="订单号 / 空间 / 套餐" clearable class="filter-input" />
            <el-select v-model="reviewStatus" placeholder="全部状态" clearable class="filter-select">
              <el-option label="待审核" value="reviewing" />
              <el-option label="待支付" value="pending" />
              <el-option label="已开通" value="approved" />
              <el-option label="已驳回" value="rejected" />
              <el-option label="已关闭" value="expired" />
            </el-select>
            <el-button type="primary" @click="reviewPage = 1; loadReviewOrders()">查询</el-button>
          </div>

          <el-table v-loading="reviewLoading" :data="reviewRows" size="small" border>
            <el-table-column prop="orderNo" label="订单号" width="190" />
            <el-table-column label="空间" min-width="150">
              <template #default="{ row }">
                <div>{{ row.workspaceName || row.workspaceId }}</div>
                <div class="muted mono">{{ row.workspaceCode || '' }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="planName" label="套餐" width="110" />
            <el-table-column prop="months" label="月数" width="70" />
            <el-table-column label="金额" width="100">
              <template #default="{ row }">¥{{ row.amount }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="ORDER_STATUS_TYPE[row.status] || 'info'" size="small">
                  {{ ORDER_STATUS_TEXT[row.status] || row.status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="交易单号" min-width="150">
              <template #default="{ row }">{{ row.proofText || '—' }}</template>
            </el-table-column>
            <el-table-column label="提交时间" min-width="170">
              <template #default="{ row }">{{ row.submittedAt || '—' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="90" fixed="right">
              <template #default="{ row }">
                <el-button
                  link
                  type="primary"
                  size="small"
                  :disabled="row.status !== 'reviewing'"
                  @click="openReview(row)"
                >
                  审核
                </el-button>
              </template>
            </el-table-column>
          </el-table>

          <div class="pager">
            <el-pagination
              v-model:current-page="reviewPage"
              :page-size="reviewPageSize"
              :total="reviewTotal"
              layout="total, prev, pager, next"
              @current-change="loadReviewOrders"
            />
          </div>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="orderDialog" title="新建套餐订单" width="480px">
      <el-form label-position="top">
        <el-form-item label="套餐">
          <el-select v-model="orderForm.planCode" class="full">
            <el-option
              v-for="plan in plans.filter((item) => item.priceMonth > 0)"
              :key="plan.code"
              :label="`${plan.name}（¥${plan.priceMonth}/月）`"
              :value="plan.code"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="购买月数">
          <el-select v-model="orderForm.months" class="full">
            <el-option v-for="month in MONTH_OPTIONS" :key="month" :label="`${month} 个月`" :value="month" />
          </el-select>
        </el-form-item>
        <el-alert
          v-if="!plans.some((item) => item.priceMonth > 0)"
          title="当前没有设置月费的套餐，暂不支持下单"
          type="info"
          :closable="false"
          show-icon
        />
        <div class="amount-preview">应付金额：<strong>¥{{ orderAmount }}</strong></div>
      </el-form>

      <template #footer>
        <el-button @click="orderDialog = false">取消</el-button>
        <el-button
          type="primary"
          :loading="orderSaving"
          :disabled="orderAmount <= 0"
          @click="createOrder"
        >
          生成订单
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="payDialog" title="扫码支付并提交凭证" width="520px">
      <template v-if="payOrder">
        <div class="pay-summary">
          <div>订单号：<span class="mono">{{ payOrder.orderNo }}</span></div>
          <div>套餐：{{ payOrder.planName }} · {{ payOrder.months }} 个月</div>
          <div class="pay-amount">应付 ¥{{ payOrder.amount }}</div>
        </div>

        <div v-if="payment?.enabled" class="qr-box">
          <img :src="payment.personalQrUrl" alt="微信收款码" class="qr-image" />
          <div class="muted">
            请使用微信扫码转账{{ payment.payee ? `给 ${payment.payee}` : '' }}，
            并在备注中填写订单号
          </div>
        </div>
        <el-alert
          v-else
          title="收款码尚未配置，请联系平台管理员获取收款方式"
          type="warning"
          :closable="false"
          show-icon
          class="form-alert"
        />

        <el-form label-position="top" class="form">
          <el-form-item label="微信交易单号" required>
            <el-input v-model="proofForm.text" maxlength="128" placeholder="转账成功后填写微信账单中的交易单号" />
          </el-form-item>
          <el-form-item label="备注">
            <el-input v-model="proofForm.note" type="textarea" :rows="2" maxlength="255" show-word-limit />
          </el-form-item>
        </el-form>
      </template>

      <template #footer>
        <el-button @click="payDialog = false">稍后提交</el-button>
        <el-button type="primary" :loading="proofSaving" @click="submitProof">提交凭证</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="reviewDialog" title="审核套餐订单" width="520px">
      <template v-if="reviewRow">
        <div class="pay-summary">
          <div>订单号：<span class="mono">{{ reviewRow.orderNo }}</span></div>
          <div>空间：{{ reviewRow.workspaceName || reviewRow.workspaceId }}</div>
          <div>套餐：{{ reviewRow.planName }} · {{ reviewRow.months }} 个月</div>
          <div class="pay-amount">金额 ¥{{ reviewRow.amount }}</div>
          <div>交易单号：<span class="mono">{{ reviewRow.proofText || '—' }}</span></div>
          <div v-if="reviewRow.proofNote" class="muted">用户备注：{{ reviewRow.proofNote }}</div>
        </div>

        <el-form label-position="top" class="form">
          <el-form-item label="审核结果">
            <el-radio-group v-model="reviewForm.approve">
              <el-radio-button :label="true">通过并开通</el-radio-button>
              <el-radio-button :label="false">驳回</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item :label="reviewForm.approve ? '审核备注（可选）' : '驳回原因'">
            <el-input v-model="reviewForm.note" type="textarea" :rows="2" maxlength="255" show-word-limit />
          </el-form-item>
        </el-form>
      </template>

      <template #footer>
        <el-button @click="reviewDialog = false">取消</el-button>
        <el-button type="primary" :loading="reviewSaving" @click="submitReview">提交审核</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="planDialog" :title="planForm.isNew ? '新增套餐' : '编辑套餐'" width="560px">
      <el-form label-position="top">
        <div class="inline">
          <el-form-item label="套餐编码">
            <el-input v-model="planForm.code" :disabled="!planForm.isNew" placeholder="如 pro" />
          </el-form-item>
          <el-form-item label="套餐名称">
            <el-input v-model="planForm.name" placeholder="如 专业版" />
          </el-form-item>
        </div>

        <div class="inline">
          <el-form-item label="席位上限">
            <div class="seat-control">
              <el-switch v-model="planForm.usePlanSeat" active-text="不限席位" inactive-text="自定义" />
              <el-input-number
                v-model="planForm.seatLimit"
                :min="1"
                :disabled="planForm.usePlanSeat"
                controls-position="right"
              />
            </div>
          </el-form-item>
          <el-form-item label="月费（元）">
            <el-input-number v-model="planForm.priceMonth" :min="0" :precision="2" controls-position="right" />
          </el-form-item>
          <el-form-item label="排序">
            <el-input-number v-model="planForm.sort" :min="-9999" :max="9999" controls-position="right" />
          </el-form-item>
        </div>

        <el-form-item label="套餐状态">
          <el-select v-model="planForm.status" class="full">
            <el-option label="启用" value="active" />
            <el-option label="停用" value="inactive" />
          </el-select>
        </el-form-item>

        <el-form-item label="权益">
          <el-checkbox-group v-model="planForm.features">
            <el-checkbox v-for="feature in featureOptions" :key="feature" :label="feature">
              {{ FEATURE_TEXT[feature] || feature }}
            </el-checkbox>
          </el-checkbox-group>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="planDialog = false">取消</el-button>
        <el-button type="primary" :loading="planSaving" @click="savePlan">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.expiry-alert {
  margin-bottom: 12px;
}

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
  margin: 0 6px 6px 0;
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

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
}

.filter-input {
  width: 220px;
}

.filter-select {
  width: 150px;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
}

.amount-preview {
  margin-top: 8px;
  font-size: 15px;
}

.pay-summary {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 14px;
  font-size: 13px;
}

.pay-amount {
  font-size: 20px;
  font-weight: 600;
  color: #d14343;
}

.qr-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
  text-align: center;
}

.qr-image {
  width: 180px;
  height: 180px;
  object-fit: contain;
  border: 1px solid #eee;
  border-radius: 8px;
  padding: 8px;
}
</style>
