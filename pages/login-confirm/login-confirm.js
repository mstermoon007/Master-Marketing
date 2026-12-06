const session = require('../../utils/session')
const store = require('../../utils/store')
const route = require('../../utils/route')

// 票据过期/已使用/无管理权限时重试必然失败，隐藏重试，引导返回小程序重新扫码
const NON_RETRYABLE_RE = /过期|失效|已使用|无效|仅团队创建人/

Page({
  data: {
    state: 'checking',
    ticket: '',
    message: '',
    canRetry: true,
    workspaces: [],
  },

  onLoad: function (options) {
    wx.hideShareMenu({ menus: ['shareAppMessage', 'shareTimeline'] })
    let scene = (options && options.scene) || ''
    try {
      scene = decodeURIComponent(scene)
    } catch (e) {
      // 保持原始值
    }
    scene = String(scene || '').trim()
    if (!/^[0-9a-f]{32}$/.test(scene)) {
      this.setData({ state: 'error', message: '二维码无效，请在网页端重新生成' })
      return
    }
    this.setData({ ticket: scene, state: 'ready' })
  },

  confirm: async function () {
    if (this.data.state === 'loading' || this.data.state === 'success') return
    this.setData({ state: 'loading', message: '' })
    try {
      if (!session.hasSession()) await session.login()
      const result = await store.confirmWebLogin(this.data.ticket)
      this.setData({
        state: 'success',
        workspaces: (result && result.workspaces) || [],
      })
    } catch (e) {
      const message = (e && e.message) || '确认登录失败，请重试'
      this.setData({
        state: 'error',
        message: message,
        canRetry: !NON_RETRYABLE_RE.test(message),
      })
    }
  },

  retry: function () {
    this.setData({ state: 'ready', message: '', canRetry: true })
  },

  backHome: function () {
    route.goHomeByRole()
  },
})
