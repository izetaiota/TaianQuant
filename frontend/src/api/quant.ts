import request from '@/utils/http'

// ------------------------------------------------------------------ //
// Types
// ------------------------------------------------------------------ //

export interface StockBasic {
  ts_code: string
  symbol: string
  name: string
  area: string | null
  industry: string | null
  market: string | null
  list_date: string | null
  list_status: string | null
}

export interface StockDaily {
  ts_code: string
  trade_date: string
  open: number | null
  high: number | null
  low: number | null
  close: number | null
  pre_close: number | null
  change: number | null
  pct_chg: number | null
  vol: number | null
  amount: number | null
}

export interface StockIndicator {
  ts_code: string
  trade_date: string
  ma5: number | null
  ma10: number | null
  ma20: number | null
  ma60: number | null
  ema12?: number | null
  ema26?: number | null
  macd_dif: number | null
  macd_dea: number | null
  macd_bar: number | null
  rsi6: number | null
  rsi14: number | null
  boll_upper: number | null
  boll_mid: number | null
  boll_lower: number | null
  kdj_k: number | null
  kdj_d: number | null
  kdj_j: number | null
  atr14?: number | null
  obv?: number | null
  cci14?: number | null
  wr14?: number | null
  dmi_pdi?: number | null
  dmi_mdi?: number | null
  adx14?: number | null
  bias6?: number | null
  bias12?: number | null
  bias24?: number | null
  psy12?: number | null
  supertrend?: number | null
  supertrend_dir?: number | null
}

export interface CleanSummary {
  ts_code: string
  total_rows: number
  null_counts: Record<string, number>
  vol_anomalies: number
  price_limit_flags: number
}

export interface StockFinancialPayload {
  ts_code: string
  basic: {
    ts_code: string
    name: string
    industry: string | null
    market: string | null
    area: string | null
    list_date: string | null
  } | null
  daily_basic: {
    trade_date: string
    close: number | null
    turnover_rate: number | null
    turnover_rate_f: number | null
    volume_ratio: number | null
    pe: number | null
    pe_ttm: number | null
    pb: number | null
    ps: number | null
    ps_ttm: number | null
    dv_ratio: number | null
    dv_ttm: number | null
    total_mv: number | null
    circ_mv: number | null
  } | null
  fina_indicators: Record<string, any>[]
  income_statements: Record<string, any>[]
  balance_sheets: Record<string, any>[]
  cash_flows: Record<string, any>[]
}

export interface ScreenerFilter {
  field: string
  op: 'gte' | 'lte' | 'eq' | 'gt' | 'lt'
  value: number
}

export interface ScreenerParams {
  trade_date?: string
  presets?: string[]
  filters?: ScreenerFilter[]
  custom_signal_ids?: number[]
  page?: number
  page_size?: number
  industry?: string
  market?: string
  keyword?: string
  sort_by?: string
  sort_order?: 'asc' | 'desc'
}

export interface ScreenerResultItem {
  ts_code: string
  name: string
  industry: string | null
  market: string | null
  exchange: string | null
  close: number | null
  pe_ttm: number | null
  pb: number | null
  turnover_rate: number | null
  volume_ratio: number | null
  pct_chg: number | null
  vol: number | null
  amount: number | null
  total_mv: number | null
  circ_mv: number | null
  trade_date: string | null
}

export interface PageResult<T> {
  total: number
  page: number
  page_size: number
  items: T[]
}

export interface Strategy {
  id: number
  name: string
  strategy_type: string
  description: string | null
  params: Record<string, unknown> | null
  status: string
  health_state?: 'active' | 'monitoring' | 'decayed' | 'disabled' | string
  decay_streak?: number
  recovery_streak?: number
  decay_metrics?: Record<string, any> | null
  created_at: string
}

export interface BacktestTaskCreate {
  strategy_id: number
  ts_code: string
  start_date: string
  end_date: string
  initial_capital: number
}

export interface BacktestTask {
  id: number
  strategy_id: number
  ts_code: string
  start_date: string
  end_date: string
  initial_capital: number
  status: string
  error_msg: string | null
  created_at: string
  finished_at: string | null
}

export interface BacktestResult {
  id: number
  task_id: number
  total_return: number | null
  annual_return: number | null
  sharpe_ratio: number | null
  max_drawdown: number | null
  win_rate: number | null
  trade_count: number | null
  profit_factor: number | null
  calmar_ratio?: number | null
  t_stat?: number | null
  max_underwater_days?: number | null
  equity_curve: { date: string; equity: number }[] | null
  trades: Record<string, unknown>[] | null
  config_snapshot?: Record<string, unknown> | null
  quality_report?: {
    passed?: boolean
    newey_west_t_stat?: number | null
    deflated_sharpe?: number | null
    num_trials?: number
    bh_passed_count?: number
    bh_total?: number
    lookahead_passed?: boolean
    avg_positions?: number | null
    avg_exposure_pct?: number | null
    missing_codes?: string[]
    ips_summary?: {
      sizing_mode: string
      max_single_weight_pct: number
      single_cap_within_20pct: boolean
      max_drawdown_pct: number
      drawdown_within_15pct: boolean
      avg_positions: number
      avg_exposure_pct: number
    } | null
    per_stock_summary?: {
      ts_code: string
      trade_count: number
      win_rate: number
      contribution_pct: number
      nw_t_stat: number
      p_value: number
      q_value: number
      bh_significant: boolean
    }[]
    oos_sharpe?: number | null
    stress_return?: number | null
    random_sharpe?: number | null
    capacity_summary?: {
      adv_enabled: boolean
      max_adv_pct?: number | null
      adv_lookback: number
      deferred_order_count: number
      deferred_buy_slices: number
      deferred_sell_slices: number
      avg_participation_pct: number
      max_participation_pct: number
      estimated_impact_cost_bps: number
    } | null
    summary?: string
    checks?: { name: string; passed: boolean; detail: string }[]
  } | null
}

export interface ResearchLog {
  id: number
  strategy_id: number
  task_id: number | null
  strategy_type: string
  ts_code: string
  variant_index: number
  params: Record<string, unknown> | null
  start_date: string
  end_date: string
  total_return: number | null
  sharpe_ratio: number | null
  t_stat: number | null
  oos_sharpe: number | null
  passed_quality: boolean
  conclusion: string | null
  created_at: string
}

export interface SystemHealth {
  status: string
  timescaledb: string
  redis: string
  latest_sync: string | null
  pending_alerts: number
}

// ------------------------------------------------------------------ //
// Market APIs
// ------------------------------------------------------------------ //

export function fetchStockList(params?: { page?: number; page_size?: number; keyword?: string }) {
  return request.get<PageResult<StockBasic>>({ url: '/api/v1/market/stocks', params })
}

export interface StockMinuteBar {
  ts_code: string
  trade_time: string
  open: number | null
  high: number | null
  low: number | null
  close: number | null
  vol: number | null
  amount: number | null
}

export function fetchStockDaily(tsCode: string, params?: { limit?: number; freq?: 'D' | 'W' | 'M' }) {
  return request.get<PageResult<StockDaily>>({
    url: `/api/v1/market/daily/${tsCode}`,
    params,
    showErrorMessage: false,
  })
}

export function fetchStockMinute(tsCode: string, params?: { limit?: number }) {
  return request.get<PageResult<StockMinuteBar>>({
    url: `/api/v1/market/minute/${tsCode}`,
    params,
    showErrorMessage: false,
  })
}

export function syncStockMinuteBars(tsCode: string, limit = 240) {
  return request.post<{ ts_code: string; synced: number; source?: string }>({
    url: '/api/v1/backtest/paper/sync-minutes',
    data: { ts_code: tsCode, limit },
    timeout: 45000,
    showErrorMessage: false,
  })
}

export function fetchStockIndicators(tsCode: string, params?: { limit?: number }) {
  return request.get<PageResult<StockIndicator>>({
    url: `/api/v1/indicator/${tsCode}`,
    params,
    showErrorMessage: false,
  })
}

export function computeIndicators(tsCode: string) {
  return request.post<{ ts_code: string; computed: number }>({
    url: `/api/v1/indicator/compute/${tsCode}`,
    showErrorMessage: false,
  })
}

export function fetchCleanSummary(tsCode: string, params?: { limit?: number }) {
  return request.get<CleanSummary>({
    url: `/api/v1/indicator/clean/${tsCode}`,
    params,
    showErrorMessage: false,
  })
}

export function fetchStockFinancial(tsCode: string, params?: { limit?: number }) {
  return request.get<StockFinancialPayload>({
    url: `/api/v1/market/financial/${tsCode}`,
    params,
    showErrorMessage: false,
  })
}

export function syncStockFinancial(tsCode: string) {
  return request.post<{
    ts_code: string
    fina_indicator: number
    income: number
    balance_sheet: number
    cashflow: number
    daily_basic: number
  }>({
    url: `/api/v1/market/sync-financial/${tsCode}`,
    timeout: 60000,
    showErrorMessage: false,
  })
}

export function triggerDataTask(taskKey: string, tradeDate?: string) {
  return request.post<{ task_id: string; task_key: string; status: string }>({
    url: `/api/v1/data/trigger/${taskKey}`,
    params: tradeDate ? { trade_date: tradeDate } : undefined,
    showErrorMessage: false,
  })
}

export function searchStocks(q: string) {
  return request.get<{ ts_code: string; name: string; industry: string | null; area: string | null; market: string | null }[]>({
    url: '/api/v1/market/stock-search',
    params: { q, limit: 20 },
    showErrorMessage: false,
  })
}

export function syncStockList() {
  return request.post<{ synced: number }>({
    url: '/api/v1/market/sync-stock-list',
    timeout: 120000,
    showErrorMessage: false,
  })
}

export function syncStock(tsCode: string) {
  return request.post<{ ts_code: string; basic_synced: number; daily_synced: number }>({
    url: `/api/v1/market/sync-stock/${tsCode}`,
    showErrorMessage: false,
  })
}

// ------------------------------------------------------------------ //
// Screener APIs
// ------------------------------------------------------------------ //

export function fetchScreenerResult(params: ScreenerParams) {
  return request.post<PageResult<ScreenerResultItem>>({
    url: '/api/v1/market/screener',
    data: params
  })
}

export interface StockDetail {
  ts_code: string
  name: string
  industry: string | null
  area: string | null
  market: string | null
  list_date: string | null
  trade_date: string | null
  open: number | null
  high: number | null
  low: number | null
  close: number | null
  pre_close: number | null
  change: number | null
  pct_chg: number | null
  limit_up: number | null
  limit_down: number | null
  amplitude: number | null
  vol: number | null
  amount: number | null
  pe: number | null
  pe_ttm: number | null
  pb: number | null
  ps_ttm: number | null
  dv_ttm: number | null
  turnover_rate: number | null
  turnover_rate_f: number | null
  volume_ratio: number | null
  total_share: number | null
  float_share: number | null
  free_share: number | null
  total_mv: number | null
  circ_mv: number | null
}

export function fetchStockDetail(tsCode: string) {
  return request.get<StockDetail>({ url: `/api/v1/market/stock-detail/${tsCode}`, showErrorMessage: false })
}

export function fetchIndustryList() {
  return request.get<string[]>({ url: '/api/v1/market/industry-list', showErrorMessage: false })
}

// ------------------------------------------------------------------ //
// Backtest APIs
// ------------------------------------------------------------------ //

export function fetchStrategies() {
  return request.get<Strategy[]>({ url: '/api/v1/backtest/strategies' })
}

export function createStrategy(data: {
  name: string
  strategy_type: string
  description?: string
  params?: Record<string, unknown>
}) {
  return request.post<Strategy>({ url: '/api/v1/backtest/strategies', data })
}

export interface PortfolioBacktestCreate {
  strategy_id: number
  ts_codes: string[]
  start_date: string
  end_date: string
  initial_capital: number
  max_positions?: number
  max_total_exposure?: number
  sizing_mode?: 'equal' | 'score' | 'inv_vol'
  hold_days?: number | null
  max_adv_pct?: number | null
  adv_lookback?: number
}

export interface AlphaFactorMetaItem {
  key: string
  label: string
  category: string
  source: string
  default_dir: number
  formula: string
}

export interface AlphaPortfolioPreset {
  key: string
  label: string
  rebalance_days: number
  top_n: number
  sizing_mode: 'equal' | 'inv_vol'
  factors: { factor_key: string; weight: number }[]
}

export interface FactorPortfolioBacktestCreate {
  strategy_id?: number | null
  ts_codes: string[]
  factors: { factor_key: string; weight: number }[]
  rebalance_days: number
  top_n: number
  max_total_exposure?: number
  sizing_mode?: 'equal' | 'inv_vol'
  start_date: string
  end_date: string
  initial_capital: number
  max_adv_pct?: number | null
  adv_lookback?: number
}

export interface FactorRankItem {
  rank: number
  ts_code: string
  name: string
  industry: string
  close: number
  pct_chg: number | null
  amount_yi: number
  score: number
  factor_z: Record<string, number>
}

export interface FactorRankResult {
  trade_date: string | null
  universe_count: number
  items: FactorRankItem[]
  note?: string
}

export function fetchFactorLibrary() {
  return request.get<{ factors: AlphaFactorMetaItem[]; presets: AlphaPortfolioPreset[] }>({
    url: '/api/v1/backtest/factor-library',
    showErrorMessage: false,
  })
}

export function submitFactorPortfolioBacktest(data: FactorPortfolioBacktestCreate) {
  return request.post<BacktestTask>({ url: '/api/v1/backtest/factor-portfolio', data })
}

export function submitFactorRank(data: {
  factors: { factor_key: string; weight: number }[]
  ts_codes?: string[] | null
  top_n?: number
  min_amount_yi?: number
  exclude_st?: boolean
}) {
  return request.post<FactorRankResult>({ url: '/api/v1/backtest/factor-rank', data })
}

export function submitBacktest(data: BacktestTaskCreate) {
  return request.post<BacktestTask>({ url: '/api/v1/backtest/tasks', data })
}

export function submitPortfolioBacktest(data: PortfolioBacktestCreate) {
  return request.post<BacktestTask>({ url: '/api/v1/backtest/portfolio', data })
}

export function fetchBacktestTasks(params?: { strategy_id?: number; limit?: number }) {
  return request.get<BacktestTask[]>({ url: '/api/v1/backtest/tasks', params })
}

export function fetchBacktestResult(taskId: number) {
  return request.get<BacktestResult>({ url: `/api/v1/backtest/tasks/${taskId}/result` })
}

export function fetchResearchLogs(params?: { strategy_id?: number; limit?: number }) {
  return request.get<ResearchLog[]>({ url: '/api/v1/backtest/research-logs', params, showErrorMessage: false })
}

// ------------------------------------------------------------------ //
// Custom Signals & AI Strategy Lab APIs
// ------------------------------------------------------------------ //

export interface CustomSignalCondition {
  field: string
  op: string
  value?: number | null
  right_field?: string | null
  offset_days?: number
}

export interface CustomSignal {
  id: number
  signal_key: string
  name: string
  description: string | null
  direction: number
  logic: 'AND' | 'OR'
  conditions: CustomSignalCondition[]
  sell_conditions: CustomSignalCondition[]
  enabled: boolean
  created_at: string | null
}

export interface CustomSignalMetaField {
  key: string
  label: string
  group: string
  scopes: string[]
}

export function fetchCustomSignalMeta() {
  return request.get<{ fields: CustomSignalMetaField[]; ops: { key: string; label: string }[] }>({
    url: '/api/v1/custom-signals/meta',
    showErrorMessage: false,
  })
}

export function fetchCustomSignals(enabledOnly = false) {
  return request.get<CustomSignal[]>({
    url: '/api/v1/custom-signals',
    params: enabledOnly ? { enabled_only: true } : {},
    showErrorMessage: false,
  })
}

export function createCustomSignal(data: {
  name: string
  description?: string
  direction?: number
  logic?: 'AND' | 'OR'
  conditions: CustomSignalCondition[]
  sell_conditions?: CustomSignalCondition[]
}) {
  return request.post<CustomSignal>({ url: '/api/v1/custom-signals', data })
}

export function deleteCustomSignal(id: number) {
  return request.del<{ id: number; deleted: boolean }>({ url: `/api/v1/custom-signals/${id}` })
}

export interface AiCritiqueResult {
  verdict: 'PASS' | 'REVISE' | 'REJECT'
  verdict_label: string
  strategy_name: string
  strategy_type: string
  summary: string
  issues: { severity: string; title: string; detail: string; fix: string }[]
  next_tests: string[]
  used_llm?: boolean
  attribution?: string
}

export interface AiIterateRound {
  round: number
  hypothesis: string
  expected_impact: string
  draft: { name: string; strategy_type: string; description: string; params: Record<string, unknown> }
  metrics: Record<string, number>
  quality_summary: string
  passed_quality: boolean
}

export interface AiIterateResult {
  goal: string
  ts_code: string
  start_date: string
  end_date: string
  used_llm: boolean
  rounds: AiIterateRound[]
  best_round: number
  best_draft: { name: string; strategy_type: string; description: string; params: Record<string, unknown> }
  critique: AiCritiqueResult
  note: string
}

export function aiIterateStrategy(data: {
  goal: string
  ts_code: string
  start_date: string
  end_date: string
  max_rounds?: number
  initial_capital?: number
}) {
  return request.post<AiIterateResult>({ url: '/api/v1/backtest/ai-iterate', data, timeout: 60000 })
}

export function aiCritiqueBacktest(taskId: number) {
  return request.post<AiCritiqueResult>({ url: `/api/v1/backtest/ai-critique/${taskId}`, timeout: 45000 })
}

export function fetchStrategyDefaults() {
  return request.get<{ initial_capital?: number; ai_max_rounds?: number }>({
    url: '/api/config/strategy',
    showErrorMessage: false,
  })
}

export interface PeerNormRow {
  ts_code: string
  name: string
  is_self: boolean
  is_index: boolean
  last_close: number
  rel_100: number | null
  pivot_100: number | null
  above_pivot: boolean
}

export interface CyqDistributionSnapshot {
  benefit_part: number
  avg_cost: number
  cost_70_low: number
  cost_70_high: number
  conc_70_pct: number
  cost_90_low: number
  cost_90_high: number
  conc_90_pct: number
  used_real_turnover: boolean
  peaks: { lower: number; upper: number; vol_share_pct: number }[]
  profile: { price: number; share_pct: number; is_profit: boolean }[]
}

export interface StockStructureSnapshot {
  ts_code?: string
  industry?: string | null
  available: boolean
  trade_date?: string
  last_close?: number
  adjusted_mode?: string
  close_in_range_pct?: number | null
  gap_open_fade?: boolean
  resistance_zone?: { lower: number; upper: number } | null
  support_zone?: { lower: number; upper: number } | null
  box_mid?: number | null
  box_pos_pct?: number | null
  thrust_low?: number | null
  last_rebound_high?: number | null
  next_resistance_lower?: number | null
  headroom_status?: string
  invalidation_ref?: number | null
  space_risk_ratio?: number | null
  max_entry_price?: number | null
  max_shares_100?: number
  pivot_100?: number | null
  structure_state?: string
  structure_state_label?: string
  confirm_status?: 'confirmed' | 'provisional'
  confirm_label?: string
  breakpoints?: { index: number; date: string; kind: 'halt' | 'dividend'; detail: string }[]
  latest_segment_start_date?: string
  timeframe_reconciliation?: {
    status: 'match' | 'partial' | 'mismatch' | 'unmeasured'
    label: string
    reason: string
    overlap_pct?: number | null
    weekly_bars?: number
    daily_span?: string[]
    matched_weekly_span?: string[] | null
  }
  volume_profile_peaks?: { lower: number; upper: number; vol_share_pct: number }[]
  cyq?: CyqDistributionSnapshot | null
  unfilled_gaps?: { direction: 'up' | 'down'; date: string; lower: number; upper: number }[]
  weekly_horizon?: {
    resistances: { price: number; date: string; source: string }[]
    supports: { price: number; date: string; source: string }[]
  }
  peer_norm_rows?: PeerNormRow[]
}

export function fetchStockStructure(tsCode: string, params?: { limit?: number; risk_budget_yuan?: number }) {
  return request.get<StockStructureSnapshot>({ url: `/api/v1/market/stock/${tsCode}/structure`, params })
}

export function createTradePlan(data: Record<string, unknown>) {
  return request.post<Record<string, unknown>>({ url: '/api/v1/backtest/trade-plans', data })
}

export function listTradePlans(params?: { ts_code?: string; limit?: number }) {
  return request.get<{ items: any[]; three_ledgers_summary: any }>({ url: '/api/v1/backtest/trade-plans', params })
}

export function createTradeReview(planId: number, data: Record<string, unknown>) {
  return request.post<Record<string, unknown>>({ url: `/api/v1/backtest/trade-plans/${planId}/review`, data })
}

export function reconcileThesisMilestones(params?: { as_of?: string; benchmark_code?: string }) {
  return request.post<Record<string, any>>({ url: '/api/v1/backtest/trade-plans/reconcile-theses', params })
}

export function evaluateStrategyDecay(strategyId: number, params?: { rolling_window?: number }) {
  return request.post<Record<string, any>>({ url: `/api/v1/backtest/strategies/${strategyId}/evaluate-decay`, params })
}

export function resetStrategyHealth(strategyId: number) {
  return request.post<Strategy>({ url: `/api/v1/backtest/strategies/${strategyId}/reset-health` })
}

export interface SnapshotReplayResult {
  task_id: number
  verified: boolean
  hash_matched: boolean
  exact_match: boolean
  snapshot_hash: string
  mode: string
  expected_summary: Record<string, any>
  replayed_summary: Record<string, any>
  capacity_summary?: Record<string, any> | null
}

export interface PaperAccountItem {
  id: number
  name: string
  strategy_id?: number | null
  bar_freq: '5m' | '1D'
  initial_capital: number
  cash: number
  total_equity: number
  nav: number
  shadow_benchmark_code: string
  status: string
  last_step_time?: string | null
}

export interface PaperAccountDetail {
  account: PaperAccountItem & { config?: Record<string, any> | null; created_at?: string | null }
  positions: {
    ts_code: string
    shares: number
    available_shares: number
    avg_cost: number
    last_price: number
    market_value: number
    unrealized_pnl_pct: number
    last_buy_date?: string | null
  }[]
  orders: {
    id: number
    ts_code: string
    side: 'buy' | 'sell'
    shares: number
    fill_price: number
    fee_yuan: number
    bar_time: string
    bar_freq: string
    data_source: string
    status: string
    note?: string | null
  }[]
  nav_logs: {
    snap_time: string
    bar_freq: string
    data_source: string
    paper_equity: number
    paper_nav: number
    shadow_nav?: number | null
    nav_diff_pct?: number | null
    tracking_error_pct?: number | null
  }[]
  shadow_comparison: {
    shadow_benchmark_code: string
    latest_paper_nav: number
    latest_shadow_nav?: number | null
    latest_nav_diff_pct: number
    tracking_error_pct: number
    max_abs_diff_pct: number
    latest_data_source: string
  }
}

export function replayBacktestSnapshot(taskId: number) {
  return request.post<SnapshotReplayResult>({ url: `/api/v1/backtest/tasks/${taskId}/replay-snapshot` })
}

export function fetchPaperAccounts() {
  return request.get<PaperAccountItem[]>({ url: '/api/v1/backtest/paper/accounts', showErrorMessage: false })
}

export function createPaperAccount(data: {
  name: string
  bar_freq: '5m' | '1D'
  initial_capital: number
  strategy_id?: number | null
  shadow_benchmark_code?: string
  universe?: string[]
}) {
  return request.post<PaperAccountItem>({ url: '/api/v1/backtest/paper/accounts', data })
}

export function fetchPaperAccountDetail(accountId: number) {
  return request.get<PaperAccountDetail>({ url: `/api/v1/backtest/paper/accounts/${accountId}`, showErrorMessage: false })
}

export function placePaperOrder(
  accountId: number,
  data: { ts_code: string; side: 'buy' | 'sell'; shares: number; fill_price?: number | null; note?: string },
) {
  return request.post<Record<string, any>>({ url: `/api/v1/backtest/paper/accounts/${accountId}/orders`, data })
}

export function stepPaperAccount(
  accountId: number,
  data: { bar_freq?: '5m' | '1D'; shadow_nav_override?: number | null; auto_signal?: boolean },
) {
  return request.post<Record<string, any>>({ url: `/api/v1/backtest/paper/accounts/${accountId}/step`, data })
}

export function syncAndStepPaperAccount(
  accountId: number,
  data?: { auto_signal?: boolean; limit?: number },
) {
  return request.post<Record<string, any>>({
    url: `/api/v1/backtest/paper/accounts/${accountId}/sync-and-step`,
    data: data ?? {},
    timeout: 45000,
  })
}

// ------------------------------------------------------------------ //
// Monitor APIs
// ------------------------------------------------------------------ //

export function fetchSystemHealth() {
  return request.get<SystemHealth>({ url: '/api/v1/monitor/health' })
}

export function fetchSyncLogs(params?: { limit?: number }) {
  return request.get<unknown[]>({ url: '/api/v1/tasks/logs', params })
}
