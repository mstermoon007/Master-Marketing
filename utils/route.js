// 首页落点分流：未登录 → 登录页；管理员 → 今日看板；普通员工 → 今日填报
// 首页卡片点击与扫码确认后的「返回小程序」共用这一份逻辑，避免两处口径不一致
const session = require('./session')

async function goHomeByRole() {
  if (!session.hasSession()) {
    wx.navigateTo({ url: '/pages/auth/auth' })
    return
  }
  try {
    const ctx = await session.loadContext()
    if (!ctx || !ctx.uid) {
      wx.navigateTo({ url: '/pages/auth/auth' })
      return
    }
    const target = session.isManager(ctx.member)
      ? '/pages/admin/dashboard/dashboard'
      : '/pages/report/report'
    wx.navigateTo({ url: target })
  } catch (e) {
    wx.showToast({ title: (e && e.message) || '网络异常，请稍后重试', icon: 'none' })
  }
}

module.exports = {
  goHomeByRole,
}
