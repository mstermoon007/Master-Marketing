App({
  globalData: {
    uid: null,
    member: null,
    team: null,
    // P4：当前工作空间与可切换团队
    workspace: null,
    workspaceRole: null,
    teams: [],
    departments: [],
    loaded: false,
  },
  onLaunch() {
    // 会话由 utils/session.js 统一管理（token 存本地，服务端验签）
    // 各页面 onShow 调用 loadContext() 时按需续期与加载身份
  },

  syncTabBar: function (selected) {
    const pages = getCurrentPages()
    const page = pages[pages.length - 1]
    if (!page || typeof page.getTabBar !== 'function') return
    const tabBar = page.getTabBar()
    if (!tabBar) return
    if (typeof tabBar.refresh === 'function') tabBar.refresh()
    tabBar.setData({ selected: selected })
  },

  goAuthTarget: function (to, replace) {
    if (to === 'report') {
      if (replace) wx.redirectTo({ url: '/pages/report/report' })
      else wx.navigateTo({ url: '/pages/report/report' })
      return
    }
    if (to === 'team') {
      wx.navigateTo({ url: '/pages/team/team' })
      return
    }
    wx.switchTab({ url: '/pages/index/index' })
  },
})
