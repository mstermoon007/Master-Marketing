Page({
  data: {
    features: [
      { title: '快速填报', desc: '按模板填写当日成果，草稿自动保存，支持近 31 天补录。' },
      { title: '模板下发', desc: '管理员配置字段与下发范围，发布后成员端实时跟随。' },
      { title: '看板与报表', desc: '提交进度一目了然，按周期筛选并导出团队日报。' },
      { title: '数据分析', desc: '指标与规则自动计算，输出结构化分析结果。' },
      { title: '多工作空间', desc: '空间、部门、团队分层管理，角色权限彼此隔离。' },
      { title: '消息提醒', desc: '订阅消息提醒填报与异常，重要节点不遗漏。' },
    ],
  },
  goAuth: function () {
    wx.navigateTo({ url: '/pages/auth/auth' })
  },
})
