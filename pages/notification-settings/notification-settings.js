const session = require('../../utils/session')
const store = require('../../utils/store')
const subscribe = require('../../utils/subscribe')

Page({
  data: {
    authState: 'checking',
    teamId: '',
    teamName: '',
    workspaceName: '',
    settings: [],
    configuredCount: 0,
    errorText: '',
  },

  onShow: async function () {
    wx.hideShareMenu({ menus: ['shareAppMessage', 'shareTimeline'] })
    this.setData({ authState: 'checking', errorText: '' })
    try {
      const ctx = await session.loadContext()
      if (!ctx.uid) {
        this.setData({ authState: 'signed-out' })
        return
      }
      if (!ctx.team) {
        this.setData({
          authState: 'ready',
          teamId: '',
          errorText: '请先创建或加入团队后再设置通知',
        })
        return
      }
      this.setData({
        authState: 'ready',
        teamId: ctx.team.team_id,
        teamName: ctx.team.name || '',
        workspaceName: (ctx.workspace && ctx.workspace.name) || '',
      })
      await subscribe.refreshTemplates()
      await this.loadSettings()
    } catch (e) {
      this.setData({
        authState: 'ready',
        errorText: (e && e.message) || '加载失败',
      })
    }
  },

  loadSettings: async function () {
    if (!this.data.teamId) return
    try {
      const res = await store.getNotificationSettings(this.data.teamId)
      const settings = (res && res.settings) || []
      this.setData({
        settings: settings,
        configuredCount: settings.filter(function (item) { return item.configured }).length,
        errorText: '',
      })
    } catch (e) {
      this.setData({ errorText: (e && e.message) || '通知设置加载失败' })
    }
  },

  toggleSetting: async function (e) {
    const type = e.currentTarget.dataset.type
    const enabled = !!e.detail.value
    if (!type || !this.data.teamId) return
    const settings = (this.data.settings || []).map(function (item) {
      return item.type === type ? Object.assign({}, item, { enabled: enabled }) : item
    })
    this.setData({ settings: settings })
    try {
      const payload = {}
      payload[type] = enabled
      await store.saveNotificationSettings(this.data.teamId, payload)
    } catch (err) {
      wx.showToast({ title: (err && err.message) || '保存失败', icon: 'none' })
      await this.loadSettings()
    }
  },

  reauthorize: function () {
    if (!this.data.teamId) return
    const self = this
    const started = subscribe.requestNotifications(this.data.teamId, {
      onComplete: function (settings) {
        if (settings) {
          wx.showToast({ title: '授权结果已记录', icon: 'success' })
          self.loadSettings()
        } else {
          wx.showToast({ title: '本次未完成授权', icon: 'none' })
        }
      },
    })
    if (!started) {
      wx.showToast({ title: '暂无可授权的通知模板', icon: 'none' })
    }
  },

  goTeam: function () {
    wx.navigateTo({ url: '/pages/team/team' })
  },

  goAuth: function () {
    wx.navigateTo({ url: '/pages/auth/auth' })
  },
})
