#!/usr/bin/env node
/* 小程序 WXSS 模块、主题 token、颜色来源与旧名称的一致性检查，无第三方依赖。 */
const fs = require('fs')
const path = require('path')
const { spawnSync } = require('child_process')

const ROOT = path.resolve(__dirname, '../..')
const errors = []

function rel(file) {
  return path.relative(ROOT, file).split(path.sep).join('/')
}

function abs(file) {
  return path.join(ROOT, file)
}

function walk(target, extension) {
  const file = abs(target)
  if (!fs.existsSync(file)) return []
  const stat = fs.statSync(file)
  if (stat.isFile()) return file.endsWith(extension) ? [file] : []
  return fs.readdirSync(file, { withFileTypes: true })
    .sort((a, b) => a.name.localeCompare(b.name))
    .flatMap((entry) => walk(path.join(target, entry.name), extension))
}

function read(file) {
  return fs.readFileSync(file, 'utf8')
}

function fail(file, message) {
  errors.push(`${rel(file)}: ${message}`)
}

function stripComments(text) {
  return text.replace(/\/\*[\s\S]*?\*\//g, '')
}

function checkBalanced(file, text) {
  const clean = stripComments(text)
  const stack = []
  const pairs = { '}': '{', ')': '(' }
  let quote = ''
  let escaped = false

  for (let index = 0; index < clean.length; index += 1) {
    const char = clean[index]
    if (quote) {
      if (escaped) escaped = false
      else if (char === '\\') escaped = true
      else if (char === quote) quote = ''
      continue
    }
    if (char === '"' || char === "'") {
      quote = char
      continue
    }
    if (char === '{' || char === '(') stack.push(char)
    if (char === '}' || char === ')') {
      if (stack.pop() !== pairs[char]) {
        fail(file, `括号不匹配，位置 ${index}`)
        return
      }
    }
  }
  if (quote || stack.length) fail(file, '存在未闭合的字符串或括号')
}

const wxssFiles = [
  abs('app.wxss'),
  ...walk('styles', '.wxss'),
  ...walk('pages', '.wxss'),
  ...walk('components', '.wxss'),
  ...walk('custom-tab-bar', '.wxss'),
]
const wxssSet = new Set(wxssFiles)
const imports = new Map()
const importPattern = /^@import\s+(?:url\()?["']([^"']+)["']\)?\s*;$/

for (const file of wxssFiles) {
  const text = read(file)
  checkBalanced(file, text)
  const edges = []
  let seenRule = false
  const lines = stripComments(text).split('\n')
  lines.forEach((rawLine, index) => {
    const line = rawLine.trim()
    if (!line) return
    if (line.startsWith('@import')) {
      if (seenRule) fail(file, `第 ${index + 1} 行 @import 必须位于规则之前`)
      const matched = line.match(importPattern)
      if (!matched) {
        fail(file, `第 ${index + 1} 行 @import 格式无效`)
        return
      }
      const target = path.resolve(path.dirname(file), matched[1])
      if (!wxssSet.has(target)) {
        fail(file, `第 ${index + 1} 行导入目标不存在：${matched[1]}`)
        return
      }
      edges.push(target)
      if (file === abs('app.wxss') && /styles\/(pages|components)\//.test(rel(target))) {
        fail(file, '全局入口不得导入页面或组件私有模块')
      }
      return
    }
    if (line.includes('@import')) fail(file, `第 ${index + 1} 行包含无法解析的 @import`)
    seenRule = true
  })
  imports.set(file, edges)
}

function visit(file, stack) {
  if (stack.includes(file)) {
    fail(file, `检测到循环导入：${stack.map(rel).join(' -> ')}`)
    return
  }
  for (const target of imports.get(file) || []) visit(target, [...stack, file])
}
for (const file of wxssFiles) visit(file, [])

const reachable = new Set()
function markReachable(file) {
  if (reachable.has(file)) return
  reachable.add(file)
  for (const target of imports.get(file) || []) markReachable(target)
}
for (const file of wxssFiles) {
  if (!rel(file).startsWith('styles/')) markReachable(file)
}
for (const file of wxssFiles) {
  if (rel(file).startsWith('styles/') && !reachable.has(file)) fail(file, '样式模块未从任何入口导入')
}

const definitions = new Map()
const references = []
for (const file of wxssFiles) {
  const clean = stripComments(read(file))
  for (const matched of clean.matchAll(/(--[\w-]+)\s*:/g)) {
    const name = matched[1]
    if (definitions.has(name)) fail(file, `token ${name} 与 ${rel(definitions.get(name))} 重复定义`)
    else definitions.set(name, file)
  }
  for (const matched of clean.matchAll(/var\(\s*(--[\w-]+)(?:\s*,([^)]+))?\)/g)) {
    references.push({ file, name: matched[1] })
    if (matched[2] && rel(file).startsWith('styles/')) {
      fail(file, `token ${matched[1]} 不得保留颜色 fallback`)
    }
  }
}
for (const reference of references) {
  if (!definitions.has(reference.name)) fail(reference.file, `引用了未定义的 token ${reference.name}`)
}

// 主题唯一来源：除 tokens.wxss 外不得再出现颜色/渐变字面量。
const wxssColorPattern = /#(?:[\da-fA-F]{3,4}|[\da-fA-F]{6}|[\da-fA-F]{8})\b|(?:rgba?|hsla?|linear-gradient|radial-gradient)\s*\(/
for (const file of wxssFiles) {
  if (rel(file) === 'styles/tokens.wxss') continue
  const clean = stripComments(read(file))
  const matched = clean.match(wxssColorPattern)
  if (!matched) continue
  const line = clean.slice(0, clean.indexOf(matched[0])).split('\n').length
  fail(file, `第 ${line} 行硬编码颜色「${matched[0].trim()}」，请在 styles/tokens.wxss 定义 token`)
}

const jsonFiles = [
  abs('app.json'),
  ...walk('pages', '.json'),
  ...walk('components', '.json'),
  ...walk('custom-tab-bar', '.json'),
]
const jsonValues = new Map()
for (const file of jsonFiles) {
  try {
    jsonValues.set(file, JSON.parse(read(file)))
  } catch (error) {
    fail(file, `JSON 解析失败：${error.message}`)
  }
}
for (const name of ['components/auth-panel/auth-panel.json', 'components/dynamic-form/dynamic-form.json', 'custom-tab-bar/index.json']) {
  const value = jsonValues.get(abs(name)) || {}
  const options = value.options || {}
  if (value.styleIsolation || options.styleIsolation || value.addGlobalClass || options.addGlobalClass) {
    fail(abs(name), '共享组件样式隔离配置不得随模块化改动')
  }
}

const legacyInlineStyles = new Map([
  ['pages/index/index.wxml', new Set(['background: {{item.color}}', 'background: {{item.bg}}'])],
  ['pages/admin/analysis/analysis.wxml', new Set(['margin-top:20rpx;'])],
])
const wxmlFiles = [
  ...walk('pages', '.wxml'),
  ...walk('components', '.wxml'),
  ...walk('custom-tab-bar', '.wxml'),
]
for (const file of wxmlFiles) {
  const text = read(file)
  for (const matched of text.matchAll(/style\s*=\s*(["'])(.*?)\1/g)) {
    const value = matched[2].trim()
    if (/^(?:width|height):\s*\{\{[^{}]+\}\}%;?$/.test(value)) continue
    if ((legacyInlineStyles.get(rel(file)) || new Set()).has(value)) continue
    fail(file, `未纳入白名单的内联样式：${value}`)
  }
}

const jsFiles = [
  abs('app.js'),
  ...walk('utils', '.js'),
  ...walk('pages', '.js'),
  ...walk('components', '.js'),
  ...walk('custom-tab-bar', '.js'),
]
const colorPattern = /#(?:[\da-fA-F]{3,4}|[\da-fA-F]{6}|[\da-fA-F]{8})\b|(?:rgba?|linear-gradient|radial-gradient)\s*\(/
for (const file of jsFiles) {
  const result = spawnSync(process.execPath, ['--check', file], { encoding: 'utf8' })
  if (result.status !== 0) fail(file, `JS 语法检查失败：${(result.stderr || result.stdout).trim()}`)
  if (colorPattern.test(read(file))) {
    fail(file, 'JS 中不得保存展示颜色或渐变，请改用 WXSS token 与语义 class')
  }
}

// 旧项目名称只允许存在于历史文档，不得回流到小程序产物。
const legacyNamePattern = /今日报数|日工作记录|报数机器人/
for (const file of [...jsFiles, ...wxmlFiles, ...wxssFiles, ...jsonFiles]) {
  if (legacyNamePattern.test(read(file))) fail(file, '包含旧项目名称，请统一为「MDY报数」')
}

const tokenText = stripComments(read(abs('styles/tokens.wxss')))
const tokens = new Map()
for (const matched of tokenText.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) {
  tokens.set(matched[1], matched[2].trim())
}
function normalized(value) {
  return String(value || '').replace(/\s+/g, '').toLowerCase()
}
function checkNativeValue(file, actual, tokenName, label) {
  const expected = tokens.get(tokenName)
  if (!expected) {
    fail(abs('styles/tokens.wxss'), `缺少原生配置映射 token ${tokenName}`)
  } else if (normalized(actual) !== normalized(expected)) {
    fail(file, `${label}=${actual} 与 ${tokenName}=${expected} 不一致`)
  }
}

const appJson = jsonValues.get(abs('app.json')) || {}
const nativeMappings = [
  ['window.navigationBarBackgroundColor', appJson.window && appJson.window.navigationBarBackgroundColor, '--mm-native-nav-bg'],
  ['window.backgroundColor', appJson.window && appJson.window.backgroundColor, '--mm-native-window-bg'],
  ['tabBar.color', appJson.tabBar && appJson.tabBar.color, '--mm-native-tab-text'],
  ['tabBar.selectedColor', appJson.tabBar && appJson.tabBar.selectedColor, '--brand'],
  ['tabBar.backgroundColor', appJson.tabBar && appJson.tabBar.backgroundColor, '--mm-native-tab-bg'],
]
for (const [label, actual, tokenName] of nativeMappings) {
  checkNativeValue(abs('app.json'), actual, tokenName, label)
}

for (const file of wxmlFiles) {
  const text = read(file)
  for (const matched of text.matchAll(/<switch\b[^>]*\bcolor=(["'])(.*?)\1/gs)) {
    checkNativeValue(file, matched[2], '--brand', 'switch color')
  }
  for (const matched of text.matchAll(/<swiper\b[^>]*>/gs)) {
    const tag = matched[0]
    for (const [attribute, tokenName] of [
      ['indicator-color', '--mm-swiper-indicator'],
      ['indicator-active-color', '--mm-on-brand'],
    ]) {
      const value = tag.match(new RegExp(`${attribute}=(["'])(.*?)\\1`))
      if (value) checkNativeValue(file, value[2], tokenName, `swiper ${attribute}`)
    }
  }
}

if (errors.length) {
  console.error(`小程序样式检查失败（${errors.length} 项）：`)
  errors.forEach((error) => console.error(`- ${error}`))
  process.exit(1)
}
console.log(`小程序样式检查通过：${wxssFiles.length} 个 WXSS、${wxmlFiles.length} 个 WXML、${jsFiles.length} 个 JS、${jsonFiles.length} 个 JSON`)
