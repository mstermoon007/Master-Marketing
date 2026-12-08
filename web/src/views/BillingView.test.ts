import { flushPromises, shallowMount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ElMessage } from 'element-plus'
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
  'el-alert', 'el-button', 'el-card', 'el-checkbox', 'el-checkbox-group',
  'el-date-picker', 'el-dialog', 'el-form', 'el-form-item', 'el-input',
  'el-input-number', 'el-option', 'el-pagination', 'el-progress', 'el-radio-button',
  'el-radio-group', 'el-select', 'el-switch', 'el-tab-pane', 'el-table',
  'el-table-column', 'el-tabs', 'el-tag',
].map((name) => [name, true]))

function billingResponse(workspaceId: string): BillingResponse {
  return {
    billing: {
      workspaceId,
      plan: {
        code: 'pro', name: `专业版 ${workspaceId}`, seatLimit: 20,
        features: ['teams'], priceMonth: 199, status: 'active',
      },
      subscription: null,
      status: 'active',
      seatLimit: 20,
      seatsUsed: 1,
      seatRemaining: 19,
      features: ['teams'],
      expired: false,
      expiresInDays: null,
      expiringSoon: false,
    },
    plans: [{ code: 'pro', name: '专业版', seatLimit: 20, features: ['teams'], priceMonth: 199, sort: 10 }],
    platformAdmin: false,
    payment: { channel: 'wechat_personal', personalQrUrl: '', payee: '', orderTtlMinutes: 1440, enabled: false },
  }
}

function order(id: string, workspaceId: string, status = 'pending'): BillingOrderRow {
  return {
    id,
    orderNo: `BO-${id}`,
    workspaceId,
    workspaceCode: workspaceId,
    workspaceName: `空间 ${workspaceId}`,
    planCode: 'pro',
    planName: '专业版',
    months: 1,
    amount: 199,
    status,
    channel: 'wechat_personal',
    proofText: null,
    proofNote: null,
    submittedAt: null,
    reviewedBy: null,
    reviewedAt: null,
    reviewNote: null,
    createdBy: 'owner',
    createdAt: '2026-12-08T00:00:00.000Z',
    updatedAt: '2026-12-08T00:00:00.000Z',
    expiresAt: null,
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => { resolve = done })
  return { promise, resolve }
}

function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const ws = useWorkspaceStore()
  ws.spaces = [
    { workspace: { id: 'A', name: '空间 A' }, role: 'owner', teams: [] },
    { workspace: { id: 'B', name: '空间 B' }, role: 'owner', teams: [] },
  ] as any
  ws.currentWorkspaceId = 'A'

  api.mockImplementation((action: string, payload: any) => {
    if (action === 'getWorkspaceBilling') return Promise.resolve(billingResponse(payload.workspaceId)) as any
    if (action === 'listBillingOrders') {
      const workspaceId = payload.workspaceId || 'platform'
      return Promise.resolve({ items: [order(`order-${workspaceId}`, workspaceId)], total: 1, page: 0, pageSize: 10 }) as any
    }
    return Promise.resolve({}) as any
  })

  const wrapper = shallowMount(BillingView, {
    global: {
      plugins: [pinia],
      stubs: elementStubs,
      directives: { loading: () => undefined },
    },
  })
  return { wrapper, vm: wrapper.vm as any, ws }
}

describe('BillingView 工作空间订单隔离', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('切换空间时清理订单与支付状态并加载新空间订单', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    vm.activeTab = 'orders'
    await nextTick()
    await flushPromises()

    vm.orderRows = [order('a-old', 'A')]
    vm.orderTotal = 9
    vm.orderPage = 3
    vm.payOrder = order('a-old', 'A')
    vm.payDialog = true
    vm.orderDialog = true
    vm.proofForm.text = '4200001'
    vm.proofForm.note = '旧空间凭证'
    api.mockClear()

    ws.selectWorkspace('B')
    await flushPromises()

    expect(vm.payDialog).toBe(false)
    expect(vm.orderDialog).toBe(false)
    expect(vm.payOrder).toBeNull()
    expect(vm.proofForm.text).toBe('')
    expect(vm.proofForm.note).toBe('')
    expect(vm.orderPage).toBe(1)
    expect(vm.orderRows.every((row: BillingOrderRow) => row.workspaceId === 'B')).toBe(true)
    expect(api).toHaveBeenCalledWith('listBillingOrders', expect.objectContaining({ workspaceId: 'B', page: 0 }))
    wrapper.unmount()
  })

  it('丢弃 A 空间迟到的订单回包，不覆盖 B 空间', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    const a = deferred<any>()
    const b = deferred<any>()
    api.mockImplementation((action: string, payload: any) => {
      if (action === 'getWorkspaceBilling') return Promise.resolve(billingResponse(payload.workspaceId)) as any
      if (action === 'listBillingOrders') return (payload.workspaceId === 'A' ? a.promise : b.promise) as any
      return Promise.resolve({}) as any
    })

    const loadingA = vm.loadOrders()
    ws.selectWorkspace('B')
    await nextTick()
    const loadingB = vm.loadOrders()
    b.resolve({ items: [order('b-current', 'B')], total: 1 })
    await loadingB
    a.resolve({ items: [order('a-late', 'A')], total: 1 })
    await loadingA

    expect(vm.orderRows.map((row: BillingOrderRow) => row.id)).toEqual(['b-current'])
    wrapper.unmount()
  })

  it('丢弃 A 空间迟到的账单回包', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    const a = deferred<BillingResponse>()
    const b = deferred<BillingResponse>()
    api.mockImplementation((action: string, payload: any) => {
      if (action === 'getWorkspaceBilling') return (payload.workspaceId === 'A' ? a.promise : b.promise) as any
      return Promise.resolve({}) as any
    })

    const loadingA = vm.load()
    ws.selectWorkspace('B')
    await nextTick()
    b.resolve(billingResponse('B'))
    await flushPromises()
    a.resolve(billingResponse('A'))
    await loadingA

    expect(vm.billing.workspaceId).toBe('B')
    wrapper.unmount()
  })

  it('提交凭证前拦截与当前空间不符的旧订单', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    ws.selectWorkspace('B')
    await flushPromises()
    api.mockClear()
    vm.payOrder = order('a-old', 'A')
    vm.payDialog = true
    vm.proofForm.text = '4200001'

    await vm.submitProof()

    expect(api).not.toHaveBeenCalledWith('submitBillingProof', expect.anything())
    expect(vm.payDialog).toBe(false)
    expect(vm.payOrder).toBeNull()
    expect(ElMessage.warning).toHaveBeenCalledWith('订单所属空间已变化，请重新打开支付弹窗')
    wrapper.unmount()
  })

  it('当前空间订单可正常提交凭证', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    ws.selectWorkspace('B')
    await flushPromises()
    vm.payOrder = order('b-current', 'B')
    vm.payDialog = true
    vm.proofForm.text = '4200001'
    api.mockImplementation((action: string, payload: any) => {
      if (action === 'submitBillingProof') {
        return Promise.resolve({ order: order(payload.orderId, 'B', 'reviewing') }) as any
      }
      if (action === 'listBillingOrders') return Promise.resolve({ items: [], total: 0 }) as any
      return Promise.resolve({}) as any
    })

    await vm.submitProof()

    expect(api).toHaveBeenCalledWith('submitBillingProof', expect.objectContaining({ orderId: 'b-current' }))
    expect(vm.payDialog).toBe(false)
    expect(ElMessage.success).toHaveBeenCalledWith('凭证已提交，等待平台审核')
    wrapper.unmount()
  })

  it('切换空间后不打开旧创建订单回包的支付弹窗', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    const creating = deferred<any>()
    vm.orderForm.planCode = 'pro'
    api.mockImplementation((action: string, payload: any) => {
      if (action === 'getWorkspaceBilling') return Promise.resolve(billingResponse(payload.workspaceId)) as any
      if (action === 'createBillingOrder') return creating.promise as any
      return Promise.resolve({}) as any
    })

    const creatingA = vm.createOrder()
    ws.selectWorkspace('B')
    await nextTick()
    creating.resolve({ order: order('a-created', 'A'), payment: billingResponse('A').payment })
    await creatingA

    expect(vm.payDialog).toBe(false)
    expect(vm.payOrder).toBeNull()
    wrapper.unmount()
  })

  it('凭证提交途中切空间，不回写旧订单或提示成功', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    ws.selectWorkspace('B')
    await flushPromises()
    const submitting = deferred<any>()
    vm.payOrder = order('b-pending', 'B')
    vm.payDialog = true
    vm.proofForm.text = '4200001'
    api.mockImplementation((action: string, payload: any) => {
      if (action === 'getWorkspaceBilling') return Promise.resolve(billingResponse(payload.workspaceId)) as any
      if (action === 'submitBillingProof') return submitting.promise as any
      return Promise.resolve({}) as any
    })
    vi.mocked(ElMessage.success).mockClear()

    const request = vm.submitProof()
    ws.selectWorkspace('A')
    await nextTick()
    submitting.resolve({ order: order('b-pending', 'B', 'reviewing') })
    await request

    expect(vm.payDialog).toBe(false)
    expect(vm.payOrder).toBeNull()
    expect(ElMessage.success).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('当前空间创建订单后正常打开对应支付弹窗', async () => {
    const { wrapper, vm, ws } = mountView()
    await flushPromises()
    ws.selectWorkspace('B')
    await flushPromises()
    vm.orderForm.planCode = 'pro'
    vm.orderForm.months = 3
    const payment = { ...billingResponse('B').payment, enabled: true, personalQrUrl: 'https://img/qr.png' }
    api.mockImplementation((action: string, payload: any) => {
      if (action === 'createBillingOrder') {
        return Promise.resolve({ order: order('b-created', 'B'), payment }) as any
      }
      if (action === 'listBillingOrders') {
        return Promise.resolve({ items: [order('b-created', 'B')], total: 1 }) as any
      }
      return Promise.resolve({}) as any
    })

    await vm.createOrder()

    expect(api).toHaveBeenCalledWith('createBillingOrder', expect.objectContaining({ workspaceId: 'B', months: 3 }))
    expect(vm.payDialog).toBe(true)
    expect(vm.payOrder.workspaceId).toBe('B')
    expect(vm.payment.enabled).toBe(true)
    wrapper.unmount()
  })
})
