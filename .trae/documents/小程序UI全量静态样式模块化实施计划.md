# 小程序 UI 全量静态样式模块化实施计划

## Context

当前小程序已有全局 CSS 变量和部分公共样式，但它们集中在 `app.wxss`，17 个页面的私有样式、硬编码颜色、渐变及组件样式仍分散在原目录。首页还把渐变颜色直接保存在 JS 数据中并通过内联样式渲染，后续整体更换视觉风格时需要跨 WXSS、WXML、JS 多处修改。

本次按用户确认的“全量静态模块化”实施：建立单一主题变量来源、全局公共样式模块、页面/组件独立样式模块，并保持当前视觉、布局、交互与业务行为不变。不增加运行时换肤，不修改 Web、服务端、数据库或 API。

## 目标结构

新增 `styles/` 作为唯一样式模块目录：

```text
styles/
├── tokens.wxss              # 全部主题颜色、渐变、玻璃质感、共享阴影等 token
├── global/
│   ├── base.wxss            # page、.page、基础字体和布局
│   ├── surfaces.wxss        # card、glass-panel、glass-hero、glass-pill
│   ├── typography.wxss      # 标题、正文、弱文本
│   ├── controls.wxss        # 按钮、输入框
│   └── feedback.wxss        # tag、empty、center-page、section-gap
├── components/
│   ├── auth-panel.wxss
│   ├── dynamic-form.wxss
│   └── custom-tab-bar.wxss
└── pages/
    ├── index.wxss、report.wxss、records.wxss 等
    └── admin/               # 各管理页面对应的私有样式模块
```

- `app.wxss` 只按现有层叠顺序导入 `tokens.wxss` 和 `global/` 模块。
- 每个现有页面 WXSS 保留为薄入口，通过相对路径导入自己的 `styles/pages/` 模块；页面私有选择器和覆盖关系原样保留。
- `components/auth-panel/`、`components/dynamic-form/` 和 `custom-tab-bar/` 从各自 WXSS 入口导入组件模块，保持默认样式隔离，不增加 `addGlobalClass` 或修改 `styleIsolation`。
- 不建立包含全部页面样式的全局总入口，避免 `.card`、`.page`、`.tab-item` 等私有类串页。
- `template-preview` 无实际私有规则、`auth` 由共享组件承载，不创建空模块。

## 抽取规则

1. 现有 `--brand`、`--text`、`--glass-*` 等变量原样迁移到 `styles/tokens.wxss`，保留当前名称和值，避免无关的大规模改名。
2. 页面和组件中的重复颜色、渐变、状态色、玻璃背景与共享阴影按语义补充 token；所有色值、透明度、角度、阴影半径和尺寸原样保留。
3. 相似但不同的渐变为独立 token，尤其首页 banner、授权面板、填报 hero 等，不为了合并而改变视觉。
4. 页面一次性尺寸、私有布局和私有选择器继续留在对应页面模块，不强行抽象成公共组件。
5. 公共卡片、按钮、表单等只迁移现有全局规则，不顺手统一不同页面当前有意保留的视觉差异。
6. 清除颜色型 `var()` fallback 的第二来源，统一引用 token；不改变变量实际解析后的颜色。
7. 保留当前工作区全部未提交功能改动，不使用 Git HEAD 覆盖首页、登录确认页或其他文件。

## 动态样式处理

### 首页静态风格

`pages/index/index.js` 当前的功能卡和轮播渐变改为语义 `tone` / `slideTone` 字段；`index.wxml` 使用受控的静态 class，例如 `index-tone-report`、`index-slide-analysis`。对应背景在首页 WXSS 模块中定义并引用 token。

仅调整展示数据与 class 绑定，保留数据顺序、文案、循环 key、扫码、角色分流和所有点击行为，删除 JS 中的颜色/渐变字符串及三处内联背景。

### 真正动态的布局数值

以下进度条和图表继续使用内联 `width` / `height`，因为数值来自运行时数据；颜色仍由 class 和 token 控制：

- `pages/stats/stats.wxml`
- `pages/admin/dashboard/dashboard.wxml`
- `pages/admin/tasks/tasks.wxml`
- `pages/admin/reports/reports.wxml` 的趋势高度、排名宽度和聚合字段宽度

`pages/admin/analysis/analysis.wxml` 的固定 `margin-top:20rpx` 改为页面私有 class，不保留固定内联样式。

## 原生配置颜色

`app.json`、WXML 原生 `switch color`、swiper 指示点颜色无法直接读取 WXSS 变量，继续作为平台要求的静态投影，不引入 JS 主题常量或运行时导航换肤。

建立自动检查，把这些配置路径映射到 `styles/tokens.wxss` 中的 token 并校验当前值一致，防止后续换肤漏改：

- `window.navigationBarBackgroundColor`、`window.backgroundColor`
- `tabBar.color`、`selectedColor`、`backgroundColor`
- 原生 switch 和 swiper 的颜色属性

保留当前已有差异，例如 `app.json` tab 未选色与自定义 tabBar 文字色不同，本次不擅自对齐。

## 分批实施与签收门槛

严格按批次推进；每批完成静态检查和对应页面编译/视觉回归后即暂停，等待用户签收，不自动进入下一批。

### B1：全局与共享组件

- 建立 `styles/tokens.wxss`、`styles/global/`、`styles/components/`。
- 将 `app.wxss` 改为全局模块入口。
- 迁移 `auth-panel`、`dynamic-form`、`custom-tab-bar` 样式。
- 建立无第三方依赖的样式静态检查器 `.github/scripts/check-mini-program-styles.js`，并接入 `.github/workflows/ci.yml` 的小程序任务。
- 验证公共卡片、按钮、表单、tabBar、授权面板完整/紧凑形态及组件 CSS 变量继承。

### B2：三个 tab 主页面

- 迁移 `index`、`records`、`profile` 到 `styles/pages/`。
- 完成首页渐变语义 class 化，保留当前 banner、扫一扫及未提交视觉改动。
- 保留 `records/profile` 对全局 `.page` 的覆盖。
- 验证首页快捷入口、能力卡、轮播、tabBar、安全区，以及记录/我的页面各状态。

### B3：核心填报页

- 单独迁移 `pages/report/report.wxss`，该页规则较多，不与其他复杂页面混批。
- 验证已登录、未登录、未入团队、无模板、动态表单、草稿、提交及自动保存状态。

### B4：其他业务页面

- 迁移 `stats`、`team`、`notification-settings`、`login-confirm`；审计 `auth` 对共享组件的复用。
- 保留统计进度动态宽度、团队私有 tab、登录确认页私有卡片和按钮覆盖。
- 验证原生 switch、空态、登录确认 ready/loading/success/error 状态。

### B5：管理页面

- 迁移 dashboard、tasks、templates、template-edit、template-preview、reports、analysis、members。
- 保留任务/看板/报表的动态图表尺寸，固定分析页间距改 class。
- 验证模板编辑与预览、任务进度、报表图表、分析结果、成员操作及无权限/空数据状态。

### B6：全量审计

- 核对 17 个路由和全部 WXSS/WXML/JS，清除遗漏的展示颜色、不可达模块和固定内联风格。
- 运行全量静态检查与微信开发者工具编译，完成关键页面视觉回归清单。
- 汇总变更和后续更换主题的操作方式，等待最终签收。

## 静态检查与验证

样式检查器覆盖：

1. `@import` 目标存在、路径可解析、无循环，页面/组件模块从正确入口可达。
2. 忽略注释和字符串后检查 `{}`、`()` 配对，导入位于规则之前。
3. `var(--x)` 均有定义，token 不重复定义，无颜色型 fallback 残留。
4. 页面/组件私有模块未从 `app.wxss` 汇总导入，组件隔离配置未改变。
5. 内联样式仅允许已列出的动态百分比 `width` / `height`，禁止新增内联颜色、背景和固定间距。
6. 小程序 JS 中无 hex、rgb、gradient 等展示颜色字符串。
7. `app.json` 与 WXML 原生颜色同 token 当前值一致。
8. JSON 可解析，`app.js`、`utils`、`pages`、`components`、`custom-tab-bar` 全部通过 `node --check`。

每批同时执行现有 `bash server/finish.sh` 全量回归，确保此次小程序样式调整未影响其他工程校验。WXSS 静态检查不能替代微信渲染验证，需使用当前基础库进行开发者工具编译，并在相同页面数据和尺寸下对比关键页面；最终补真机检查渐变、毛玻璃、swiper、switch 和底部安全区。

## 明确不做

- 不改变现有视觉、页面结构、交互和业务逻辑。
- 不新增运行时主题系统、主题切换页面、JS 颜色常量或 `setData` 换肤。
- 不修改 Web、服务端、数据库、API 和业务测试数据。
- 不部署、不提交、不推送远端，除非用户后续明确要求。
