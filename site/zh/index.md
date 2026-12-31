---
layout: home

hero:
  name: TaianQuant
  text: 泰安量化 · 本地 A 股投研平台
  tagline: 聚焦沪深北 A 股的纯本地量化系统：实时驾驶舱、前复权回测、104+ 本地开源因子、多智能体证据锚定研报与「盘前 7 要素 + 4+4 复盘」闭环。
  image:
    src: /logo.png
    alt: TaianQuant
  actions:
    - theme: brand
      text: 快速开始
      link: /zh/guide/getting-started
    - theme: alt
      text: 核心功能
      link: /zh/guide/features
    - theme: alt
      text: English Docs
      link: /

features:
  - title: 实时市场驾驶舱
    details: 覆盖 A 股核心指数分时、行业/概念轮动与成分股穿透、主力净流入排行、30 细分产业链观察池与 7×24 财经快讯。
  - title: 前复权回测与 104+ 因子
    details: 严格 T+1 与涨跌停可成交校验、ADV 容量延后、SHA-256 冻结重放、1M/3M/6M 无后见复核与 5m/1D 模拟盘影子对照。
  - title: 零幻觉 AI 投研与助手
    details: 三维分析师与交叉质证协同，价位方案经程序锚定校验并支持导出独立 HTML；AI 助手支持 @个股 上下文与自定义 OpenAI 兼容模型路由。
  - title: 盘前 7 要素与 4+4 复盘
    details: 打通盘前 7 要素计划、盘中 T+1 执行、盘后三本账与 4+4 行为归因复盘，结合四维持仓巡检与逆回购日历提醒。
---

<ShowcaseGallery
  heading="系统实景预览"
  subtitle="点击任意卡片可放大查看驾驶舱、前复权 K 线结构、量化回测与市场情绪界面细节。"
  :items="[
    {
      title: '市场驾驶舱',
      tag: '实时行情',
      desc: '核心指数分时走势、行业/概念热点与成分股实时穿透、板块资金流向与 7×24 财经快讯。',
      src: '/screenshots/cockpit.png'
    },
    {
      title: '前复权 K 线与因果结构',
      tag: '图表分析',
      desc: 'KLineCharts 日线前复权主图、VOL/MACD 附图、CYQ 筹码均成本线与因果结构位识别。',
      src: '/screenshots/stock-detail.png'
    },
    {
      title: '策略回测与 IPS 检验',
      tag: '量化回测',
      desc: '支持单股、组合与多因子轮动回测，输出资金曲线、Newey-West t 值、Calmar 与冻结快照核验。',
      src: '/screenshots/backtest.png'
    },
    {
      title: '市场情绪与连板梯队',
      tag: '情绪周期',
      desc: '0–100 情绪打分（热度 / 赚钱效应 / 结构）、历史周期曲线、因子分解与每日连板梯队跟踪。',
      src: '/screenshots/emotion.png'
    }
  ]"
/>

> [!WARNING]
> **投资风险与合规免责声明**
> 1. **非投资建议**：本项目仅用于量化工程研究、策略回测与个人复盘留痕，不构成任何投资建议、收益承诺或实盘代客理财工具。
> 2. **无自动实盘下单**：内置 Paper / Shadow 模拟盘严格隔离于本地数据库，不连接任何券商实盘交易柜台。
> 3. **第三方数据源合规**：行情、基本面与资讯接口依赖 Tushare Pro、AkShare 及公开财经行情源，请自行申请合规凭证并遵守各平台频率与条款限制。
