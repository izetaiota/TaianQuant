/**
 * 行情榜单、分时走势与机构持仓统一 API 封装
 */
import request from '@/utils/http'

export interface StockSeriesEntry {
  points: { t: string; p: number }[]
  base: number | null
}

export function fetchMarketLeaders<T = Record<string, any>>(params: {
  type: string
  limit?: number
}) {
  return request.get<T[]>({
    url: '/api/v1/market/leaders',
    params,
    showErrorMessage: false,
  }) as unknown as Promise<T[]>
}

export function fetchStockSeries(codes: string[], days = 20) {
  return request.get<Record<string, StockSeriesEntry>>({
    url: '/api/v1/market/stock-series',
    params: { codes: codes.join(','), days },
    showErrorMessage: false,
  }) as unknown as Promise<Record<string, StockSeriesEntry>>
}

export function triggerSyncLatestMarket() {
  return request.post({
    url: '/api/v1/market/sync-latest',
    showErrorMessage: false,
  })
}

export function fetchInstitutionHeavyStocks<T = Record<string, any>>(limit = 20) {
  return request.get<T[]>({
    url: '/api/v1/institution/heavy-stocks',
    params: { limit },
    showErrorMessage: false,
  }) as unknown as Promise<T[]>
}

export function fetchNorthboundHoldings<T = Record<string, any>>(limit = 20, market: 'all' | 'SH' | 'SZ' = 'all') {
  return request.get<T[]>({
    url: '/api/v1/institution/northbound',
    params: { limit, market },
    showErrorMessage: false,
  }) as unknown as Promise<T[]>
}

export function triggerSyncInstitutionHoldings() {
  return request.post({
    url: '/api/v1/institution/sync/institution-holdings',
    showErrorMessage: false,
  })
}

export function triggerSyncNorthbound() {
  return request.post({
    url: '/api/v1/institution/sync/northbound',
    showErrorMessage: false,
  })
}

export interface EtfFlowOverviewResp {
  latest_date: string | null
  core_pool_size: number
  latest_valid_core_count: number
  core_complete: boolean
  core_net_inflow_yi: number | null
  partial_inflow_yi: number | null
  category_labels: Record<string, string>
  daily_series: {
    trade_date: string
    core_valid_count: number
    core_complete: boolean
    core_net_inflow_yi: number | null
    partial_inflow_yi: number | null
    categories: Record<string, number>
  }[]
  category_summary: {
    category: string
    label: string
    etf_count: number
    today_inflow_yi: number
    sum_5d_yi: number
  }[]
  etf_rows: {
    ts_code: string
    name: string
    category: string
    category_label: string
    benchmark_index: string | null
    is_core_22: boolean
    trade_date: string | null
    fd_share: number | null
    share_change: number | null
    close: number | null
    net_inflow_amt: number | null
    sum_5d_amt: number | null
    sum_20d_amt: number | null
  }[]
}

export interface NationalTeamStocksResp {
  periods: string[]
  selected_period: string | null
  prev_period: string | null
  items: {
    ts_code: string
    name: string
    industry: string | null
    period: string
    ann_date: string | null
    national_count: number
    national_hold_ratio: number
    prev_hold_ratio: number | null
    ratio_change: number | null
    action: string
    close: number | null
    pct_chg: number | null
    total_mv_yi: number | null
    holders: { name: string; type?: string; ratio?: number; amount?: number }[]
  }[]
}

export interface EtfHoldersOverviewResp {
  periods: string[]
  selected_period: string | null
  summary: {
    ts_code: string
    name: string
    category: string
    category_label: string
    ann_date: string | null
    national_ratio: number
    national_share: number
    national_share_change: number
    national_holders: string[]
    source_url: string | null
  }[]
  holders: {
    ts_code: string
    etf_name: string
    category_label: string
    period: string
    rank: number | null
    holder_name: string
    is_national: boolean
    hold_share: number | null
    hold_ratio: number
    share_change: number | null
    source_url: string | null
  }[]
}

export function fetchNationalEtfFlow(days = 30, category = 'all') {
  return request.get<EtfFlowOverviewResp>({
    url: '/api/v1/institution/national-team/etf-flow',
    params: { days, category },
    showErrorMessage: false,
  }) as unknown as Promise<EtfFlowOverviewResp>
}

export function fetchNationalTeamStocks(period?: string, limit = 80) {
  return request.get<NationalTeamStocksResp>({
    url: '/api/v1/institution/national-team/stocks',
    params: { period: period || undefined, limit },
    showErrorMessage: false,
  }) as unknown as Promise<NationalTeamStocksResp>
}

export function fetchNationalEtfHolders(tsCode?: string, period?: string) {
  return request.get<EtfHoldersOverviewResp>({
    url: '/api/v1/institution/national-team/etf-holders',
    params: { ts_code: tsCode || undefined, period: period || undefined },
    showErrorMessage: false,
  }) as unknown as Promise<EtfHoldersOverviewResp>
}

export function triggerSyncEtfShare(days = 35) {
  return request.post<{ mode?: string; message?: string }>({
    url: '/api/v1/institution/sync/etf-share',
    params: { days },
    showErrorMessage: false,
  })
}

export function fetchSyncEtfShareStatus() {
  return request.get<{
    running?: boolean
    last_error?: string
    records?: number
    synced_etfs?: number
  }>({
    url: '/api/v1/institution/sync/etf-share/status',
    showErrorMessage: false,
  })
}

export function triggerSyncEtfHolders(limitEtfs = 12) {
  return request.post<{ mode?: string; message?: string }>({
    url: '/api/v1/institution/sync/etf-holders',
    params: { limit_etfs: limitEtfs },
    showErrorMessage: false,
  })
}

export function fetchSyncEtfHoldersStatus() {
  return request.get<{
    running?: boolean
    current?: number
    total?: number
    current_code?: string
    matched_etfs?: number
    holder_rows?: number
    last_error?: string
  }>({
    url: '/api/v1/institution/sync/etf-holders/status',
    showErrorMessage: false,
  })
}
