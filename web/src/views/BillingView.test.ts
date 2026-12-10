import { flushPromises, shallowMount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { callApi } from '../api/client'
import { useWorkspaceStore } from '../stores/workspace'
import type { BillingOrderRow, BillingResponse } from '../api/types'
import BillingView from './BillingView.vue'

vi.mock('../api/client', () => ({ callApi: vi.fn() }))
vi.mock('element-plus', () => ({
  ElMessage: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))
const api = vi.mocked(callApi)
const elementStubs = Object.fromEntries([
  'el-alert', 'el-button', 'el-card', 'el-input', 'el-option', 'el-pagination',
  'el-progress', 'el-select', 'el-tab-pane', 'el-table', 'el-table-column',
  'el-tabs', 'el-tag',
].map((name) => [name, true]))

function billingResponse(workspaceId: string, admin = false): BillingResponse {
  return {
    billing: {
      workspaceId,
      plan: { code: 'pro', name: `专业版 ${workspaceId}`, seatLimit: 20,
        features: ['teams'], priceMonth: 199, status: 'active' },
      subscription: null,
      status: 'active', seatLimit: 20, seatsUsed: 1, seatRemaining: 19,
      features: ['teams'], expired: false, expiresInDays: null, expiringSoon: false,
    },
    plans: [{ code: 'pro', name: '专业版', seatLimit: 20, features: ['teams'],
      priceMonth: 199, priceMonthFen: 19900, productConfigured: true, sort: 10 }],
    platformAdmin: admin,
    payment: { mode: 'short_series_goods', env: 0, months: [1, 3, 6, 12], enabled: true },
  }
}

function order(id: string, workspaceId: string, status: BillingOrderRow['status'] = 'pending'): BillingOrderRow {
  return {
    id, orderNo: `BO-${id}`, workspaceId, workspaceCode: workspaceId,
    workspaceName: `空间 ${workspaceId}`, planCode: 'pro', planName: '专业版',
    productId: 'pro_month', months: 1, unitPriceFen: 19900, totalAmountFen: 19900,
    paidAmountFen: status === 'pending' ? null : 19900, refundAmountFen: null,
    status, providerStatus: status === 'delivered' ? 4 : 1, orderType: 0,
    wxOrderId: status === 'pending' ? null : `WX-${id}`, refundException: null,
    syncError: null, paidAt: null, deliveredAt: null, refundedAt: null,
    closedAt: null, lastQueryAt: null, nextQueryAt: null,
    providerNotifiedAt: null, refundProcessingAt: null, createdBy: 'owner',
    createdAt: '2026-12-08T00:00:00.000Z', updatedAt: '2026-12-08T00:00:00.000Z',
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => { resolve = done })
  return { promise, resolve }
}

function mountView(admin = false) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const ws = useWorkspaceStore()
  ws.spaces = [
    { workspace: { id: 'A', name: '空间 A' }, role: 'owner', teams: [] },
    { workspace: { id: 'B', name: '空间 B' }, role: 'owner', teams: [] },
  ] as any
  ws.currentWorkspaceId = 'A'
  api.mockImplementation((action: string, payload: any) => {
    if (action === 'getWorkspaceBilling') return Promise.resolve(billingResponse(payload.workspaceId, admin)) as any
    if (action === 'listBillingOrders') {
      const workspaceId = payload.workspaceId || 'platform'
      return Promise.resolve({ items: [order(`order-${workspaceId}`, workspaceId)],
        total: 1, page: 0, pageSize: 10 }) as any
    }
    if (action === 'listBillingPlans') return Promise.resolve({ plans: [], features: [] }) as any
    if (action === 'listWorkspaceSubscriptions') return Promise.resolve({ items: [], total: 0 }) as any
    return Promise.reject(new Error(`unexpected write action: ${action}`)) as any
  })
  const wrapper = shallowMount(BillingView, {
    global: { plugins: [pinia], stubs: elementStubs, directives: { loading: () => undefined } },
  })
  return { wrapper, vm: wrapper.vm as any, ws }
}

describe('BillingView 虚拟支付只读视图', () => {
  beforeEach(() => localStorage.clear())

  it('切换空间时清理订单并加载新空间订单', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    vm.activeTab = 'orders'
    await nextTick()
    await flushPromises()
    vm.orderRows = [order('a-old', 'A')]
    vm.orderTotal = 9
    vm.orderPage = 3
    api.mockClear()

    ws.selectWorkspace('B')
    await flushPromises()

    expect(vm.orderPage).toBe(1)
    expect(vm.orderRows.every((row: BillingOrderRow) => row.workspaceId === 'B')).toBe(true)
    expect(api).toHaveBeenCalledWith('listBillingOrders', expect.objectContaining({ workspaceId: 'B', page: 0 }))
    wrapper.unmount()
  })

  it('丢弃 A 空间迟到的订单与账单回包', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    const ordersA = deferred<any>()
    const ordersB = deferred<any>()
    const billingA = deferred<BillingResponse>()
    api.mockImplementation((action: string, payload: any) => {
      if (action === 'listBillingOrders') return (payload.workspaceId === 'A' ? ordersA.promise : ordersB.promise) as any
      if (action === 'getWorkspaceBilling') {
        if (payload.workspaceId === 'A') return billingA.promise as any
        return Promise.resolve(billingResponse('B')) as any
      }
      return Promise.resolve({}) as any
    })
    const loadingOrders = vm.loadOrders()
    const loadingBilling = vm.load()
    ws.selectWorkspace('B')
    await nextTick()
    const loadingB = vm.loadOrders()
    ordersB.resolve({ items: [order('b-current', 'B')], total: 1 })
    await loadingB
    ordersA.resolve({ items: [order('a-late', 'A')], total: 1 })
    billingA.resolve(billingResponse('A'))
    await Promise.all([loadingOrders, loadingBilling])

    expect(vm.orderRows.map((row: BillingOrderRow) => row.id)).toEqual(['b-current'])
    expect(vm.billing.workspaceId).toBe('B')
    wrapper.unmount()
  })

  it('页面只调用读取 action，不发起小程序下单', async () => {
    const { wrapper, vm } = mountView()
    await flushPromises()
    expect(typeof vm.load).toBe('function')
    expect(typeof vm.loadOrders).toBe('function')
    expect(api).not.toHaveBeenCalledWith('createBillingOrder', expect.anything())
    expect(api).toHaveBeenCalledWith('getWorkspaceBilling', expect.anything())
    wrapper.unmount()
  })

  it('平台订单仍通过同一只读 action 查询', async () => {
    const { wrapper, vm } = mountView(true)
    await flushPromises()
    vm.activeTab = 'platformOrders'
    await nextTick()
    await flushPromises()
    expect(api).toHaveBeenCalledWith('listBillingOrders', expect.objectContaining({ page: 0 }))
    expect(vm.platformOrderRows).toHaveLength(1)
    expect(vm.platformOrderRows[0].wxOrderId).toBeNull()
    wrapper.unmount()
  })
})
