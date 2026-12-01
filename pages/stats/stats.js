const session = require('../../utils/session')
const store = require('../../utils/store')
const dateUtil = require('../../utils/date')

const RANGES = [
  { key: '7', label: '近 7 天' },
  { key: '30', label: '近 30 天' },
  { key: 'month', label: '本月' },
]

function rangeOf(key) {
  const end = dateUtil.today()
  if (key === 'month') return [dateUtil.monthStart(end), end]
  const days = key === '30' ? 30 : 7
  return [dateUtil.addDays(end, -(days - 1)), end]
}

Page({
  data: {
    authState: 'checking',
    signedIn: false,
    loading: false,
    teamId: '',
    teamName: '',
    ranges: RANGES,
    rangeKey: '7',
    rangeText: '',
    stats: null,
    daily: [],
    numericFields: [],
    errorText: '',
  },

  onShow: async function () {
    this.setData({ authState: 'checking', errorText: '' })
    try {
      const ctx = await session.loadContext()
      if (!ctx.uid) {
        this.setData({ authState: 'signed-out', signedIn: false })
        return
      }
      if (!ctx.team) {
        this.setData({
          authState: 'ready',
          signedIn: true,
          teamId: '',
          errorText: '请先创建或加入团队后再查看统计',
        })
        return
      }
      this.setData({
        authState: 'ready',
        signedIn: true,
        teamId: ctx.team.team_id,
        teamName: ctx.team.name || '',
      })
      await this.load()
    } catch (e) {
      this.setData({
        authState: 'ready',
        signedIn: session.hasSession(),
        errorText: (e && e.message) || '加载失败',
      })
    }
  },

  load: async function () {
    if (!this.data.teamId) return
    const range = rangeOf(this.data.rangeKey)
    this.setData({
      loading: true,
      errorText: '',
      rangeText: range[0] + ' ~ ' + range[1],
    })
    try {
      const stats = await store.getMyStats(this.data.teamId, range[0], range[1])
      const daily = (stats.daily || []).map(function (item) {
        const percent = item.rate === null || item.rate === undefined
          ? 0 : Math.round(item.rate * 100)
        return Object.assign({}, item, {
          percent: percent,
          dayText: item.date.slice(5),
          weekName: dateUtil.weekName(item.date),
          tone: !item.expected ? 'idle' : (item.submitted ? 'ok' : 'bad'),
        })
      })
      this.setData({
        stats: stats,
        daily: daily,
        numericFields: stats.numericFields || [],
      })
    } catch (e) {
      this.setData({ errorText: (e && e.message) || '统计加载失败' })
    }
    this.setData({ loading: false })
  },

  switchRange: function (e) {
    const key = e.currentTarget.dataset.key
    if (!key || key === this.data.rangeKey) return
    this.setData({ rangeKey: key })
    this.load()
  },

  goTeam: function () {
    wx.navigateTo({ url: '/pages/team/team' })
  },

  goAuth: function () {
    wx.navigateTo({ url: '/pages/auth/auth' })
  },
})
