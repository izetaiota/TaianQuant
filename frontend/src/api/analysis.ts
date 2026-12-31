import request from '@/utils/http'

export interface ConfiguredProvider {
  id: string
  model: string
  isActive: boolean
}

export interface AnalysisCreateRequest {
  ts_code: string
  stock_name: string
  market_type?: string
  analysis_depth?: 'quick' | 'standard' | 'deep'
  analyst_types?: string[]
  provider?: string | null
  deep_provider?: string | null
}

export interface AnalysisListItem {
  id: number
  task_id: string
  ts_code: string
  stock_name: string
  analysis_depth: string
  status: string
  progress: number
  created_at: string
  finished_at: string | null
}

export interface AgentReports {
  market?: string
  fundamentals?: string
  news?: string
  cross_exam?: string
}

export interface AnalysisResult {
  ts_code: string
  stock_name: string
  analysis_depth: string
  recommendation: string
  final_report: string
  errors: string[]
  finished_at: string
}

export interface AnalysisTaskDetail {
  id: number
  task_id: string
  ts_code: string
  stock_name: string
  market_type: string
  analysis_depth: string
  analyst_types: string[]
  status: string
  progress: number
  current_step: string | null
  result: AnalysisResult | null
  agent_reports: AgentReports | null
  error_msg: string | null
  created_at: string
  updated_at: string
  finished_at: string | null
}

export interface ProgressData {
  task_id: string
  status: string
  progress: number
  step: string
  message: string
  updated_at: string
}

export interface PollResponse {
  task_id: string
  status: string
  progress: number
  current_step: string | null
  redis_progress: ProgressData
  result: AnalysisResult | null
  agent_reports: AgentReports | null
  error_msg: string | null
}

export function submitStockAnalysis(data: AnalysisCreateRequest) {
  return request.post<{ task_id: string; status: string; message: string }>({
    url: '/api/v1/analysis/stock',
    data,
  })
}

export function fetchAnalysisTasks(params?: { page?: number; page_size?: number }) {
  return request.get<{ items: AnalysisListItem[]; total?: number; page: number; page_size: number }>({
    url: '/api/v1/analysis/tasks',
    params,
  })
}

export function fetchAnalysisTaskDetail(taskId: string, showErrorMessage = true) {
  return request.get<AnalysisTaskDetail>({
    url: `/api/v1/analysis/task/${taskId}`,
    showErrorMessage,
  })
}

export function fetchConfiguredProviders() {
  return request.get<ConfiguredProvider[]>({
    url: '/api/config/llm/providers',
    showErrorMessage: false,
  })
}

export function pollTaskProgress(taskId: string) {
  return request.get<PollResponse>({
    url: `/api/v1/analysis/task/${taskId}/poll`,
    showErrorMessage: false,
  })
}

// ── 投研工具集：数据质量自检 / 公司一页纸 / 多股对比 / 晨会纪要 ──────────────

export interface DataQualityCheckItem {
  module: string
  label: string
  status: 'ok' | 'warning' | 'stale' | 'missing' | 'invalid'
  blocking: boolean
  data_date: string | null
  count: number
  issues: string[]
}

export interface StockDataQualityResult {
  ts_code: string
  stock_name: string
  market_board: string
  limit_pct: number
  latest_market_date: string | null
  latest_disclosed_period: string
  overall_status: 'ok' | 'warning' | 'blocked'
  blocking_modules: string[]
  checks: DataQualityCheckItem[]
}

export interface TearSheetFinancialPeriod {
  end_date: string
  ann_date: string | null
  revenue_yi: number | null
  n_income_attr_p_yi: number | null
  eps: number | null
  roe_waa: number | null
  grossprofit_margin: number | null
  netprofit_margin: number | null
  or_yoy: number | null
  netprofit_yoy: number | null
  dt_netprofit_yoy: number | null
  debt_to_assets: number | null
  current_ratio: number | null
  quick_ratio: number | null
  ocf_yi: number | null
  cash_to_profit: number | null
  total_assets_yi: number | null
  money_cap_yi: number | null
}

export interface StockTearSheetResult {
  profile: {
    ts_code: string
    name: string
    industry: string | null
    area: string | null
    market: string | null
    board: string
    limit_pct: number
    list_date: string | null
  }
  valuation: {
    trade_date: string | null
    close: number | null
    pct_chg: number | null
    pct_5d: number | null
    pct_20d: number | null
    pct_60d: number | null
    total_mv_yi: number | null
    circ_mv_yi: number | null
    pe: number | null
    pe_ttm: number | null
    pb: number | null
    ps_ttm: number | null
    dv_ratio: number | null
    turnover_rate: number | null
    pe_ttm_percentile: number | null
    pb_percentile: number | null
    hist_samples: number
    source: string
  }
  financial_latest: Partial<TearSheetFinancialPeriod>
  financial_periods: TearSheetFinancialPeriod[]
  financial_source: string
  diagnosis: { level: 'good' | 'warn' | 'risk'; title: string; detail: string }[]
  events: {
    holder_trades: any[]
    share_floats: any[]
    forecasts: any[]
    institution_period: string | null
    top_holders: any[]
  }
  quality: StockDataQualityResult
  data_gaps: string[]
}

export interface StockPeerItem {
  ts_code: string
  name: string
  total_mv_yi: number | null
  pe_ttm?: number | null
}

export interface StockComparisonRow {
  ts_code: string
  name: string
  industry: string | null
  trade_date: string | null
  report_period: string | null
  close: number | null
  pct_chg: number | null
  pct_5d: number | null
  pct_20d: number | null
  pct_60d: number | null
  total_mv_yi: number | null
  circ_mv_yi: number | null
  pe_ttm: number | null
  pb: number | null
  ps_ttm: number | null
  dv_ratio: number | null
  turnover_rate: number | null
  roe_waa: number | null
  grossprofit_margin: number | null
  netprofit_margin: number | null
  or_yoy: number | null
  netprofit_yoy: number | null
  debt_to_assets: number | null
  cash_to_profit: number | null
}

export interface StockComparisonResult {
  ts_codes: string[]
  requested_period: string | null
  distinct_periods: string[]
  rows: StockComparisonRow[]
  summary_stats: Record<string, { mean: number; median: number }>
  highlights: Record<string, string>
  data_gaps: string[]
}

export interface MorningNoteResult {
  target_date: string
  data_dates: Record<string, string | null>
  emotion: {
    trade_date: string
    score: number | null
    heat: number | null
    profit: number | null
    structure: number | null
    phase: string | null
    confidence: string | null
    up_count: number
    down_count: number
    broken_count: number
    max_board: number
  } | null
  indices: {
    ts_code: string
    name: string
    trade_date: string
    close: number | null
    pct_chg: number | null
    amount_yi: number | null
  }[]
  top_themes: { theme: string; count: number }[]
  lhb_top: { ts_code: string; name: string; pct_chg: number | null; net_amount_wan: number | null }[]
  funds: {
    hsgt_date: string | null
    north_money_m: number | null
    south_money_m: number | null
    etf_date: string | null
    etf_est_net_yi: number | null
  }
  news: { time?: string; title?: string; content?: string; source?: string }[]
  environment_score?: {
    total_score: number
    max_score: number
    ratio_pct: number
    stance: string
    stance_level: 'strong' | 'neutral' | 'defense'
    action_hint: string
    market_amount_yi: number | null
    market_amount_ma20_yi: number | null
    market_amount_ratio: number | null
    broken_rate_pct: number | null
    dimensions: {
      key: string
      label: string
      score: number | null
      max: number
      value_text: string
      status: 'good' | 'neutral' | 'weak' | 'missing'
    }[]
    defense_gates: {
      key: string
      label: string
      triggered: boolean
      detail: string
    }[]
    triggered_gate_count: number
  }
  ai_brief: string | null
  ai_note: string | null
  markdown: string
}

export function fetchStockDataQuality(tsCode: string, period?: string) {
  return request.get<StockDataQualityResult>({
    url: `/api/v1/analysis/data-quality/${encodeURIComponent(tsCode)}`,
    params: period ? { period } : undefined,
    showErrorMessage: false,
  })
}

export function fetchStockTearSheet(tsCode: string, period?: string) {
  return request.get<StockTearSheetResult>({
    url: `/api/v1/analysis/tear-sheet/${encodeURIComponent(tsCode)}`,
    params: period ? { period } : undefined,
  })
}

export function fetchStockPeers(tsCode: string, limit = 8) {
  return request.get<{ ts_code: string; industry: string | null; trade_date?: string; peers: StockPeerItem[] }>({
    url: `/api/v1/analysis/peers/${encodeURIComponent(tsCode)}`,
    params: { limit },
    showErrorMessage: false,
  })
}

export function compareStocks(tsCodes: string[], period?: string) {
  return request.post<StockComparisonResult>({
    url: '/api/v1/analysis/stock-comparison',
    data: { ts_codes: tsCodes, period: period || null },
  })
}

export function fetchMorningNote(tradeDate?: string) {
  return request.get<MorningNoteResult>({
    url: '/api/v1/analysis/morning-note',
    params: tradeDate ? { trade_date: tradeDate } : undefined,
  })
}

export function generateMorningNote(data: { trade_date?: string | null; with_ai: boolean; provider?: string | null }) {
  return request.post<MorningNoteResult>({
    url: '/api/v1/analysis/morning-note',
    data,
  })
}

export interface CninfoNoticeItem {
  ts_code: string
  title: string
  ann_date: string
  category: string
  pdf_url: string
  excerpt: string | null
}

export function fetchCninfoNotices(tsCode: string, withExcerpt = false) {
  return request.get<{ ts_code: string; count: number; items: CninfoNoticeItem[] }>({
    url: `/api/v1/analysis/notices/${encodeURIComponent(tsCode)}`,
    params: { days: 90, limit: 6, with_excerpt: withExcerpt },
    showErrorMessage: false,
  })
}

export function exportAnalysisHtml(taskId: string) {
  return request.get<{ filename: string; html: string }>({
    url: `/api/v1/analysis/task/${encodeURIComponent(taskId)}/export-html`,
    params: { as_download: false },
  })
}
