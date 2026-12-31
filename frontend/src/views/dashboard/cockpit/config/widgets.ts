import { defineAsyncComponent, markRaw, type Component } from 'vue'
import type { CockpitWidgetPlacement } from '@/api/auth'

export type WidgetSpan = 4 | 6 | 8 | 12

export type WidgetCategory =
  | '行情指数'
  | '板块与资金'
  | '资讯舆情'
  | '宏观与自选'
  | '商品期货'
  | '财报窗口'

export interface WidgetMeta {
  id: string
  title: string
  category: WidgetCategory
  description: string
  defaultSpan: WidgetSpan
  height: number
  component: Component
  props?: Record<string, any>
}

export interface CockpitTabPreset {
  id: string
  label: string
  tagline: string
  widgets: CockpitWidgetPlacement[]
}

const lazy = (loader: () => Promise<any>) => markRaw(defineAsyncComponent(loader))

export const WIDGET_LIST: WidgetMeta[] = [
  // ── 行情指数 ───────────────────────────────────────────
  {
    id: 'index',
    title: '全球关键指数',
    category: '行情指数',
    description: 'A股核心指数与港股/美股/汇率联动行情及分时迷你图',
    defaultSpan: 4,
    height: 340,
    component: lazy(() => import('../panels/IndexPanel.vue')),
  },
  {
    id: 'cloud-map',
    title: '大盘云图',
    category: '行情指数',
    description: '仿大盘云图全市场市值面积热力图，支持分市场筛选、滚轮缩放、行业下钻与个股跳转',
    defaultSpan: 12,
    height: 580,
    component: lazy(() => import('../panels/CloudMapPanel.vue')),
  },

  // ── 板块与资金 ─────────────────────────────────────────
  {
    id: 'sector',
    title: '市场板块实时热点',
    category: '板块与资金',
    description: '同花顺式行业/概念/自选板块榜，联动右侧领涨成分股',
    defaultSpan: 8,
    height: 340,
    component: lazy(() => import('../panels/SectorPanel.vue')),
  },
  {
    id: 'board-flow',
    title: '板块资金流向',
    category: '板块与资金',
    description: '盘中概念/行业板块主力净流入分时走势对比',
    defaultSpan: 4,
    height: 340,
    component: lazy(() => import('../panels/BoardFlowPanel.vue')),
  },
  {
    id: 'rank',
    title: '个股榜单',
    category: '板块与资金',
    description: '热门股、涨幅榜、跌幅榜快速切换与分时走势',
    defaultSpan: 4,
    height: 340,
    component: lazy(() => import('../panels/RankPanel.vue')),
  },
  {
    id: 'moneyflow',
    title: '主力净流入',
    category: '板块与资金',
    description: '东财全市场主力净流入 TOP15 实时监控',
    defaultSpan: 6,
    height: 350,
    component: lazy(() => import('../panels/MoneyFlowPanel.vue')),
  },
  {
    id: 'national-etf',
    title: '宽基 ETF 资金风向',
    category: '板块与资金',
    description: '22只核心宽基 ETF 每日净申赎估算与指数分类资金分布（匿名代理指标）',
    defaultSpan: 6,
    height: 350,
    component: lazy(() => import('../panels/NationalEtfPanel.vue')),
  },

  // ── 资讯舆情 ───────────────────────────────────────────
  {
    id: 'news',
    title: '实时热点 · 7×24 快讯',
    category: '资讯舆情',
    description: '7×24 财经快讯与 AI 行业观察动态滚动流',
    defaultSpan: 4,
    height: 340,
    component: lazy(() => import('../panels/NewsPanel.vue')),
  },

  // ── 宏观与自选 ─────────────────────────────────────────
  {
    id: 'watchlist',
    title: '自选股',
    category: '宏观与自选',
    description: '个人自选股实时报价、分时迷你图与资金流，支持搜索与板块一键添加',
    defaultSpan: 6,
    height: 350,
    component: lazy(() => import('../panels/WatchlistPanel.vue')),
  },
  {
    id: 'chain',
    title: '产业链上下游全景',
    category: '宏观与自选',
    description: '大模型/具身智能/半导体/新能源等 8 条产业链上中下游图谱',
    defaultSpan: 12,
    height: 390,
    component: lazy(() => import('../panels/ChainPanel.vue')),
  },
  {
    id: 'commodity',
    title: '大宗商品',
    category: '宏观与自选',
    description: '黄金、白银、铜、原油等重点大宗商品实时波动',
    defaultSpan: 6,
    height: 320,
    component: lazy(() => import('../panels/CommodityPanel.vue')),
  },
  {
    id: 'treasury',
    title: '美债国债市场',
    category: '宏观与自选',
    description: '美债 10Y/2Y/3M 收益率曲线与历史年份对比',
    defaultSpan: 6,
    height: 320,
    component: lazy(() => import('../panels/TreasuryPanel.vue')),
  },

  // ── 商品期货 ───────────────────────────────────────────
  {
    id: 'goods-pm',
    title: '贵金属 · 国际金',
    category: '商品期货',
    description: '黄金/白银主力合约日线趋势',
    defaultSpan: 4,
    height: 290,
    component: lazy(() => import('../panels/GoodsTrendPanel.vue')),
    props: { group: 'pm', title: '贵金属 · 国际金', accent: '#f5c542' },
  },
  {
    id: 'goods-bm',
    title: '基本金属',
    category: '商品期货',
    description: '沪铜/沪铝/沪锌主力日线趋势',
    defaultSpan: 4,
    height: 290,
    component: lazy(() => import('../panels/GoodsTrendPanel.vue')),
    props: { group: 'bm', title: '基本金属', accent: '#38bdf8' },
  },
  {
    id: 'goods-fer',
    title: '黑色系',
    category: '商品期货',
    description: '螺纹钢/铁矿石/焦煤主力日线趋势',
    defaultSpan: 4,
    height: 290,
    component: lazy(() => import('../panels/GoodsTrendPanel.vue')),
    props: { group: 'fer', title: '黑色系', accent: '#94a3b8' },
  },
  {
    id: 'goods-chem',
    title: '能源化工',
    category: '商品期货',
    description: '原油/PTA/甲醇主力日线趋势',
    defaultSpan: 4,
    height: 290,
    component: lazy(() => import('../panels/GoodsTrendPanel.vue')),
    props: { group: 'chem', title: '能源化工', accent: '#fb923c' },
  },
  {
    id: 'goods-agri',
    title: '农产品',
    category: '商品期货',
    description: '豆粕/玉米/生猪主力日线趋势',
    defaultSpan: 4,
    height: 290,
    component: lazy(() => import('../panels/GoodsTrendPanel.vue')),
    props: { group: 'agri', title: '农产品', accent: '#4ade80' },
  },
  {
    id: 'goods-intl',
    title: '国际能源',
    category: '商品期货',
    description: 'WTI/布伦特原油及国际大宗趋势',
    defaultSpan: 4,
    height: 290,
    component: lazy(() => import('../panels/GoodsTrendPanel.vue')),
    props: { group: 'intl', title: '国际能源', accent: '#f472b6' },
  },
  {
    id: 'spot',
    title: '大宗现货报价',
    category: '商品期货',
    description: '生意社大宗商品现货价格总表',
    defaultSpan: 6,
    height: 380,
    component: lazy(() => import('../panels/SpotPanel.vue')),
  },
  {
    id: 'basis',
    title: '现期基差分析',
    category: '商品期货',
    description: '期货主力价格与现货价格基差对比',
    defaultSpan: 6,
    height: 380,
    component: lazy(() => import('../panels/BasisPanel.vue')),
  },

  // ── 财报窗口 ───────────────────────────────────────────
  {
    id: 'fin-calendar',
    title: '财报披露日历',
    category: '财报窗口',
    description: '上市公司近期财报预约披露日历',
    defaultSpan: 4,
    height: 330,
    component: lazy(() => import('../panels/FinCalendarPanel.vue')),
  },
  {
    id: 'fin-forecast',
    title: '业绩预告分布',
    category: '财报窗口',
    description: '预增/预减/扭亏/续盈业绩预告结构概览',
    defaultSpan: 4,
    height: 330,
    component: lazy(() => import('../panels/FinForecastPanel.vue')),
  },
  {
    id: 'fin-industry',
    title: '行业盈利榜',
    category: '财报窗口',
    description: '申万/东财行业板块净利润与增速排行',
    defaultSpan: 4,
    height: 330,
    component: lazy(() => import('../panels/FinIndustryPanel.vue')),
  },
  {
    id: 'fin-stock-rank',
    title: '个股盈利榜',
    category: '财报窗口',
    description: '报告期净利润与同比增速个股榜单',
    defaultSpan: 6,
    height: 350,
    component: lazy(() => import('../panels/FinStockRankPanel.vue')),
  },
  {
    id: 'fin-company',
    title: '公司财务深度',
    category: '财报窗口',
    description: '单公司核心财务指标与主营业务构成',
    defaultSpan: 6,
    height: 350,
    component: lazy(() => import('../panels/FinCompanyPanel.vue')),
  },
  {
    id: 'fin-trend',
    title: '财务趋势走势',
    category: '财报窗口',
    description: '历史季度营收、净利润与毛利率趋势曲线',
    defaultSpan: 6,
    height: 350,
    component: lazy(() => import('../panels/FinTrendPanel.vue')),
  },
  {
    id: 'fin-peer',
    title: '同业财务对比',
    category: '财报窗口',
    description: '同行业可比公司估值与盈利横向比较',
    defaultSpan: 6,
    height: 350,
    component: lazy(() => import('../panels/FinPeerPanel.vue')),
  },
]

export const WIDGET_MAP: Record<string, WidgetMeta> = Object.fromEntries(
  WIDGET_LIST.map((w) => [w.id, w])
)

export const WIDGET_CATEGORIES: WidgetCategory[] = [
  '行情指数',
  '板块与资金',
  '资讯舆情',
  '宏观与自选',
  '商品期货',
  '财报窗口',
]

export const SPAN_OPTIONS: { value: WidgetSpan; label: string }[] = [
  { value: 4, label: '1/3' },
  { value: 6, label: '1/2' },
  { value: 8, label: '2/3' },
  { value: 12, label: '整行' },
]

export const TAB_PRESETS: CockpitTabPreset[] = [
  {
    id: 'core',
    label: '综合看板',
    tagline: '全球指数 · 同花顺式板块 · 资金流向 · 7×24快讯 · 自选股',
    widgets: [
      { id: 'index', span: 4 },
      { id: 'sector', span: 8 },
      { id: 'board-flow', span: 4 },
      { id: 'rank', span: 4 },
      { id: 'news', span: 4 },
      { id: 'watchlist', span: 6 },
      { id: 'moneyflow', span: 6 },
    ],
  },
  {
    id: 'short-term',
    label: '短线与产业链',
    tagline: '市场热点板块 · 主力资金 · 产业链上下游全景 · 宏观大宗美债',
    widgets: [
      { id: 'sector', span: 8 },
      { id: 'board-flow', span: 4 },
      { id: 'moneyflow', span: 4 },
      { id: 'rank', span: 4 },
      { id: 'watchlist', span: 4 },
      { id: 'chain', span: 12 },
      { id: 'commodity', span: 6 },
      { id: 'treasury', span: 6 },
    ],
  },
  {
    id: 'cloud-map',
    label: '大盘云图',
    tagline: '全市场市值权重鸟瞰 · 行业分组平铺 · 滚轮缩放与下钻',
    widgets: [{ id: 'cloud-map', span: 12 }],
  },
  {
    id: 'goods',
    label: '商品期货',
    tagline: '期货主力日线趋势 · 现货报价 · 现期基差',
    widgets: [
      { id: 'goods-pm', span: 4 },
      { id: 'goods-bm', span: 4 },
      { id: 'goods-fer', span: 4 },
      { id: 'goods-chem', span: 4 },
      { id: 'goods-agri', span: 4 },
      { id: 'goods-intl', span: 4 },
      { id: 'spot', span: 6 },
      { id: 'basis', span: 6 },
    ],
  },
  {
    id: 'fin',
    label: '财报窗口',
    tagline: '财报日历 · 业绩预告 · 盈利榜 · 公司深度 · 同业对比',
    widgets: [
      { id: 'fin-calendar', span: 4 },
      { id: 'fin-forecast', span: 4 },
      { id: 'fin-industry', span: 4 },
      { id: 'fin-stock-rank', span: 6 },
      { id: 'fin-company', span: 6 },
      { id: 'fin-trend', span: 6 },
      { id: 'fin-peer', span: 6 },
    ],
  },
]

export function getPresetMap(): Record<string, CockpitWidgetPlacement[]> {
  return Object.fromEntries(
    TAB_PRESETS.map((t) => [t.id, t.widgets.map((w) => ({ ...w }))])
  )
}
