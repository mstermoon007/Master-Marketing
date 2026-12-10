const http = require('../../utils/http')
const session = require('../../utils/session')

const ORDER_STATUS = {
  pending: '支付结果确认中',
  delivered: '已开通',
  refunded: '已退款',
  closed: '已关闭',
}

function compareVersion(left, right) {
  const a = String(left || '0').split('.').map(Number)
  const b = String(right || '0').split('.').map(Number)
  for (let i = 0; i < Math.max(a.length, b.length); i += 1) {
    const diff = (a[i] || 0) - (b[i] || 0)
    if (diff) return diff
  }
  return 0
}

function fen(value) {
  return `¥${((Number(value) || 0) / 100).toFixed(2)}`
}

function normalizeOrder(order) {
  return Object.assign({}, order, {
    statusText: ORDER_STATUS[order.status] || order.status,
    amountText: fen(order.totalAmountFen),
    displayTime: order.deliveredAt || order.paidAt || order.createdAt,
  })
}

Page({
  data: {
    loading: true,
    paying: false,
    errorText: '',
    statusMessage: '',
    workspace: null,
    billing: null,
    plans: [],
    payment: null,
    selectedPlan: null,
    months: 1,
    monthOptions: [1, 3, 6, 12],
    totalText: '¥0.00',
    orders: [],
    pollSequence: 0,
  },

  onShow: function () {
    this.load()
  },

  onHide: function () {
    this.stopPolling()
  },

  onUnload: function () {
    this.stopPolling()
  },

  stopPolling: function () {
    this.data.pollSequence += 1
    if (this.pollTimer) clearTimeout(this.pollTimer)
    this.pollTimer = null
  },

  updateTotal: function () {
    const plan = this.data.selectedPlan
    this.setData({ totalText: fen(plan ? plan.priceMonthFen * this.data.months : 0) })
  },

  load: async function () {
    this.stopPolling()
    this.setData({ loading: true, errorText: '' })
    try {
      const ctx = await session.loadContext(true)
      if (!ctx.uid) {
        wx.reLaunch({ url: '/pages/auth/auth' })
        return
      }
      if (!ctx.workspace) throw new Error('请先选择工作空间')
      if (!['owner', 'admin'].includes(ctx.workspaceRole)) {
        throw new Error('仅工作空间所有者或管理员可以购买套餐')
      }
      const workspaceId = ctx.workspace.id
      const [billingData, orderData] = await Promise.all([
        http.callApi('getWorkspaceBilling', { workspaceId }),
        http.callApi('listBillingOrders', { workspaceId, page: 0, pageSize: 20 }),
      ])
      const plans = (billingData.plans || []).map((plan) => Object.assign({}, plan, {
        priceText: fen(plan.priceMonthFen),
      }))
      const previousCode = this.data.selectedPlan && this.data.selectedPlan.code
      const selectedPlan = plans.find((plan) => plan.code === previousCode)
        || plans.find((plan) => plan.productConfigured && plan.priceMonthFen > 0)
        || null
      this.setData({
        workspace: ctx.workspace,
        billing: billingData.billing,
        payment: billingData.payment,
        plans,
        selectedPlan,
        monthOptions: (billingData.payment && billingData.payment.months) || [1, 3, 6, 12],
        orders: (orderData.items || []).map(normalizeOrder),
        loading: false,
      }, () => this.updateTotal())
    } catch (error) {
      this.setData({ loading: false, errorText: error.message || '套餐信息加载失败' })
    }
  },

  choosePlan: function (event) {
    if (this.data.paying) return
    const code = event.currentTarget.dataset.code
    const selectedPlan = this.data.plans.find((plan) => plan.code === code)
    this.setData({ selectedPlan }, () => this.updateTotal())
  },

  chooseMonths: function (event) {
    if (this.data.paying) return
    this.setData({ months: Number(event.currentTarget.dataset.months) }, () => this.updateTotal())
  },

  checkClient: function () {
    const system = wx.getSystemInfoSync()
    if (compareVersion(system.SDKVersion, '2.19.2') < 0 && !wx.canIUse('requestVirtualPayment')) {
      throw new Error('当前微信基础库不支持虚拟支付，请升级微信')
    }
    if (system.platform !== 'ios') return
    const iosVersion = String(system.system || '').match(/(\d+)(?:\.(\d+))?/)
    if (!iosVersion || Number(iosVersion[1]) < 15) {
      throw new Error('iOS 虚拟支付需要 iOS 15 及以上系统')
    }
    if (compareVersion(system.version, '8.0.68') < 0) {
      throw new Error('iOS 虚拟支付需要微信 8.0.68 及以上版本')
    }
    if (this.data.selectedPlan.priceMonthFen * this.data.months < 100) {
      throw new Error('iOS 虚拟支付单笔金额不得低于 1 元')
    }
  },

  pay: async function () {
    if (this.data.paying) return
    const plan = this.data.selectedPlan
    if (!plan || !plan.productConfigured || plan.priceMonthFen <= 0) {
      wx.showToast({ title: '请选择已配置月付道具的付费套餐', icon: 'none' })
      return
    }
    if (!this.data.payment || !this.data.payment.enabled) {
      wx.showToast({ title: '虚拟支付尚未配置完成', icon: 'none' })
      return
    }
    this.setData({ paying: true, errorText: '', statusMessage: '' })
    try {
      this.checkClient()
      const ctx = await session.loadContext(true)
      const workspaceId = this.data.workspace && this.data.workspace.id
      if (!ctx.workspace || ctx.workspace.id !== workspaceId) {
        throw new Error('当前工作空间已变化，请重新确认后再支付')
      }
      if (!['owner', 'admin'].includes(ctx.workspaceRole)) {
        throw new Error('当前账号已无此空间的购买权限')
      }
      const loginResult = await new Promise((resolve, reject) => {
        wx.login({ success: resolve, fail: reject })
      })
      if (!loginResult.code) throw new Error('微信登录凭证获取失败，请重试')
      const result = await http.callApi('createBillingOrder', {
        workspaceId,
        planCode: plan.code,
        months: this.data.months,
        loginCode: loginResult.code,
      })
      if (!result.order || result.order.workspaceId !== workspaceId || !result.payData) {
        throw new Error('订单所属空间或支付参数异常，请重试')
      }
      const order = normalizeOrder(result.order)
      this.setData({
        orders: [order].concat(this.data.orders.filter((item) => item.id !== order.id)),
        statusMessage: '订单已创建，正在拉起微信支付',
      })
      this.requestPayment(result.payData, order.id)
    } catch (error) {
      this.setData({ paying: false, errorText: error.message || '订单创建失败' })
    }
  },

  requestPayment: function (payData, orderId) {
    try {
      wx.requestVirtualPayment(Object.assign({}, payData, {
        success: () => {
          this.setData({ paying: false, statusMessage: '支付已提交，正在确认发货结果' })
          this.pollOrder(orderId, 12)
        },
        fail: (error) => {
          const cancelled = error && error.errCode === -2
          this.setData({
            paying: false,
            statusMessage: cancelled ? '已取消支付，可重新下单' : '支付未完成，正在读取订单状态',
          })
          this.refreshOrder(orderId)
        },
      }))
    } catch (error) {
      this.setData({ paying: false, errorText: error.message || '无法拉起虚拟支付' })
      this.refreshOrder(orderId)
    }
  },

  refreshOrder: async function (orderId) {
    try {
      const result = await http.callApi('getBillingOrder', { orderId })
      const updated = normalizeOrder(result.order)
      this.setData({
        orders: this.data.orders.map((item) => item.id === orderId ? updated : item),
      })
      return updated
    } catch (error) {
      this.setData({ statusMessage: '订单状态暂未更新，请稍后刷新' })
      return null
    }
  },

  pollOrder: async function (orderId, remaining) {
    const sequence = ++this.data.pollSequence
    const order = await this.refreshOrder(orderId)
    if (sequence !== this.data.pollSequence) return
    if (order && order.status === 'delivered') {
      wx.showToast({ title: '套餐已开通', icon: 'success' })
      await this.load()
      return
    }
    if (order && ['refunded', 'closed'].includes(order.status)) {
      this.setData({ statusMessage: order.statusText })
      return
    }
    if (remaining <= 0) {
      this.setData({ statusMessage: '支付结果确认中，请稍后刷新；权益以服务端发货为准' })
      return
    }
    this.pollTimer = setTimeout(() => this.pollOrder(orderId, remaining - 1), 2000)
  },
})
