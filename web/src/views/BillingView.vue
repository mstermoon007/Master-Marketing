<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import { useWorkspaceStore } from '../stores/workspace'
import type {
  BillingOrderPage,
  BillingOrderRow,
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
  active: '生效中', trial: '试用中', expired: '已过期', suspended: '已暂停',
}
const STATUS_TYPE: Record<string, string> = {
  active: 'success', trial: 'warning', expired: 'danger', suspended: 'info',
}
const SOURCE_TEXT: Record<string, string> = {
  offline: '线下签约', manual: '手动分配', trial: '试用', wechat_virtual: '小程序虚拟支付',
}
const ORDER_STATUS_TEXT: Record<string, string> = {
  pending: '结果确认中', delivered: '已发货', refunded: '已退款', closed: '已关闭',
}
const ORDER_STATUS_TYPE: Record<string, string> = {
  pending: 'warning', delivered: 'success', refunded: 'info', closed: 'info',
}
const FEATURE_TEXT: Record<string, string> = {
  teams: '团队管理', members: '成员管理', templates: '模板中心', entries: '数据填报',
  tasks: '填报任务', notifications: '消息通知', analysis: '数据分析', compare: '横向对比',
  export: '数据导出', audit: '操作审计', banners: '首页 Banner', api: '开放接口',
}

const billing = ref<WorkspaceBilling | null>(null)
const plans = ref<PlanSummary[]>([])
const platformAdmin = ref(false)
const paymentEnabled = ref(false)
const loading = ref(false)
const activeTab = ref('space')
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
  return value.seatLimit == null ? `${value.seatsUsed} / 不限` : `${value.seatsUsed} / ${value.seatLimit}`
})
const expiryTips = computed(() => {
  const value = billing.value
  if (!value) return ''
  if (value.expired) return '当前套餐已过期，请在微信小程序「我的 → 套餐订阅」中续费'
  if (value.expiringSoon && value.expiresInDays != null) {
    return `套餐将在 ${value.expiresInDays} 天后到期，请在微信小程序中及时续费`
  }
  return ''
})

function fen(value: number | null | undefined): string {
  return value == null ? '—' : `¥${(value / 100).toFixed(2)}`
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
    paymentEnabled.value = Boolean(data.payment?.enabled)
  } catch (e: any) {
    if (workspaceId === ws.currentWorkspaceId) ElMessage.error(e?.message || '套餐信息加载失败')
  } finally {
    if (workspaceId === ws.currentWorkspaceId) loading.value = false
  }
}

// ---------------------------------------------------------------- 平台套餐目录（只读）
const adminPlans = ref<BillingPlanRow[]>([])
const planLoading = ref(false)
async function loadPlatformPlans() {
  if (!platformAdmin.value) return
  planLoading.value = true
  try {
    const data = await callApi<BillingPlansResponse>('listBillingPlans', {})
    adminPlans.value = data.plans
  } catch (e: any) {
    ElMessage.error(e?.message || '套餐目录加载失败')
  } finally {
    planLoading.value = false
  }
}

// ---------------------------------------------------------------- 跨空间订阅（只读）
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

// ---------------------------------------------------------------- 空间订单（只读）
const orderLoading = ref(false)
const orderRows = ref<BillingOrderRow[]>([])
const orderTotal = ref(0)
const orderPage = ref(1)
const orderPageSize = ref(10)
const orderStatusFilter = ref('')
async function loadOrders() {
  const workspaceId = ws.currentWorkspaceId
  if (!workspaceId) return
  orderLoading.value = true
  try {
    const data = await callApi<BillingOrderPage>('listBillingOrders', {
      workspaceId, status: orderStatusFilter.value,
      page: orderPage.value - 1, pageSize: orderPageSize.value,
    })
    if (workspaceId !== ws.currentWorkspaceId) return
    orderRows.value = data.items
    orderTotal.value = data.total
  } catch (e: any) {
    if (workspaceId === ws.currentWorkspaceId) ElMessage.error(e?.message || '订单加载失败')
  } finally {
    if (workspaceId === ws.currentWorkspaceId) orderLoading.value = false
  }
}

// ---------------------------------------------------------------- 平台订单（只读）
const platformOrderLoading = ref(false)
const platformOrderRows = ref<BillingOrderRow[]>([])
const platformOrderTotal = ref(0)
const platformOrderPage = ref(1)
const platformOrderPageSize = ref(10)
const platformOrderFilters = reactive({ status: '', keyword: '' })
async function loadPlatformOrders() {
  if (!platformAdmin.value) return
  platformOrderLoading.value = true
  try {
    const data = await callApi<BillingOrderPage>('listBillingOrders', {
      status: platformOrderFilters.status,
      keyword: platformOrderFilters.keyword.trim(),
      page: platformOrderPage.value - 1,
      pageSize: platformOrderPageSize.value,
    })
    platformOrderRows.value = data.items
    platformOrderTotal.value = data.total
  } catch (e: any) {
    ElMessage.error(e?.message || '平台订单加载失败')
  } finally {
    platformOrderLoading.value = false
  }
}

function refreshActive() {
  if (activeTab.value === 'space') load()
  else if (activeTab.value === 'plans') loadPlatformPlans()
  else if (activeTab.value === 'orders') loadOrders()
  else if (activeTab.value === 'platformOrders') loadPlatformOrders()
  else loadSubscriptions()
}
watch(activeTab, (tab) => {
  if (tab === 'plans') loadPlatformPlans()
  else if (tab === 'subs') {
    if (!adminPlans.value.length) loadPlatformPlans()
    loadSubscriptions()
  } else if (tab === 'orders') loadOrders()
  else if (tab === 'platformOrders') loadPlatformOrders()
})
onMounted(async () => {
  if (!ws.spaces.length) {
    try { await ws.loadSpaces() } catch { return }
  }
  await load()
})
watch(() => ws.currentWorkspaceId, () => {
  orderRows.value = []
  orderTotal.value = 0
  orderPage.value = 1
  load()
  if (activeTab.value === 'orders') loadOrders()
})
</script>

<template>
  <div class="page">
    <PageHeader title="套餐与席位" description="套餐通过微信小程序虚拟支付开通；Web 后台仅提供只读查询">
      <el-button :loading="loading || planLoading || subLoading" @click="refreshActive">刷新</el-button>
    </PageHeader>

    <el-alert v-if="expiryTips" :title="expiryTips" :type="billing?.expired ? 'error' : 'warning'"
      :closable="false" show-icon class="expiry-alert" />

    <el-tabs v-model="activeTab">
      <el-tab-pane label="当前空间" name="space">
        <el-card shadow="never" v-loading="loading" class="summary-card">
          <template #header>
            <div class="card-head"><span class="card-title">当前套餐</span>
              <el-tag :type="statusType" size="small">{{ statusText }}</el-tag></div>
          </template>
          <div class="metric-row">
            <div class="metric"><div class="metric-num">{{ billing?.plan?.name || '免费版' }}</div>
              <div class="metric-label muted">套餐</div></div>
            <div class="metric"><div class="metric-num">{{ seatText }}</div>
              <div class="metric-label muted">已用 / 席位上限</div></div>
            <div class="metric"><div class="metric-num">{{ billing?.seatRemaining ?? '不限' }}</div>
              <div class="metric-label muted">剩余席位</div></div>
            <div class="metric"><div class="metric-num">¥{{ billing?.plan?.priceMonth ?? 0 }}</div>
              <div class="metric-label muted">月费</div></div>
          </div>
          <el-progress :percentage="seatPercent" :status="billing?.expired ? 'exception' : undefined"
            :show-text="false" class="seat-progress" />
          <div class="meta">
            <span class="muted">到期时间：{{ billing?.subscription?.expiresAt || '长期有效' }}</span>
            <span class="muted">来源：{{ SOURCE_TEXT[billing?.subscription?.source || ''] || '—' }}</span>
          </div>
          <div class="features">
            <el-tag v-for="feature in billing?.features || []" :key="feature" size="small" class="feature-tag">
              {{ FEATURE_TEXT[feature] || feature }}</el-tag>
            <span v-if="!billing?.features?.length" class="muted">暂无权益配置</span>
          </div>
        </el-card>

        <el-alert title="购买与续费请在微信小程序「我的 → 套餐订阅」中完成；支付结果以服务端发货状态为准。"
          type="info" :closable="false" show-icon class="readonly-alert" />
        <el-alert v-if="platformAdmin && !paymentEnabled" title="虚拟支付配置尚未完整，当前不能下单"
          type="warning" :closable="false" show-icon class="readonly-alert" />

        <el-card shadow="never">
          <template #header><span class="card-title">可购套餐（只读）</span></template>
          <el-table :data="plans" size="small" border>
            <el-table-column prop="name" label="套餐" width="130" />
            <el-table-column prop="code" label="编码" width="120" />
            <el-table-column label="席位" width="100"><template #default="{ row }">{{ row.seatLimit ?? '不限' }}</template></el-table-column>
            <el-table-column label="月费" width="110"><template #default="{ row }">{{ fen(row.priceMonthFen) }}</template></el-table-column>
            <el-table-column label="月付道具" width="110"><template #default="{ row }">
              <el-tag :type="row.productConfigured ? 'success' : 'info'" size="small">{{ row.productConfigured ? '已配置' : '未配置' }}</el-tag>
            </template></el-table-column>
            <el-table-column label="权益" min-width="230"><template #default="{ row }">
              <el-tag v-for="feature in row.features" :key="feature" size="small" class="feature-tag">{{ FEATURE_TEXT[feature] || feature }}</el-tag>
            </template></el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="canManage" label="空间订单" name="orders">
        <el-card shadow="never">
          <div class="filters">
            <el-select v-model="orderStatusFilter" placeholder="全部状态" clearable class="filter-select">
              <el-option v-for="(text, value) in ORDER_STATUS_TEXT" :key="value" :label="text" :value="value" />
            </el-select>
            <el-button type="primary" @click="orderPage = 1; loadOrders()">查询</el-button>
          </div>
          <el-table v-loading="orderLoading" :data="orderRows" size="small" border>
            <el-table-column prop="orderNo" label="业务订单号" width="190" />
            <el-table-column prop="planName" label="套餐" width="100" />
            <el-table-column prop="months" label="月数" width="65" />
            <el-table-column label="金额" width="100"><template #default="{ row }">{{ fen(row.totalAmountFen) }}</template></el-table-column>
            <el-table-column label="状态" width="105"><template #default="{ row }">
              <el-tag :type="ORDER_STATUS_TYPE[row.status] || 'info'" size="small">{{ ORDER_STATUS_TEXT[row.status] || row.status }}</el-tag>
            </template></el-table-column>
            <el-table-column prop="wxOrderId" label="平台单号" min-width="160"><template #default="{ row }">{{ row.wxOrderId || '—' }}</template></el-table-column>
            <el-table-column prop="paidAt" label="支付时间" width="170"><template #default="{ row }">{{ row.paidAt || '—' }}</template></el-table-column>
            <el-table-column prop="deliveredAt" label="发货时间" width="170"><template #default="{ row }">{{ row.deliveredAt || '—' }}</template></el-table-column>
            <el-table-column label="异常" min-width="170"><template #default="{ row }">{{ row.refundException || row.syncError || '—' }}</template></el-table-column>
          </el-table>
          <div class="pager"><el-pagination v-model:current-page="orderPage" :page-size="orderPageSize"
            :total="orderTotal" layout="total, prev, pager, next" @current-change="loadOrders" /></div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="platformAdmin" label="套餐目录" name="plans">
        <el-card shadow="never" v-loading="planLoading">
          <el-table :data="adminPlans" size="small" border>
            <el-table-column prop="code" label="编码" width="120" />
            <el-table-column prop="name" label="名称" width="130" />
            <el-table-column label="席位" width="90"><template #default="{ row }">{{ row.seatLimit ?? '不限' }}</template></el-table-column>
            <el-table-column label="月费" width="100"><template #default="{ row }">{{ fen(row.priceMonthFen) }}</template></el-table-column>
            <el-table-column label="月付道具" width="100"><template #default="{ row }">{{ row.productConfigured ? '已配置' : '未配置' }}</template></el-table-column>
            <el-table-column prop="usageCount" label="使用空间" width="90" />
            <el-table-column label="状态" width="80"><template #default="{ row }">{{ row.status === 'active' ? '启用' : '停用' }}</template></el-table-column>
            <el-table-column label="权益" min-width="230"><template #default="{ row }">
              <el-tag v-for="feature in row.features" :key="feature" size="small" class="feature-tag">{{ FEATURE_TEXT[feature] || feature }}</el-tag>
            </template></el-table-column>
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
              <el-option v-for="(text, value) in STATUS_TEXT" :key="value" :label="text" :value="value" />
            </el-select>
            <el-button type="primary" @click="subPage = 1; loadSubscriptions()">查询</el-button>
            <el-button @click="resetSubFilters">重置</el-button>
          </div>
          <el-table v-loading="subLoading" :data="subRows" size="small" border>
            <el-table-column label="空间" min-width="170"><template #default="{ row }"><div>{{ row.workspaceName }}</div><div class="muted mono">{{ row.workspaceCode }}</div></template></el-table-column>
            <el-table-column prop="planName" label="套餐" width="110" />
            <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="STATUS_TYPE[row.status] || 'info'" size="small">{{ STATUS_TEXT[row.status] || row.status }}</el-tag></template></el-table-column>
            <el-table-column label="席位" width="100"><template #default="{ row }">{{ row.seatsUsed }} / {{ row.seatLimit ?? '不限' }}</template></el-table-column>
            <el-table-column label="到期时间" min-width="170"><template #default="{ row }">{{ row.expiresAt || '长期有效' }}</template></el-table-column>
            <el-table-column label="剩余天数" width="100"><template #default="{ row }">{{ row.expiresInDays == null ? '—' : `${row.expiresInDays} 天` }}</template></el-table-column>
            <el-table-column label="来源" width="140"><template #default="{ row }">{{ SOURCE_TEXT[row.source || ''] || '—' }}</template></el-table-column>
          </el-table>
          <div class="pager"><el-pagination v-model:current-page="subPage" :page-size="subPageSize"
            :total="subTotal" layout="total, prev, pager, next" @current-change="loadSubscriptions" /></div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="platformAdmin" label="平台订单" name="platformOrders">
        <el-card shadow="never">
          <div class="filters">
            <el-input v-model="platformOrderFilters.keyword" placeholder="订单号 / 平台单号 / 空间 / 套餐" clearable class="filter-input" />
            <el-select v-model="platformOrderFilters.status" placeholder="全部状态" clearable class="filter-select">
              <el-option v-for="(text, value) in ORDER_STATUS_TEXT" :key="value" :label="text" :value="value" />
            </el-select>
            <el-button type="primary" @click="platformOrderPage = 1; loadPlatformOrders()">查询</el-button>
          </div>
          <el-table v-loading="platformOrderLoading" :data="platformOrderRows" size="small" border>
            <el-table-column prop="orderNo" label="业务订单号" width="185" />
            <el-table-column label="空间" min-width="140"><template #default="{ row }"><div>{{ row.workspaceName || row.workspaceId }}</div><div class="muted mono">{{ row.workspaceCode || '' }}</div></template></el-table-column>
            <el-table-column prop="planName" label="套餐" width="95" />
            <el-table-column prop="months" label="月数" width="65" />
            <el-table-column label="金额" width="95"><template #default="{ row }">{{ fen(row.totalAmountFen) }}</template></el-table-column>
            <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="ORDER_STATUS_TYPE[row.status] || 'info'" size="small">{{ ORDER_STATUS_TEXT[row.status] || row.status }}</el-tag></template></el-table-column>
            <el-table-column prop="wxOrderId" label="平台单号" min-width="155"><template #default="{ row }">{{ row.wxOrderId || '—' }}</template></el-table-column>
            <el-table-column label="退款" width="100"><template #default="{ row }">{{ fen(row.refundAmountFen) }}</template></el-table-column>
            <el-table-column label="退款时间" width="170"><template #default="{ row }">{{ row.refundedAt || row.refundProcessingAt || '—' }}</template></el-table-column>
            <el-table-column label="异常" min-width="170"><template #default="{ row }">{{ row.refundException || row.syncError || '—' }}</template></el-table-column>
          </el-table>
          <div class="pager"><el-pagination v-model:current-page="platformOrderPage" :page-size="platformOrderPageSize"
            :total="platformOrderTotal" layout="total, prev, pager, next" @current-change="loadPlatformOrders" /></div>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.expiry-alert, .readonly-alert { margin-bottom: 12px; }
.summary-card { margin-bottom: 16px; }
.card-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.card-title { font-weight: 600; }
.metric-row { display: flex; flex-wrap: wrap; gap: 32px; }
.metric-num { font-size: 22px; font-weight: 600; }
.metric-label { margin-top: 4px; font-size: 12px; }
.seat-progress { margin: 18px 0 12px; }
.meta { display: flex; flex-wrap: wrap; gap: 20px; font-size: 13px; }
.features { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.feature-tag { margin: 0 6px 6px 0; }
.filters { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
.filter-input { width: 260px; }
.filter-select { width: 150px; }
.pager { display: flex; justify-content: flex-end; margin-top: 14px; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
</style>
