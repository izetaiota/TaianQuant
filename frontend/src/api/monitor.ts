import request from '@/utils/http'

// ──────────────────────────────────────────────
// 市场情绪 / 简报 / 共识
// ──────────────────────────────────────────────

export interface EmotionFactor {
  name: string
  group?: string
  value: number | null
  score: number | null
  absolute?: number | null
  detail?: string
  percentile?: number | null
}

export interface EmotionSnapshot {
  trade_date: string
  emotion_score: number | null
  score: number | null
  heat: number | null
  profit: number | null
  structure: number | null
  phase: string
  confidence: string
  history_samples?: number
  smoothed_score?: number | null
  trend_vs_prev3?: number | null
  missing?: string[]
  factors: Record<string, EmotionFactor>
  groups?: Record<string, number | null>
  group_labels?: Record<string, string>
  phase_note?: string
  note?: string
}

export interface EmotionHistoryItem {
  trade_date: string
  score: number | null
  heat: number | null
  profit: number | null
  structure: number | null
  phase: string
  confidence: string
  trend_vs_prev3: number | null
}

export interface LadderStock {
  ts_code: string
  name: string | null
  industry?: string | null
  first_time?: string | null
  open_times?: number | null
  theme?: string
}

export interface LadderLevel {
  height: number
  count: number
  stocks: LadderStock[]
  promotion_rate: number | null
}

export interface Ladder {
  trade_date: string
  limit_up: number
  lianban: number
  max_height: number
  broken_count: number
  limit_down_count: number
  levels: LadderLevel[]
}

export interface ThemeHeat {
  theme: string
  limit_up: number
  lianban: number
  max_height: number
  share: number
  stocks?: { ts_code: string; name: string | null; height: number }[]
}

export interface ConsensusStock {
  name: string
  mentions: number
  positive: number
  negative: number
  neutral: number
  stance: string
}

export interface Consensus {
  trade_date: string
  period: string
  period_label: string
  window: string[]
  total: number
  related: number
  sentiment: Record<string, number>
  bull_share: number | null
  by_source: Record<string, Record<string, number>>
  stocks: ConsensusStock[]
  themes: { term: string; mentions: number }[]
  top_posts: { source_label: string; title: string; author: string; sentiment_label: string; engagement: number; url: string }[]
  summary: string | null
  note?: string
}

export interface CheckItem {
  trade_date: string
  period_label: string
  target_date: string
  bull_samples: number
  bear_samples: number
  bull_hit_rate: number | null
  bear_hit_rate: number | null
  baseline_up_ratio: number | null
  verdict: string
}

export interface Brief {
  trade_date: string
  period: string
  period_label: string
  sections: { title: string; lines: string[] }[]
  text: string
  note?: string
}

const SHORT = '/api/v1/short-term'

export function fetchLatestEmotion() {
  return request.get<EmotionSnapshot>({ url: `${SHORT}/emotion/latest` })
}

export function fetchEmotion(tradeDate: string) {
  return request.get<EmotionSnapshot>({ url: `${SHORT}/emotion`, params: { trade_date: tradeDate } })
}

export function fetchEmotionHistory(days = 60, endDate?: string) {
  return request.get<{ items: EmotionHistoryItem[]; count: number }>({
    url: `${SHORT}/emotion/history`,
    params: { days, ...(endDate ? { end_date: endDate } : {}) }
  })
}

export function fetchLadder(tradeDate?: string) {
  return request.get<Ladder>({ url: `${SHORT}/ladder`, params: tradeDate ? { trade_date: tradeDate } : {} })
}

export function fetchThemes(tradeDate?: string, topN = 10) {
  return request.get<{ trade_date: string; limit_up: number; tagged: number; themes: ThemeHeat[]; note?: string }>({
    url: `${SHORT}/themes`,
    params: { top_n: topN, ...(tradeDate ? { trade_date: tradeDate } : {}) }
  })
}

export interface Mainline10Min {
  trade_date: string
  limit_up: number
  broken_count: number
  limit_down_count: number
  broken_rate_pct: number | null
  max_height: number
  early_limit_ups: { ts_code: string; name: string; first_time: string; limit_times: number; theme: string }[]
  current_mainlines: (ThemeHeat & { tier: string; continuity: string })[]
  potential_mainlines: (ThemeHeat & { tier: string; continuity: string })[]
  traps: string[]
}

export function fetchMainline10Min(tradeDate?: string) {
  return request.get<Mainline10Min>({
    url: `${SHORT}/mainline-10min`,
    params: tradeDate ? { trade_date: tradeDate } : {},
    showErrorMessage: false,
  })
}

export function fetchConsensus(tradeDate: string, period: string) {
  return request.get<Consensus>({ url: `${SHORT}/consensus`, params: { trade_date: tradeDate, period }, showErrorMessage: false })
}

export function fetchConsensusChecks(days = 10) {
  return request.get<{ items: CheckItem[]; count: number; avg_bull_hit_rate: number | null; note?: string }>({
    url: `${SHORT}/consensus/checks`,
    params: { days },
    showErrorMessage: false
  })
}

export function fetchBrief(tradeDate?: string, period = 'pre_market') {
  return request.get<Brief>({ url: `${SHORT}/brief`, params: { period, ...(tradeDate ? { trade_date: tradeDate } : {}) } })
}

export interface EmotionSyncStatus {
  running: boolean
  current: number
  total: number
  current_date: string
  synced_days: number
  computed_days: number
  latest_date: string
  last_error: string
  finished_at: string
}

export function triggerSyncEmotionLatest(lookbackDays = 30) {
  return request.post<{ mode: string; message: string }>({
    url: `${SHORT}/sync-latest`,
    params: { lookback_days: lookbackDays }
  })
}

export function fetchSyncEmotionStatus() {
  return request.get<EmotionSyncStatus>({
    url: `${SHORT}/sync-latest/status`,
    showErrorMessage: false
  })
}

// ──────────────────────────────────────────────
// 监控评估
// ──────────────────────────────────────────────

export interface MonitorItem {
  id: number
  ts_code: string
  name: string | null
  kind: 'watch' | 'position'
  cost_price: number | null
  shares: number | null
  note: string | null
  enabled: boolean
  sort_order: number
}

export interface MonitorRule {
  id: number
  name: string
  signal: string
  ts_code: string | null
  params: Record<string, unknown>
  level: 'info' | 'warning' | 'critical'
  enabled: boolean
  notify: boolean
  cooldown_days: number
  last_fired_date: string | null
}

export interface RuleHit {
  rule_id: number
  rule_name: string
  signal: string
  level: string
  notify: boolean
  title: string
}

export interface Finding {
  ts_code: string
  name: string
  kind: 'watch' | 'position'
  grade: '机会' | '风险' | '观察' | '无信号'
  net: number
  signals: Record<string, string>
  close: number | null
  pct_chg: number | null
  position_60: number | null
  pnl_pct: number | null
  facts: Record<string, number | null>
  plan: { stop: number; entry: number; target: number; date: string; rating: string | null } | null
  rule_hits: RuleHit[]
  stale: string | null
  /** 本地历史不支持其方向、未计入分级的信号 */
  excluded: string[]
  reasons: string[]
}

export interface EventItem {
  id: number
  rule_id: number
  trade_date: string
  ts_code: string
  name: string | null
  signal: string
  level: string
  title: string
  detail: Record<string, unknown>
}

export interface SignalMeta {
  key: string
  name: string
  group: string
  direction: number
  weight: number
  desc: string
}

export interface ReliabilityRow {
  key: string
  name: string
  group: string
  direction: number
  weight: number
  samples: number
  win_rate: number | null
  median: number | null
  mean: number | null
  excess_win: number
  excess_median: number
  enough_samples: boolean
  /** 本地历史是否支持该信号的方向 */
  support: 'support' | 'contradict' | 'none'
}

export interface NotifyConfig {
  feishu: { webhook: string; secret_set: boolean }
  dingtalk: { webhook: string; secret_set: boolean }
  events: Record<string, boolean>
  event_labels: Record<string, string>
}

export interface NotifyLogItem {
  id: number
  event_type: string
  event_label: string
  event_key: string | null
  channel: string
  title: string
  status: 'sent' | 'failed' | 'skipped'
  error: string | null
  created_at: string
}

const ENGINE = '/api/v1/monitor-engine'

export function fetchMonitorItems() {
  return request.get<MonitorItem[]>({ url: `${ENGINE}/items` })
}
export function addMonitorItem(data: Partial<MonitorItem>) {
  return request.post<MonitorItem>({ url: `${ENGINE}/items`, data })
}
export function updateMonitorItem(id: number, data: Partial<MonitorItem>) {
  return request.put<MonitorItem>({ url: `${ENGINE}/items/${id}`, data })
}
export function deleteMonitorItem(id: number) {
  return request.del<{ id: number; deleted: boolean }>({ url: `${ENGINE}/items/${id}` })
}
export function fetchCatalog() {
  return request.get<{
    signals: SignalMeta[]
    threshold_rules: { key: string; name: string; field: string; op: string; unit: string }[]
    grades: string[]
    levels: string[]
    radar_min: number
    min_bars: number
    /** 收盘评估判断「本地历史是否支持信号方向」所用的口径 */
    support_horizon: number
    support_days: number
    note: string
  }>({ url: `${ENGINE}/catalog` })
}
export function fetchMonitorRules() {
  return request.get<MonitorRule[]>({ url: `${ENGINE}/rules` })
}
export function addMonitorRule(data: Partial<MonitorRule>) {
  return request.post<MonitorRule>({ url: `${ENGINE}/rules`, data })
}
export function updateMonitorRule(id: number, data: Partial<MonitorRule>) {
  return request.put<MonitorRule>({ url: `${ENGINE}/rules/${id}`, data })
}
export function deleteMonitorRule(id: number) {
  return request.del<{ id: number; deleted: boolean }>({ url: `${ENGINE}/rules/${id}` })
}
export function testMonitorRule(data: Partial<MonitorRule>) {
  return request.post<{ trade_date: string; would_fire: number; samples: { ts_code: string; name: string; title: string }[]; total: number; note: string }>({
    url: `${ENGINE}/rules/test`,
    data
  })
}
export function fetchScan(tradeDate?: string) {
  return request.get<{
    trade_date: string
    findings: Finding[]
    context: string
    phase_change: { from: string; to: string; score: number; prev_score: number } | null
    digest: string
    skipped?: string
  }>({ url: `${ENGINE}/scan`, params: tradeDate ? { trade_date: tradeDate } : {} })
}
export function runMonitor(tradeDate?: string) {
  return request.post<{
    trade_date: string
    grades: Record<string, number>
    events: number
    phase_change: { from: string; to: string } | null
    notifications: { channel: string; status: string; error: string | null }[]
    skipped?: string
  }>({ url: `${ENGINE}/run`, params: tradeDate ? { trade_date: tradeDate } : {} })
}
export function fetchMonitorEvents(days = 20) {
  return request.get<{ items: EventItem[]; count: number }>({ url: `${ENGINE}/events`, params: { days } })
}
export function fetchReliability(horizon = 5, days = 250, tsCode?: string) {
  return request.get<{
    horizon: number
    days: number
    stocks?: number
    start_date?: string
    end_date?: string
    baseline: { samples: number; win_rate: number | null; median: number | null }
    signals: ReliabilityRow[]
    note: string
  }>({
    url: `${ENGINE}/reliability`,
    params: { horizon, days, ...(tsCode ? { ts_code: tsCode } : {}) }
  })
}
export function fetchNotifyConfig() {
  return request.get<NotifyConfig>({ url: `${ENGINE}/notify/config` })
}
export function saveNotifyConfig(data: { feishu: Record<string, string>; dingtalk: Record<string, string>; events: Record<string, boolean> }) {
  return request.put<NotifyConfig>({ url: `${ENGINE}/notify/config`, data })
}
export function sendTestNotify() {
  return request.post<{ results: { channel: string; status: string; error: string | null }[]; sent: boolean }>({ url: `${ENGINE}/notify/test` })
}
export function fetchNotifyLogs(limit = 50) {
  return request.get<{ items: NotifyLogItem[]; count: number }>({ url: `${ENGINE}/notify/logs`, params: { limit } })
}

// ──────────────────────────────────────────────
// 持仓巡检
// ──────────────────────────────────────────────

export interface InspectionHolding {
  ts_code: string
  name: string
  shares: number
  close: number
  market_value: number
  weight_pct: number
  pnl_pct: number | null
  vol_pct: number | null
  drawdown_pct: number | null
  stop_pct: number | null
  high_risk: boolean
  risk_reasons: string[]
  short_term?: boolean
  theme?: string | null
  grade?: string
  rating?: string | null
  rating_date?: string
  state_score: number
  state_basis: string
  stale?: string
}

export interface InspectionResult {
  trade_date: string
  profile: string
  profile_label: string
  holdings: InspectionHolding[]
  skipped: { ts_code: string; name: string; reason: string }[]
  metrics: {
    holdings: number
    total_assets: number
    cash_amount: number
    position_pct: number
    cash_pct: number
    max_single_pct: number
    top3_pct: number
    hhi: number
    weighted_vol_pct: number | null
    stop_risk_pct: number
    stop_coverage_pct: number
    high_risk_pct: number
    short_term_pct: number
    ai_coverage_pct: number
    themes: { theme: string; weight_pct: number; count: number }[]
    high_correlations: { left: string; left_name: string; right: string; right_name: string; correlation: number; combined_pct: number }[]
    risk_contributions: { ts_code: string; name: string; weight_pct: number; share_pct: number }[]
    weighted_pnl_pct?: number | null
    drawdown_pause_alert?: {
      triggered: boolean
      weighted_pnl_pct: number | null
      heavy_loss_holdings: string[]
      message: string
    }
    reverse_repo_window?: {
      active: boolean
      level: string
      holiday_t2: boolean
      holiday_t1: boolean
      holiday_days: number
      is_month_end: boolean
      is_quarter_end: boolean
      hint: string
    }
    review_4q_template?: {
      per_trade: string[]
      weekly_monthly: string[]
    }
  }
  scores: { state: number; resilience: number; diversification: number; style: number; total: number; capped: boolean; weights: Record<string, number> }
  warnings: string[]
  notes: string[]
  text: string
}

export function fetchInspectionProfiles() {
  return request.get<{
    profiles: Record<string, { label: string; max_single: number; max_top3: number; min_cash: number; max_high_risk: number; max_stop_risk: number; max_short_term: number; theme_limit: number }>
    weights: Record<string, number>
    labels: Record<string, string>
    note: string
  }>({ url: `${ENGINE}/inspection/profiles` })
}
export function runInspection(data: { profile: string; cash_amount: number; save: boolean }) {
  return request.post<InspectionResult>({ url: `${ENGINE}/inspection/run`, data })
}
export function fetchLatestInspection() {
  return request.get<InspectionResult & { id: number; created_at: string }>({ url: `${ENGINE}/inspection/latest`, showErrorMessage: false })
}
export function fetchInspectionHistory(limit = 30) {
  return request.get<{ items: { trade_date: string; profile: string; scores: { total: number; state: number; resilience: number; diversification: number; style: number }; position_pct: number | null }[]; count: number }>({
    url: `${ENGINE}/inspection/history`,
    params: { limit },
    showErrorMessage: false
  })
}
