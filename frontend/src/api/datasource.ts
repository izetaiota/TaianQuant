import request from '@/utils/http'

// ── Types ─────────────────────────────────────────────────

export type DsHealthStatus = 'ok' | 'degraded' | 'failed' | 'no_key' | 'disabled' | 'unknown'

export interface DsHealth {
  status: DsHealthStatus
  status_label: string
  latency_ms: number | null
  message: string
  /** 上游数据自身时间（用于发现「拉取成功但上游滞后」） */
  upstream_time: string | null
  extra: Record<string, any>
}

export interface DsTimelinePoint {
  time: string
  requests: number
  hit_rate: number
  hits: number
  misses: number
  merged: number
  degraded: number
  errors: number
  upstream: number
}

export interface DsTimelineResult {
  points: DsTimelinePoint[]
  minutes: number
  bucket: number
}

export interface DsQuoteRow {
  name: string
  code: string
  price: number | null
  prev_close: number | null
  open: number | null
  snapshot_time: string | null
  source: string
}

/** 实时行情预览载荷 */
export interface DsQuotePreview {
  rows: DsQuoteRow[]
  source: string
  fallback_reason: string | null
}

export interface DsHsgtFlowRow {
  trade_date: string
  hgt: number | null
  sgt: number | null
  north_money: number | null
  south_money: number | null
}

export interface DsHsgtTop10Row {
  ts_code: string
  name: string
  rank: number | null
  close: number | null
  change: number | null
  amount: number | null
  net_amount: number | null
}

/** 沪深港通资金流向预览载荷 */
export interface DsHsgtPreview {
  trade_date: string
  latest: DsHsgtFlowRow
  series: DsHsgtFlowRow[]
  top10: DsHsgtTop10Row[]
  unit: string
}

/** 不同数据源的预览结构不同，由前端按 id 分支渲染 */
export interface DsPreviewResult {
  id: string
  data: DsQuotePreview | DsHsgtPreview | Record<string, any>
}

export interface DataSourceItem {
  id: string
  name: string
  provider: string
  category: string
  category_label: string
  description: string
  needs_key: boolean
  key_configured: boolean
  enabled: boolean
  default_ttl: number
  effective_ttl: number
  endpoints: string[]
  doc_url: string | null
  consumers: string[]
  supports_preview: boolean
  health: DsHealth | null
}

export interface DsCategory {
  value: string
  label: string
  count: number
}

export interface DataSourceListResult {
  items: DataSourceItem[]
  categories: DsCategory[]
  total: number
}

export interface DsCacheStats {
  hits: number
  misses: number
  merged: number
  degraded: number
  errors: number
  upstream: number
  hit_rate: number
  size: number
  backoff_keys: number
}

export interface DsOverview {
  total: number
  status_counts: Record<DsHealthStatus, number>
  cache: DsCacheStats
}

// ── API ───────────────────────────────────────────────────

export function fetchDataSources(params?: { category?: string; with_health?: boolean }) {
  return request.get<DataSourceListResult>({
    url: '/api/v1/datasource/list',
    params
  })
}

export function fetchDataSourceOverview() {
  return request.get<DsOverview>({
    url: '/api/v1/datasource/overview'
  })
}

export function fetchDataSourceStats() {
  return request.get<{ cache: DsCacheStats; backoff_keys: string[] }>({
    url: '/api/v1/datasource/stats'
  })
}

export function probeDataSource(id: string) {
  return request.get<DsHealth & { id: string; key_configured: boolean }>({
    url: `/api/v1/datasource/${id}/health`
  })
}

export function refreshDataSource(id: string) {
  return request.post<DsHealth & { id: string; invalidated: number }>({
    url: `/api/v1/datasource/${id}/refresh`
  })
}

export function fetchDataSourceTimeline(params?: { minutes?: number; bucket?: number }) {
  return request.get<DsTimelineResult>({
    url: '/api/v1/datasource/timeline',
    params
  })
}

export function previewDataSource(id: string, symbols?: string) {
  return request.get<DsPreviewResult>({
    url: `/api/v1/datasource/${id}/preview`,
    params: symbols ? { symbols } : undefined
  })
}

export function sweepDataSourceCache() {
  return request.post<{ removed: number }>({
    url: '/api/v1/datasource/cache/sweep'
  })
}

export function patchDataSource(
  id: string,
  data: { enabled?: boolean; ttl?: number; reset_ttl?: boolean }
) {
  return request.request<DataSourceItem & { invalidated: number }>({
    method: 'PATCH',
    url: `/api/v1/datasource/${id}`,
    data
  })
}
