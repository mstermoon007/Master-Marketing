// 首页 3 图 Banner：公开接口 + 5 分钟本地缓存 + 包内兜底内容
// 接口失败时优先用旧缓存，其次用兜底内容，保证首屏不出现空白位。
const http = require('./http')

const CACHE_KEY = 'home_banners_cache_v1'
const CACHE_TTL = 5 * 60 * 1000
const TONES = ['report', 'board', 'data']
const TRACK_PATH = '/marketing/banner-events'
const ID_RE = /^[0-9a-f]{24}$/i

// 本次会话内已上报过曝光的 Banner，避免 onShow 反复刷新重复计数
const trackedImpressions = {}

const FALLBACK = [
  {
    id: 'fallback-1',
    slot: 1,
    title: '快速填报',
    description: '按模板填写当日成果，草稿自动保存，支持近 31 天补录。',
    image_url: '',
    link_type: 'page',
    link_value: '/pages/report/report',
    is_ad: 0,
  },
  {
    id: 'fallback-2',
    slot: 2,
    title: '我的统计',
    description: '个人提交趋势与字段汇总，数据由服务端统一计算。',
    image_url: '',
    link_type: 'page',
    link_value: '/pages/stats/stats',
    is_ad: 0,
  },
  {
    id: 'fallback-3',
    slot: 3,
    title: '消息提醒',
    description: '填报、截止、未提交与异常预警，可在通知设置中按需开启。',
    image_url: '',
    link_type: 'page',
    link_value: '/pages/notification-settings/notification-settings',
    is_ad: 0,
  },
]

function normalize(list) {
  const out = []
  const items = list || []
  items.forEach(function (item) {
    if (!item) return
    const title = String(item.title || '').trim()
    if (!title) return
    const imageUrl = String(item.image_url || '').trim()
    out.push({
      id: String(item.id || 'banner-' + (out.length + 1)),
      slot: Number(item.slot) || out.length + 1,
      title: title,
      description: String(item.description || ''),
      // 小程序生产环境只允许 HTTPS 图片；非 HTTPS 一律回落渐变卡，避免空白位
      image_url: /^https:\/\//i.test(imageUrl) ? imageUrl : '',
      link_type: String(item.link_type || 'none'),
      link_value: String(item.link_value || ''),
      is_ad: item.is_ad ? 1 : 0,
      tone: TONES[out.length % TONES.length],
    })
  })
  return out.slice(0, 3)
}

function fallback() {
  return normalize(FALLBACK)
}

function readRaw() {
  try {
    const raw = wx.getStorageSync(CACHE_KEY)
    if (!raw || typeof raw !== 'object' || !raw.ts || !Array.isArray(raw.list)) return null
    return raw
  } catch (e) {
    return null
  }
}

function readCache(maxAge) {
  const raw = readRaw()
  if (!raw) return null
  if (maxAge && Date.now() - raw.ts > maxAge) return null
  return normalize(raw.list)
}

function writeCache(list) {
  try {
    wx.setStorageSync(CACHE_KEY, { ts: Date.now(), list: list })
  } catch (e) {
    // 存储失败只影响下次启动速度，不阻断展示
  }
}

// 页面首帧用：有新鲜缓存用缓存，否则用兜底内容，不等待网络
function cachedOrFallback() {
  const cached = readCache(CACHE_TTL)
  return cached || fallback()
}

async function load() {
  const cached = readCache(CACHE_TTL)
  if (cached) return cached
  try {
    const data = await http.getPublic('/marketing/home-banners')
    const list = normalize(data && data.banners)
    // 服务端明确返回空列表时写入空缓存，表示运营已全部下线，不回退兜底
    writeCache(list)
    return list
  } catch (e) {
    return readCache() || fallback()
  }
}

// 曝光/点击上报：只接受服务端下发的 24 位 id，兜底内容不上报；失败静默
function track(item, event) {
  const id = item && String(item.id || '')
  if (!ID_RE.test(id)) return
  Promise.resolve()
    .then(function () {
      return http.postPublic(TRACK_PATH, { bannerId: id, event: event })
    })
    .catch(function () {
      // 埋点失败不影响任何交互
    })
}

// 每 Banner 每会话只上报一次曝光
function trackImpressions(list) {
  const items = list || []
  items.forEach(function (item) {
    const id = item && String(item.id || '')
    if (!ID_RE.test(id) || trackedImpressions[id]) return
    trackedImpressions[id] = true
    track(item, 'impression')
  })
}

function trackClick(item) {
  track(item, 'click')
}

module.exports = {
  cachedOrFallback,
  load,
  fallback,
  trackImpressions,
  trackClick,
}
