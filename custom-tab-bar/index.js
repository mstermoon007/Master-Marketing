const session = require('../utils/session')

const TABS = [
  { pagePath: '/pages/index/index', text: '首页' },
  { pagePath: '/pages/records/records', text: '记录' },
  { pagePath: '/pages/profile/profile', text: '我的', auth: true },
]

Component({
  data: {
    selected: 0,
    list: TABS,
  },

  lifetimes: {
    attached: function () {
      this.refresh()
    },
  },

  methods: {
    refresh: function () {
      const signedIn = session.hasSession()
      const list = TABS.filter(function (tab) {
        return !tab.auth || signedIn
      })
      this.setData({ list: list })
    },

    show: function () {
      this.refresh()
    },

    switchTab: function (e) {
      const dataset = e.currentTarget.dataset
      if (dataset.index === this.data.selected) return
      wx.switchTab({ url: dataset.path })
    },
  },
})
