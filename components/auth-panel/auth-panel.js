const session = require('../../utils/session')

Component({
  properties: {
    compact: {
      type: Boolean,
      value: false,
    },
  },

  data: {
    checking: true,
    signedIn: false,
    joinedTeam: false,
    busy: false,
    errorText: '',
  },

  lifetimes: {
    attached: function () {
      this.refresh()
    },
  },

  methods: {
    refresh: async function () {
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

    onLogin: async function () {
      if (this.data.busy) return
      this.setData({ busy: true, errorText: '' })
      try {
        await session.login()
        const ctx = await session.loadContext(true)
        this.setData({ signedIn: true, joinedTeam: !!(ctx.member && ctx.team) })
        this.triggerEvent('navigate', { to: ctx.member && ctx.team ? 'report' : 'team' })
      } catch (e) {
        this.setData({ errorText: (e && e.message) || '微信登录失败，请重试' })
      } finally {
        this.setData({ busy: false })
      }
    },

    onRegister: function () {
      if (!session.hasSession()) {
        this.onLogin()
        return
      }
      this.triggerEvent('navigate', { to: 'team' })
    },

    onReport: function () {
      this.triggerEvent('navigate', { to: 'report' })
    },

    onTeam: function () {
      this.triggerEvent('navigate', { to: 'team' })
    },

    onHome: function () {
      this.triggerEvent('navigate', { to: 'home' })
    },
  },
})
