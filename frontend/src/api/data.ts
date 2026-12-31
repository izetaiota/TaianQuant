import request from '@/utils/http'

export interface TaskSummary {
  task_key: string
  label: string
  task_name: string
  last_status: 'success' | 'failed' | 'running' | null
  last_records: number | null
  last_started_at: string | null
  last_finished_at: string | null
  last_duration_s: number | null
}

export interface SyncLogItem {
  id: number
  task_name: string
  status: 'success' | 'failed' | 'running'
  records: number | null
  message: string | null
  retry_count: number
  started_at: string | null
  finished_at: string | null
  duration_s: number | null
}

export interface SyncLogDetail extends SyncLogItem {
  error_detail: string | null
}

export interface SyncLogPage {
  total: number
  page: number
  page_size: number
  items: SyncLogItem[]
}

export interface TriggerResult {
  task_id: string
  task_key: string
  task_name: string
  label: string
}

export interface TaskStatusResult {
  task_id: string
  state: 'PENDING' | 'STARTED' | 'SUCCESS' | 'FAILURE' | 'RETRY'
  result?: unknown
  error?: string
  info?: string
}

export function fetchTaskSummary() {
  return request.get<TaskSummary[]>({ url: '/api/v1/data/task-summary' })
}

export function triggerTask(taskKey: string, params?: { trade_date?: string }) {
  return request.post<TriggerResult>({ url: `/api/v1/data/trigger/${taskKey}`, params })
}

export function fetchTaskStatus(taskId: string) {
  return request.get<TaskStatusResult>({ url: `/api/v1/data/task-status/${taskId}` })
}

export function fetchSyncLogs(params: {
  task_name?: string
  status?: string
  start_date?: string
  end_date?: string
  page?: number
  page_size?: number
}) {
  return request.get<SyncLogPage>({ url: '/api/v1/data/sync-logs', params })
}

export function fetchSyncLogDetail(id: number) {
  return request.get<SyncLogDetail>({ url: `/api/v1/data/sync-logs/${id}` })
}

export interface FactorIcItem {
  key: string
  category: string
  label: string
  source?: string
  sample_count: number
  rank_ic: number | null
  latest_ic?: number | null
  ic_std?: number | null
  icir?: number | null
  win_rate_pct?: number | null
  q5_minus_q1_pct?: number | null
  periods_used?: number
  direction: string
}

export interface FactorIcResult {
  eval_date: string | null
  fwd_date: string | null
  start_eval_date?: string | null
  horizon_days: number
  rolling_periods?: number
  periods_used?: number
  sample_count: number
  factors: FactorIcItem[]
  note?: string
}

export interface ExportDatasetResult {
  rows: number
  stocks?: number
  format: string | null
  path: string | null
  size_bytes?: number
  adjust_mode?: string
  note?: string
}

export function fetchFactorIc(horizonDays = 5, evalDate?: string, rollingPeriods = 1) {
  return request.get<FactorIcResult>({
    url: '/api/v1/data/factor-ic',
    params: {
      horizon_days: horizonDays,
      rolling_periods: rollingPeriods,
      ...(evalDate ? { eval_date: evalDate } : {}),
    },
    showErrorMessage: false,
  })
}

export function exportAShareDataset(data: {
  start_date: string
  end_date: string
  ts_codes?: string[] | null
  adjust_mode?: 'qfq' | 'raw'
}) {
  return request.post<ExportDatasetResult>({
    url: '/api/v1/data/export-dataset',
    data,
  })
}
