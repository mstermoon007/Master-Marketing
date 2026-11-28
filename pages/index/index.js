Page({
  data: {
    features: [
      { title: '快速填报', glyph: '报', color: 'linear-gradient(135deg, #008c8c, #00a8a8)' },
      { title: '模板下发', glyph: '模', color: 'linear-gradient(135deg, #2b8fd6, #4aa8e8)' },
      { title: '进度看板', glyph: '板', color: 'linear-gradient(135deg, #f37021, #ff9a4d)' },
      { title: '数据分析', glyph: '析', color: 'linear-gradient(135deg, #7a5bd6, #9c82ea)' },
      { title: '多工作空间', glyph: '空', color: 'linear-gradient(135deg, #009e78, #35bd93)' },
      { title: '消息提醒', glyph: '消', color: 'linear-gradient(135deg, #e05a75, #f3859a)' },
    ],
    quickEntries: [
      { glyph: '报', label: '快速填报', color: 'linear-gradient(135deg, #008c8c, #00a8a8)' },
      { glyph: '模', label: '模板下发', color: 'linear-gradient(135deg, #2b8fd6, #4aa8e8)' },
      { glyph: '板', label: '进度看板', color: 'linear-gradient(135deg, #f37021, #ff9a4d)' },
      { glyph: '析', label: '数据分析', color: 'linear-gradient(135deg, #7a5bd6, #9c82ea)' },
      { glyph: '空', label: '多空间', color: 'linear-gradient(135deg, #009e78, #35bd93)' },
      { glyph: '消', label: '消息提醒', color: 'linear-gradient(135deg, #e05a75, #f3859a)' },
      { glyph: '团', label: '团队管理', color: 'linear-gradient(135deg, #006f70, #2f9495)' },
      { glyph: '表', label: '导出报表', color: 'linear-gradient(135deg, #b7791f, #d9a441)' },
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
        bg: 'linear-gradient(135deg, #008c8c, #00a8a8)',
      },
      {
        title: '进度看板',
        desc: '提交进度一目了然，管理层可快速定位未提交成员。',
        bg: 'linear-gradient(135deg, #f37021, #ff9a4d)',
      },
      {
        title: '数据分析',
        desc: '指标与规则自动计算，输出结构化分析结果。',
        bg: 'linear-gradient(135deg, #006f70, #009e78)',
      },
    ],
  },

  onShow: function () {
    const app = getApp()
    if (app && typeof app.syncTabBar === 'function') app.syncTabBar(0)
  },

  goAuth: function () {
    wx.navigateTo({ url: '/pages/auth/auth' })
  },
})
