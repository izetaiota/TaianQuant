/**
 * 驾驶舱 QuoteRow 微批处理调度器
 * 将同一渲染周期内数十个 QuoteRow 发起的单个 minute / stock-flows / stock-boards 请求
 * 合并为少量批量请求（batch-minute <= 30，stock-flows <= 50）并做短时记忆缓存，
 * 避免切换版面时浏览器 HTTP 连接池被 N+1 请求打满。
 */
import { api, type FlowStock, type MinuteData, type StockBoards } from './api'

type Entry<T> = { value: T | null; expiresAt: number }

const minuteCache = new Map<string, Entry<MinuteData>>()
const flowCache = new Map<string, Entry<FlowStock>>()
const boardsCache = new Map<string, Entry<StockBoards>>()

const minutePending = new Map<string, Array<(v: MinuteData | null) => void>>()
let minuteTimer: number | null = null

export function fetchMinuteBatched(code: string): Promise<MinuteData | null> {
  if (!code) return Promise.resolve(null)
  const hit = minuteCache.get(code)
  if (hit && hit.expiresAt > Date.now()) return Promise.resolve(hit.value)

  return new Promise((resolve) => {
    const list = minutePending.get(code) || []
    list.push(resolve)
    minutePending.set(code, list)
    if (minuteTimer == null) {
      minuteTimer = window.setTimeout(flushMinuteQueue, 40)
    }
  })
}

async function flushMinuteQueue() {
  minuteTimer = null
  const entries = [...minutePending.entries()]
  minutePending.clear()
  if (!entries.length) return

  const codes = entries.map(([c]) => c)
  const chunks: string[][] = []
  for (let i = 0; i < codes.length; i += 30) {
    chunks.push(codes.slice(i, i + 30))
  }

  const merged: Record<string, MinuteData | null> = {}
  await Promise.allSettled(
    chunks.map(async (chunk) => {
      try {
        const res = await api.batchMinute(chunk)
        Object.assign(merged, res || {})
      } catch {
        /* 保持 null */
      }
    }),
  )

  const exp = Date.now() + 8000
  for (const [code, resolvers] of entries) {
    const val = merged[code] ?? null
    minuteCache.set(code, { value: val, expiresAt: exp })
    for (const r of resolvers) r(val)
  }
}

const flowPending = new Map<string, Array<(v: FlowStock | null) => void>>()
let flowTimer: number | null = null

export function fetchFlowBatched(code: string): Promise<FlowStock | null> {
  if (!code) return Promise.resolve(null)
  const hit = flowCache.get(code)
  if (hit && hit.expiresAt > Date.now()) return Promise.resolve(hit.value)

  return new Promise((resolve) => {
    const list = flowPending.get(code) || []
    list.push(resolve)
    flowPending.set(code, list)
    if (flowTimer == null) {
      flowTimer = window.setTimeout(flushFlowQueue, 40)
    }
  })
}

async function flushFlowQueue() {
  flowTimer = null
  const entries = [...flowPending.entries()]
  flowPending.clear()
  if (!entries.length) return

  const codes = entries.map(([c]) => c)
  const chunks: string[][] = []
  for (let i = 0; i < codes.length; i += 50) {
    chunks.push(codes.slice(i, i + 50))
  }

  const merged: Record<string, FlowStock> = {}
  await Promise.allSettled(
    chunks.map(async (chunk) => {
      try {
        const res = await api.stockFlow(chunk)
        Object.assign(merged, res || {})
      } catch {
        /* 保持 null */
      }
    }),
  )

  const exp = Date.now() + 15000
  for (const [code, resolvers] of entries) {
    const val = merged[code] ?? null
    flowCache.set(code, { value: val, expiresAt: exp })
    for (const r of resolvers) r(val)
  }
}

const boardsInFlight = new Map<string, Promise<StockBoards | null>>()

export async function fetchBoardsCached(code: string): Promise<StockBoards | null> {
  if (!code) return null
  const hit = boardsCache.get(code)
  if (hit && hit.expiresAt > Date.now()) return hit.value
  const inflight = boardsInFlight.get(code)
  if (inflight) return inflight

  const p = api
    .stockBoards(code)
    .then((res) => {
      boardsCache.set(code, { value: res ?? null, expiresAt: Date.now() + 300_000 })
      return res ?? null
    })
    .catch(() => null)
    .finally(() => {
      boardsInFlight.delete(code)
    })
  boardsInFlight.set(code, p)
  return p
}
