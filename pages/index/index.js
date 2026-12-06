const route = require('../../utils/route')
const session = require('../../utils/session')

// PC 管理端登录二维码（小程序码）携带 32 位 hex ticket，兼容 scene=/ticket= 参数与纯 ticket 文本
const TICKET_RE = /(?:scene|ticket)=([0-9a-fA-F]{32})/
const RAW_TICKET_RE = /^[0-9a-fA-F]{32}$/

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
    slides: [
      {
        title: '快速填报',
        desc: '按模板填写当日成果，草稿自动保存，支持近 31 天补录。',
        tone: 'report',
      },
      {
        title: '进度看板',
        desc: '提交进度一目了然，管理层可快速定位未提交成员。',
        tone: 'board',
      },
      {
        title: '数据分析',
        desc: '指标与规则自动计算，输出结构化分析结果。',
        tone: 'data',
      },
    ],
  },

  onLoad: function (options) {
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
    // 已登录用户预加载身份：分享时需要区分团队创建者，未加载时按普通主页处理
    if (!session.hasSession()) return
    if (app && app.globalData && app.globalData.loaded) return
    session.loadContext().catch(function () {})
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

  goAuth: function () {
    route.goHomeByRole()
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
