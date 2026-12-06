const session = require('../../../utils/session')
const store = require('../../../utils/store')
const dateUtil = require('../../../utils/date')
const stats = require('../../../utils/stats')

const PERIOD_OPTIONS = [
  { value: 'day', label: '日' },
  { value: 'week', label: '周' },
  { value: 'month', label: '月' },
  { value: 'year', label: '年' },
]
const PERIOD_LABELS = PERIOD_OPTIONS.map(function (o) {
  return o.label
})

// 本地时区日期偏移（dstr: YYYY-MM-DD, delta 天数）
function shiftDay(dstr, delta) {
  const d = new Date(dstr + 'T00:00:00')
  d.setDate(d.getDate() + delta)
  const p = function (n) {
    return (n < 10 ? '0' : '') + n
  }
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
}

Page({
  data: {
    loading: true,
    denied: false,
    errorText: '',
    periodOptions: PERIOD_LABELS,
    periodIndex: 0,
    date: '',
    rangeText: '',
    hasTemplate: false,
    summary: null,
    fields: [],
    memberRows: [],
    trendTitle: '',
    trend: [],
    rankTitle: '',
    memberRank: [],
  },

  goBack: function () {
    if (getCurrentPages().length > 1) {
      wx.navigateBack({ delta: 1 })
    } else {
      wx.switchTab({ url: '/pages/index/index' })
    }
  },

  onShow: async function () {
    wx.hideShareMenu({ menus: ['shareAppMessage', 'shareTimeline'] })
    this.setData({ loading: true, errorText: '' })
    try {
      const ctx = await session.loadContext()
      if (!ctx.uid) {
        wx.navigateTo({ url: '/pages/auth/auth' })
        return
      }
      if (!ctx.member || !ctx.team) {
        wx.navigateTo({ url: '/pages/report/report' })
        return
      }
      if (!session.isManager(ctx.member)) {
        this.setData({ loading: false, denied: true })
        return
      }
      this.ctx = ctx
      if (!this.data.date) {
        this.setData({ date: dateUtil.today() })
      }
      await this.loadReport()
    } catch (e) {
      this.setData({ loading: false, errorText: e.message || '加载失败' })
    }
  },

  onPeriod: async function (e) {
    const opt = PERIOD_OPTIONS[Number(e.detail.value)]
    this.setData({ periodIndex: Number(e.detail.value) })
    this.periodValue = opt.value
    await this.loadReport()
  },

  onDate: async function (e) {
    this.setData({ date: e.detail.value })
    await this.loadReport()
  },

  loadReport: async function () {
    this.setData({ loading: true, errorText: '' })
    try {
      const ctx = this.ctx
      const period = this.periodValue || 'day'
      const date = this.data.date
      const range = dateUtil.rangeOf(period, date)
      this.setData({ rangeText: dateUtil.periodLabel(period, date) })
      const templates = await store.getEffectiveTemplates(ctx.team.team_id)
      const entries = await store.listTeamEntries(ctx.team.team_id, range[0], range[1])
      // 应提交范围与提交率统一由服务端计算（任务优先，无任务回退模板范围）
      const status = await store.getReportTaskStatus({
        teamId: ctx.team.team_id,
        from: range[0],
        to: range[1],
      })
      const targets = status.expected || []

      // 跨版本合并（P1-4）：每个 entry 按其所属模板版本的字段定义聚合，按 fieldKey 合并
      const allTemplates = await store.listTemplates(ctx.team.team_id)
      const fieldsMap = {}
      allTemplates.forEach(function (t) {
        fieldsMap[t.template_id + ':' + t.version] = t.fields || []
      })
      // 跨版本聚合兜底：entry 的模板版本找不到时，用最新的生效模板字段
      const currentFields = templates.length ? (templates[0].fields || []) : []
      const result = stats.aggregateEntriesMulti(entries, function (entry) {
        const key = entry.template_id + ':' + entry.template_version
        return fieldsMap[key] || currentFields
      })

      // 已提交人数（按 user 去重）由服务端返回，客户端不再自行判定口径
      const submittedUserCount = status.submittedCount || 0

      const aggByUser = result.byUser
      const fieldDefs = result.fields
      const memberRows = targets.map(function (m) {
        const agg = aggByUser[m.userId]
        const cells = fieldDefs.map(function (fd) {
          if (!agg) return { label: fd.label, text: '-' }
          const uf = agg.fields[fd.fieldKey]
          const v = uf ? stats.displayValue(uf, fd.method) : 0
          return { label: fd.label, text: String(v) }
        })
        return {
          userId: m.userId,
          name: m.name,
          submitted: !!(agg && agg.submitted),
          rowCount: agg ? agg.rowCount : 0,
          cells: cells,
        }
      })

      // 聚合字段合计的条形宽度（以最大值为 100%）
      let maxVal = 0
      const fieldBars = fieldDefs.map(function (fd) {
        const v = stats.displayValue(fd, fd.method)
        if (v > maxVal) maxVal = v
        return { fieldKey: fd.fieldKey, label: fd.label, unit: fd.unit, method: fd.method, value: v, percent: 0 }
      })
      fieldBars.forEach(function (b) {
        b.percent = maxVal > 0 ? Math.round((b.value / maxVal) * 100) : 0
      })

      // ---------- 图表 1：近 7 日趋势柱状图 ----------
      // 主指标：优先第一个聚合字段（业务核心数值），否则用成果条数
      const mainField = fieldDefs.length > 0 ? fieldDefs[0] : null
      const trendToday = dateUtil.today()
      const trendStart = shiftDay(trendToday, -6)
      let trendEntries = entries
      if (range[0] !== trendStart || range[1] !== trendToday) {
        trendEntries = await store.listTeamEntries(ctx.team.team_id, trendStart, trendToday)
      }
      // 按日分组（仅 submitted）
      const byDay = {}
      trendEntries.forEach(function (en) {
        if (en.status !== 'submitted' || !en.entry_date) return
        const d = en.entry_date
        if (!byDay[d]) byDay[d] = { rows: 0, users: {} }
        const rows = en.form_data || []
        byDay[d].rows += rows.length
        byDay[d].users[en.user_id] = true
        if (mainField) {
          rows.forEach(function (row) {
            const raw = (row.values || {})[mainField.fieldKey]
            const n = parseFloat(raw)
            if (mainField.method === 'count') {
              byDay[d].fieldVal = (byDay[d].fieldVal || 0) + (raw !== undefined && raw !== null && raw !== '' ? 1 : 0)
            } else if (!isNaN(n)) {
              byDay[d].fieldVal = (byDay[d].fieldVal || 0) + n
            }
          })
        }
      })
      const trend = []
      let trendMax = 0
      for (let i = 6; i >= 0; i--) {
        const d = shiftDay(trendToday, -i)
        const info = byDay[d] || { rows: 0, users: {} }
        const v = mainField
          ? Math.round((info.fieldVal || 0) * 100) / 100
          : info.rows
        if (v > trendMax) trendMax = v
        trend.push({
          dateLabel: d.slice(5),
          value: v,
          users: Object.keys(info.users).length,
          h: 0,
        })
      }
      trend.forEach(function (t) {
        t.h = trendMax > 0 ? Math.max(6, Math.round((t.value / trendMax) * 100)) : 6
      })

      // ---------- 图表 2：成员对比排名（主指标横向条形） ----------
      let memberRank = []
      if (mainField && targets.length > 0) {
        memberRank = targets
          .map(function (m) {
            const agg = aggByUser[m.userId]
            const uf = agg ? agg.fields[mainField.fieldKey] : null
            const v = uf ? stats.displayValue(uf, mainField.method) : 0
            return { name: m.name, value: v, unit: mainField.unit || '', percent: 0, submitted: !!(agg && agg.submitted) }
          })
          .sort(function (a, b) {
            return b.value - a.value
          })
        let rMax = 0
        memberRank.forEach(function (r) {
          if (r.value > rMax) rMax = r.value
        })
        memberRank.forEach(function (r, i) {
          r.percent = rMax > 0 ? Math.round((r.value / rMax) * 100) : 0
          r.rank = i + 1
          r.top = i < 3
        })
      }

      this.setData({
        loading: false,
        hasTemplate: !!status.hasTemplate,
        summary: {
          entryCount: result.entryCount,
          rowCount: result.rowCount,
          submittedCount: submittedUserCount,
          shouldCount: status.expectedCount || 0,
          rateText: status.rateText || '0%',
        },
        fields: fieldBars,
        memberRows: memberRows,
        trendTitle: mainField
          ? '近 7 日「' + mainField.label + '」趋势'
          : '近 7 日成果条数趋势',
        trend: trend,
        rankTitle: mainField
          ? '成员对比 · ' + mainField.label
          : '',
        memberRank: memberRank,
      })
    } catch (e) {
      this.setData({ loading: false, errorText: e.message || '加载失败' })
    }
  },
})
