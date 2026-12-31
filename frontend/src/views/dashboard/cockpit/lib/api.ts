// 驾驶舱数据 API 客户端 — 走 TaianQuant 后端代理（/api/v1/market/*）
// 后端已用 ok(data) 包裹，http util 自动解包，这里直接拿 data。
import request from '@/utils/http'

const BASE = '/api/v1/market'

async function get<T>(url: string, params?: Record<string, unknown>): Promise<T> {
  return (await request.get({ url: `${BASE}${url}`, params, showErrorMessage: false })) as unknown as T
}

async function post<T>(url: string, data?: Record<string, unknown>): Promise<T> {
  return (await request.post({ url: `${BASE}${url}`, data, showErrorMessage: false })) as unknown as T
}

export interface Quote {
  symbol: string
  name: string
  price: number
  prev: number
  open: number
  high: number
  low: number
  change: number
  pct: number
  amount: number // 万元
  turnover: number
  time: string
}

export interface MinuteData {
  code: string
  prec: number
  points: { t: string; p: number }[]
}

export interface Board {
  code: string
  name: string
  pct: number
  pct5: number
  pct20: number
  leadName: string
  leadPct: number
}

export interface NewsItem {
  id: number
  title: string
  content: string
  time: string
}

export interface StockSearchResult {
  code: string
  name: string
  pinyin: string
}

export interface FlowStock {
  code: string
  name: string
  price: number
  pct: number
  net: number // 主力净额（元）
  netRatio: number // 主力净占比（%）
  amount: number
}

export interface StockBoards {
  code: string
  industry: string
  area: string
  concepts: string[]
}

export interface BoardStock {
  code: string // 腾讯代码 sh600000
  name: string
  price: number
  pct: number
  turnover: number
  amount: number // 元（估算）
}

export interface BoardFlow {
  name: string
  net: number
  points: number[]
}

export interface Treasury {
  symbol: string
  label: string
  yield: number
  change: number
}

export interface TreasuryHistPoint {
  date: string // YYYY-MM-DD
  yields: Record<string, number>
}

export interface Commodity {
  code: string
  name: string
  unit: string
  accent: string
  price: number | null
  pct: number | null
}

// ── 商品价格页（/goods） ──
export interface FutureQuote {
  symbol: string
  name: string
  price: number
  prev: number
  open: number
  high: number
  low: number
  change: number
  pct: number
  time: string
}

export interface DailyBar {
  t: string
  o: number
  h: number
  l: number
  c: number
  v: number
}

export interface FutureDaily {
  code: string
  points: DailyBar[]
}

export interface SpotRow {
  exchange: string
  name: string
  spot: number
  contract: string
  futures: number
  basis: number
  basisPct: number
}

export interface SpotTable {
  date: string
  rows: SpotRow[]
  history: Record<string, { t: string; p: number }[]>
}

export interface ChemSpot {
  id: string
  name: string
  price: number
  quotes: number
  date: string
  history: { t: string; p: number }[]
}

// ── 财报窗口页（/fin） ──
export interface FinanceReport {
  label: string
  date: string
  revenue: number
  netProfit: number
  revenueYoY: number
  profitYoY: number
  roe: number
  grossMargin: number
  netMargin: number
  debtRatio: number
  roic: number
  eps: number
  ocfPerShare: number
}

export interface FinanceMain {
  name: string
  industry: string
  mainop: { name: string; income: number; incomeRatio: number; profit: number; profitRatio: number; margin: number }[]
  mainopHistory: { date: string; segments: { name: string; income: number; profit: number; margin: number }[] }[]
  balance: { totalLiabilities: number; accountsReceivable: number }
  cash: { operate: number; capex: number; free: number }
  reports: FinanceReport[]
}

export interface FinBoardStock {
  code: string
  name: string
  industry: string
  netProfit: number
  profitYoY: number
  revenueYoY: number
  roe: number
  eps: number
}

export interface FinIndustry {
  name: string
  netProfit: number
  count: number
  yoy: number
}

export interface FinCalendarItem {
  date: string
  code: string
  name: string
  period: string
}

export interface FinanceBoard {
  period: string
  disclosed?: number
  stocks: FinBoardStock[]
  industries: FinIndustry[]
  calendar: FinCalendarItem[]
}

export interface FinForecastItem {
  date: string
  code: string
  name: string
  type: string
  profitLow: number
  profitHigh: number
  yoyLow: number
  yoyHigh: number
}

export interface FinanceForecast {
  period: string
  stats: { good: number; bad: number; neutral: number }
  items: FinForecastItem[]
}

// ── AI 行业观察页（/ai） ──
export interface OrUsagePoint {
  date: string
  name: string
  tokens: number
  pct: number
}

export interface OrUsageDay {
  date: string
  total: number
  providers: OrUsagePoint[]
  countries: OrUsagePoint[]
}

export interface AaModel {
  slug: string
  name: string
  vendor: string
  release: string
  intel: number | null
  input: number | null
  output: number | null
  cacheHit: number | null
  taskCost: number | null
}

export interface AaModelsResp {
  models: AaModel[]
  history: Record<string, { name: string; vendor: string; points: { t: string; i: number | null; o: number | null; task: number | null; intel?: number | null }[] }>
  source: string
}

export interface SpendIndexResp {
  points: {
    date: string
    ttsi: number | null
    pct: number | null
    indexPoint: number | null
    closed: number | null
    open: number | null
    premium: number | null
  }[]
  events: { date: string; text: string }[]
  source: string
}

export interface AiInfraPoint {
  year: number
  capexB: number
  depB: number
  pricePerM: number
  costPerM: number
  grid: number
  revenueB: number
  roiPct: number
  actual: boolean
}

export interface AiInfraResp {
  generatedAt: string
  series: AiInfraPoint[]
  sources: {
    sec: { ok: boolean; err?: string }
    token: { ok: boolean; err?: string }
    ppi: { ok: boolean; err?: string }
    spend?: { ok: boolean; err?: string }
  }
  notes: string[]
}

// ── 产业链 · 问财智能选股 / 文本解析 ──
export interface MysteryStock {
  code: string
  name: string
  price: number | null
  pct: number | null
  ratio: number | null
  avgAmount3: number | null
  avgAmount20: number | null
  rangePct5: number | null
}

export interface MysterySelectResp {
  query: string
  total: number
  rows: MysteryStock[]
}

export interface ChainParseSeg {
  name: string
  desc: string
  stocks: { code: string; name: string }[]
}

export interface ChainParseResp {
  name: string
  source: string
  segments: ChainParseSeg[]
  warnings: string[]
}

export const api = {
  quotes: (codes: string[]) => get<Record<string, Quote>>('/quotes', { codes: codes.join(',') }),
  minute: (code: string) => get<MinuteData>('/minute', { code }),
  batchMinute: (codes: string[]) => get<Record<string, MinuteData | null>>('/batch-minute', { codes: codes.slice(0, 30).join(',') }),
  boards: (kind: '01' | '02', dir: 0 | 1 = 0, n = 40) => get<Board[]>('/boards', { kind, dir, n }),
  moneyflow: (n = 15) => get<FlowStock[]>('/moneyflow', { n }),
  boardMoneyflow: (code: string, n = 15) => get<FlowStock[]>('/board-moneyflow', { code, n }),
  boardStocks: (code: string, n = 15, dir: 0 | 1 = 0) => get<BoardStock[]>('/board-stocks', { code, n, dir }),
  stockFlow: (codes: string[]) => get<Record<string, FlowStock>>('/stock-flows', { codes: codes.join(',') }),
  stockBoards: (code: string) => get<StockBoards>('/stock-boards', { code }),
  boardFlow: (n = 20) => get<BoardFlow[]>('/board-flow', { n }),
  news: (size = 60) => get<NewsItem[]>('/news', { size }),
  treasuries: () => get<Treasury[]>('/treasuries'),
  treasuryHistory: () => get<TreasuryHistPoint[]>('/treasury-history'),
  commodities: () => get<Commodity[]>('/commodities'),
  stockSearch: (q: string) => get<StockSearchResult[]>('/stock-suggest', { q }),
  // ── 商品价格页（/goods） ──
  futuresBatch: (codes: string[]) => get<Record<string, FutureQuote>>('/futures', { list: codes.join(',') }),
  futureDaily: (code: string) => get<FutureDaily>('/future-daily', { code }),
  batchFutureDaily: (codes: string[]) => get<Record<string, FutureDaily>>('/batch-future-daily', { codes: codes.slice(0, 30).join(',') }),
  spotTable: () => get<SpotTable>('/spot-table'),
  chemSpot: (id: string, name: string) => get<ChemSpot>('/chem-spot', { id, name }),
  // ── 财报窗口页（/fin） ──
  financeMain: (code: string) => get<FinanceMain>('/finance-main', { code }),
  financeBoard: (period = '') => get<FinanceBoard>('/finance-board', period ? { period } : {}),
  financeForecast: (period = '') => get<FinanceForecast>('/finance-forecast', period ? { period } : {}),
  // ── AI 行业观察页（/ai） ──
  openRouterUsage: () => get<OrUsageDay[]>('/openrouter-usage'),
  aaModels: () => get<AaModelsResp>('/aa-models'),
  spendIndex: () => get<SpendIndexResp>('/spend-index'),
  aiInfra: () => get<AiInfraResp>('/ai-infra'),
  // ── 产业链 · 问财智能选股 / 文本解析 ──
  mysterySelect: (query: string, limit = 30, page = 1) => get<MysterySelectResp>('/mystery-select', { query, limit, page }),
  parseChain: (name: string, content: string) => post<ChainParseResp>('/chain-parse', { name, content }),
}
