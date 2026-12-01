// 微信订阅消息授权：填报页与通知设置页共用，避免两套分批/缓存逻辑。
// 模板 ID 唯一来源是服务端 WX_TMPL_*，本地只做缓存。
const store = require('./store')

const CACHE_KEY = 'subscribe_templates'
const ORDER = ['daily_remind', 'due_remind', 'missing_remind', 'anomaly_alert']

function loadTemplates() {
  try {
    const map = wx.getStorageSync(CACHE_KEY)
    return map && typeof map === 'object' ? map : null
  } catch (e) {
    return null
  }
}

// 拉取服务端模板配置并缓存；失败时沿用上次缓存，不阻断页面
function refreshTemplates() {
  return store.getSubscribeTemplates().then(function (res) {
    const map = (res && res.templates) || {}
    try {
      wx.setStorageSync(CACHE_KEY, map)
    } catch (e) {
      // 缓存失败不影响功能
    }
    return map
  }).catch(function () {
    return loadTemplates()
  })
}

function pickBatch(teamId, batchIndex) {
  const map = loadTemplates()
  if (!map) return null
  const types = ORDER.filter(function (key) { return !!map[key] })
  if (!types.length) return null

  const batches = []
  for (let i = 0; i < types.length; i += 3) batches.push(types.slice(i, i + 3))

  const storageKey = 'notify_batch_' + (teamId || 'global')
  let cursor = 0
  if (typeof batchIndex === 'number') {
    cursor = batchIndex
  } else {
    try {
      cursor = Number(wx.getStorageSync(storageKey)) || 0
      wx.setStorageSync(storageKey, (cursor + 1) % batches.length)
    } catch (e) {
      cursor = 0
    }
  }
  return { map: map, types: batches[cursor % batches.length] }
}

// 必须在用户点击的同步链路中调用；options.batchIndex 用于设置页逐组重授权
function requestNotifications(teamId, options) {
  const opts = options || {}
  const picked = pickBatch(teamId, opts.batchIndex)
  if (!picked) {
    if (opts.onComplete) opts.onComplete(null)
    return false
  }
  const map = picked.map
  const batch = picked.types

  try {
    wx.requestSubscribeMessage({
      tmplIds: batch.map(function (key) { return map[key] }),
      success: function (res) {
        const settings = {}
        batch.forEach(function (key) {
          settings[key] = res[map[key]] === 'accept'
        })
        store.saveNotificationSettings(teamId, settings).then(function () {
          if (opts.onComplete) opts.onComplete(settings)
        }).catch(function () {
          if (opts.onComplete) opts.onComplete(settings)
        })
      },
      fail: function () {
        if (opts.onComplete) opts.onComplete(null)
      },
    })
  } catch (e) {
    // 低版本基础库无此 API 时静默跳过
    if (opts.onComplete) opts.onComplete(null)
  }
  return true
}

module.exports = {
  CACHE_KEY: CACHE_KEY,
  loadTemplates: loadTemplates,
  refreshTemplates: refreshTemplates,
  requestNotifications: requestNotifications,
}
