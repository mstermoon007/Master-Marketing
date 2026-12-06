Page({
  onShow: function () {
    wx.hideShareMenu({ menus: ['shareAppMessage', 'shareTimeline'] })
  },

  onNavigate: function (e) {
    const app = getApp()
    if (app && typeof app.goAuthTarget === 'function') app.goAuthTarget(e.detail.to, true)
  },
})
