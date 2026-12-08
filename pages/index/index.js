const route = require('../../utils/route')
const session = require('../../utils/session')
const store = require('../../utils/store')
const dateUtil = require('../../utils/date')
const banners = require('../../utils/banners')

// PC 管理端登录二维码（小程序码）携带 32 位 hex ticket，兼容 scene=/ticket= 参数与纯 ticket 文本
const TICKET_RE = /(?:scene|ticket)=([0-9a-fA-F]{32})/
const RAW_TICKET_RE = /^[0-9a-fA-F]{32}$/
const TAB_PAGES = ['/pages/index/index', '/pages/records/records', '/pages/profile/profile']

function extractTicket(text) {
  if (!text) return ''
  let value = String(text).trim()
  try {
    value = decodeURIComponent(value)
  } catch (e) {
    // 保留原始值
  }
  const matched = value.match(TICKET_RE)
  if (matched) return matched[1].toLowerCase()
  if (RAW_TICKET_RE.test(value)) return value.toLowerCase()
  return ''
}

Page({
  data: {
    // guest | loading | member | manager | noteam | error
    viewState: 'guest',
    errorText: '',
    todayText: '',
    workspaceName: '',
    teamName: '',
    // 成员态
    canWrite: true,
    entryStatus: '', // submitted | draft | none
    entryStatusText: '',
    entryStatusTone: 'gray',
    hasTemplate: true,
    templateName: '',
    reportCtaText: '去填写今日成果',
    // 管理态
    expectedCount: 0,
    submittedCount: 0,
    missingCount: 0,
    rateText: '0%',
    ratePercent: 0,
    taskTitle: '',
    // 未登录营销内容
    banners: [],
    bannerMulti: false,
    features: [
      { title: '快速填报', glyph: '报', tone: 'report' },
      { title: '模板下发', glyph: '模', tone: 'template' },
      { title: '进度看板', glyph: '板', tone: 'board' },
      { title: '数据分析', glyph: '析', tone: 'analysis' },
      { title: '多工作空间', glyph: '空', tone: 'space' },
      { title: '消息提醒', glyph: '消', tone: 'notify' },
    ],
    quickEntries: [
      { glyph: '报', label: '快速填报', tone: 'report' },
      { glyph: '模', label: '模板下发', tone: 'template' },
      { glyph: '板', label: '进度看板', tone: 'board' },
      { glyph: '析', label: '数据分析', tone: 'analysis' },
      { glyph: '空', label: '多空间', tone: 'space' },
      { glyph: '消', label: '消息提醒', tone: 'notify' },
      { glyph: '团', label: '团队管理', tone: 'team' },
      { glyph: '表', label: '导出报表', tone: 'export' },
    ],
    steps: [
      { step: '1', text: '微信登录' },
      { step: '2', text: '创建或加入团队' },
      { step: '3', text: '开始每日填报' },
    ],
  },

  onLoad: function (options) {
    // 首帧先用缓存或兜底内容，避免 Banner 位等待网络时空白
    const initialBanners = banners.cachedOrFallback()
    this.setData({ banners: initialBanners, bannerMulti: initialBanners.length > 1 })
    banners.trackImpressions(initialBanners)
    // 分享卡片落地：记录邀请码，登录后进入「加入团队」自动预填
    const invite = options && options.invite ? String(options.invite).trim().toUpperCase() : ''
    if (invite) {
      const app = getApp()
      if (app && app.globalData) app.globalData.pendingInvite = invite
    }
  },

  onShow: function () {
    const app = getApp()
    if (app && typeof app.syncTabBar === 'function') app.syncTabBar(0)
    this.refreshBanners()
    this.resolveHome()
  },

  // Banner 刷新失败时保留缓存/兜底内容，不影响首页主流程
  refreshBanners: async function () {
    const seq = (this._bannerSeq || 0) + 1
    this._bannerSeq = seq
    try {
      const list = await banners.load()
      if (seq !== this._bannerSeq) return
      this.setData({ banners: list, bannerMulti: list.length > 1 })
      banners.trackImpressions(list)
    } catch (e) {
      // banners 工具已做兜底，这里只防御未预期异常
    }
  },

  onBannerTap: function (e) {
    const index = Number(e.currentTarget.dataset.index)
    const item = this.data.banners[index]
    if (!item) return
    banners.trackClick(item)
    const type = item.link_type
    const value = item.link_value
    if (!value || type === 'none') return
    if (type !== 'page') {
      wx.showToast({ title: '该内容暂不可用', icon: 'none' })
      return
    }
    if (!session.hasSession()) {
      route.goHomeByRole()
      return
    }
    if (TAB_PAGES.indexOf(value) >= 0) {
      wx.switchTab({ url: value })
    } else {
      wx.navigateTo({ url: value })
    }
  },

  // 首页三态分流：未登录看介绍页，成员看今日填报，管理者看今日看板。
  resolveHome: async function () {
    if (!session.hasSession()) {
      this.setData({ viewState: 'guest', errorText: '' })
      return
    }
    const seq = (this._seq || 0) + 1
    this._seq = seq
    const previous = this.data.viewState
    const keepView = previous === 'member' || previous === 'manager' || previous === 'noteam'
    if (!keepView) this.setData({ viewState: 'loading', errorText: '' })
    try {
      const ctx = await session.loadContext()
      if (seq !== this._seq) return
      if (!ctx.uid) {
        this.setData({ viewState: 'guest', errorText: '' })
        return
      }
      if (!ctx.member || !ctx.team) {
        this.setData({
          viewState: 'noteam',
          errorText: '',
          workspaceName: (ctx.workspace && ctx.workspace.name) || '',
        })
        return
      }
      const base = {
        todayText: dateUtil.today(),
        workspaceName: (ctx.workspace && ctx.workspace.name) || '',
        teamName: ctx.team.name || '',
      }
      if (session.isManager(ctx.member)) {
        await this.loadManagerHome(ctx, base, seq)
      } else {
        await this.loadMemberHome(ctx, base, seq)
      }
    } catch (e) {
      if (seq !== this._seq) return
      if (!session.hasSession()) {
        this.setData({ viewState: 'guest', errorText: '' })
        return
      }
      this.setData({
        viewState: keepView ? previous : 'error',
        errorText: (e && e.message) || '加载失败，请重试',
      })
    }
  },

  loadMemberHome: async function (ctx, base, seq) {
    const teamId = ctx.team.team_id
    const today = base.todayText
    const member = ctx.member
    const role = member.effective_role || member.role
    const canWrite = role !== 'viewer'

    const template = await store.getActiveTemplate(teamId, member)
    const entry = template ? await store.getMyEntry(teamId, today) : null
    if (seq !== this._seq) return

    let entryStatus = 'none'
    if (entry && entry.status === 'submitted') entryStatus = 'submitted'
    else if (entry && entry.status === 'draft') entryStatus = 'draft'

    let entryStatusText = '今日未提交'
    let entryStatusTone = 'warn'
    let reportCtaText = '去填写今日成果'
    if (entryStatus === 'submitted') {
      entryStatusText = '今日已提交'
      entryStatusTone = 'ok'
      reportCtaText = '查看 / 修改今日填报'
    } else if (entryStatus === 'draft') {
      entryStatusText = '草稿待提交'
      reportCtaText = '继续填写草稿'
    } else if (!template) {
      entryStatusText = '暂无生效模板'
      entryStatusTone = 'gray'
      reportCtaText = '查看填报页'
    }

    this.setData(Object.assign({}, base, {
      viewState: 'member',
      errorText: '',
      canWrite: canWrite,
      hasTemplate: !!template,
      templateName: template ? template.name : '',
      entryStatus: canWrite ? entryStatus : 'none',
      entryStatusText: canWrite ? entryStatusText : '只读成员',
      entryStatusTone: canWrite ? entryStatusTone : 'gray',
      reportCtaText: reportCtaText,
    }))
  },

  loadManagerHome: async function (ctx, base, seq) {
    // 应提交口径由服务端统一计算，与今日看板同源
    const status = await store.getReportTaskStatus({
      teamId: ctx.team.team_id,
      date: base.todayText,
    })
    if (seq !== this._seq) return
    this.setData(Object.assign({}, base, {
      viewState: 'manager',
      errorText: '',
      hasTemplate: !!status.hasTemplate,
      expectedCount: status.expectedCount || 0,
      submittedCount: status.submittedCount || 0,
      missingCount: (status.missing || []).length,
      rateText: status.rateText || '0%',
      ratePercent: status.rate || 0,
      taskTitle: status.task ? status.task.title : (status.templateName || ''),
    }))
  },

  retryLoad: function () {
    this.resolveHome()
  },

  // 统一页面跳转：data-tab 存在时走 switchTab，否则 navigateTo
  onNavTap: function (e) {
    const dataset = (e && e.currentTarget && e.currentTarget.dataset) || {}
    const url = dataset.url
    if (!url) return
    if (dataset.tab) {
      wx.switchTab({ url: url })
    } else {
      wx.navigateTo({ url: url })
    }
  },

  // 未登录营销内容的主入口：按登录状态分流
  goAuth: function () {
    route.goHomeByRole()
  },

  // 仅团队创建者分享时带邀请码；未登录 / 非创建者统一分享小程序主页
  onShareAppMessage: function () {
    const app = getApp()
    const globalData = app && app.globalData ? app.globalData : {}
    const team = globalData.team
    const isTeamOwner = !!(
      globalData.uid &&
      team &&
      team.team_id &&
      globalData.member &&
      globalData.member.role === 'owner'
    )
    const invite = isTeamOwner ? '?invite=' + encodeURIComponent(team.team_id) : ''
    return {
      title: 'MDY报数 · 团队日报',
      path: '/pages/index/index' + invite,
    }
  },

  // 扫一扫：识别 PC 管理端登录二维码，进入网页端登录确认页
  scanPcQr: function () {
    // 不限制 scanType：PC 端二维码是「小程序码」（WX_CODE），限制 qrCode 可能扫不出来
    wx.scanCode({
      success: function (res) {
        const ticket = extractTicket(res && res.path) || extractTicket(res && res.result)
        if (!ticket) {
          wx.showToast({ title: '请扫描 PC 管理端的登录二维码', icon: 'none' })
          return
        }
        wx.navigateTo({ url: '/pages/login-confirm/login-confirm?scene=' + ticket })
      },
      fail: function (err) {
        const message = (err && err.errMsg) || ''
        if (message.indexOf('cancel') !== -1) return
        wx.showToast({ title: '扫码失败，请重试', icon: 'none' })
      },
    })
  },
})
