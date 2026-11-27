const session = require('../../utils/session')

Page({
  data: {
    checking: true,
    signedIn: false,
    joinedTeam: false,
    busy: false,
    errorText: '',
  },

  onShow: async function () {
    this.setData({ checking: true, errorText: '' })
    try {
      const ctx = await session.loadContext()
      this.setData({
        checking: false,
        signedIn: !!ctx.uid,
        joinedTeam: !!(ctx.member && ctx.team),
      })
    } catch (e) {
      this.setData({
        checking: false,
        signedIn: session.hasSession(),
        joinedTeam: false,
        errorText: (e && e.message) || '状态加载失败，请重试',
      })
    }
  },

  onWechatLogin: async function () {
    if (this.data.busy) return
    this.setData({ busy: true, errorText: '' })
    try {
      await session.login()
      const ctx = await session.loadContext(true)
      this.setData({ signedIn: true, joinedTeam: !!(ctx.member && ctx.team) })
      if (ctx.member && ctx.team) this.goReport()
      else this.goTeam()
    } catch (e) {
      this.setData({ errorText: (e && e.message) || '微信登录失败，请重试' })
    } finally {
      this.setData({ busy: false })
    }
  },

  goRegister: async function () {
    if (!session.hasSession()) {
      await this.onWechatLogin()
      return
    }
    this.goTeam()
  },

  goReport: function () {
    wx.redirectTo({ url: '/pages/report/report' })
  },

  goTeam: function () {
    wx.navigateTo({ url: '/pages/team/team' })
  },
})
