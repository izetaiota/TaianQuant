// 统一报价中心（MarketHub）
// 全站所有面板显示用的价格/涨跌幅唯一来源：面板经 useQuote/useQuotes 订阅代码，
// 中心以单一 5s 轮询循环批量拉取并分发同一快照——同一只股票在所有面板永远同帧。
import { reactive, computed, onMounted, onBeforeUnmount, type ComputedRef } from 'vue'
import { api } from '../lib/api'
import { num } from '../lib/format'

export interface HubQuote {
  name?: string
  price: number
  pct: number
  amount?: number // 万元
  turnover?: number
  updated: number
}

export const POLL_MS = 5000

const entries = reactive(new Map<string, HubQuote>())
const refCounts = new Map<string, number>()
let timer: number | null = null
let flushTimer: number | null = null
let lastFlush = 0

// 期货/加密（新浪 nf_/hf_ + 币安 BTCUSDT）走 /futures，其余股票/指数走 /quotes
const isFuturesCode = (c: string) => /^(nf_|hf_)/.test(c) || c === 'BTCUSDT'

function apply(rs: Record<string, { name?: string; price?: number; pct?: number; amount?: number; turnover?: number }>) {
  const now = Date.now()
  for (const [code, q] of Object.entries(rs || {})) {
    const next: HubQuote = {
      name: typeof q.name === 'string' ? q.name : undefined,
      price: num(q.price),
      pct: num(q.pct),
      amount: q.amount != null ? num(q.amount) : undefined,
      turnover: q.turnover != null ? num(q.turnover) : undefined,
      updated: now,
    }
    const old = entries.get(code)
    if (!old || old.price !== next.price || old.pct !== next.pct || old.amount !== next.amount || old.turnover !== next.turnover) {
      entries.set(code, next)
    }
  }
}

async function tick() {
  if (!refCounts.size) return
  const codes = [...refCounts.keys()]
  const stocks = codes.filter((c) => !isFuturesCode(c))
  const futures = codes.filter(isFuturesCode)
  const jobs: Promise<Record<string, unknown>>[] = []
  if (stocks.length) jobs.push(api.quotes(stocks) as Promise<Record<string, unknown>>)
  if (futures.length) jobs.push(api.futuresBatch(futures) as Promise<Record<string, unknown>>)
  const rs = await Promise.allSettled(jobs)
  for (const r of rs) {
    if (r.status === 'fulfilled') apply(r.value as Record<string, { name?: string; price?: number; pct?: number; amount?: number; turnover?: number }>)
  }
}

function onVisibility() {
  if (!document.hidden) tick()
}

function ensureLoop() {
  if (timer != null) return
  timer = window.setInterval(() => {
    if (!document.hidden) tick()
  }, POLL_MS)
  document.addEventListener('visibilitychange', onVisibility)
}

function maybeStopLoop() {
  if (refCounts.size === 0 && timer != null) {
    window.clearInterval(timer)
    timer = null
    document.removeEventListener('visibilitychange', onVisibility)
  }
}

/** 新代码注册后防抖立即补拉（节流 ≥2s，防滚动订阅风暴直冲上游） */
function scheduleFlush() {
  if (flushTimer != null || document.hidden) return
  const wait = Math.max(250, 2000 - (Date.now() - lastFlush))
  flushTimer = window.setTimeout(() => {
    flushTimer = null
    lastFlush = Date.now()
    tick()
  }, wait)
}

function acquire(codes: string[]) {
  for (const c of codes) refCounts.set(c, (refCounts.get(c) || 0) + 1)
  ensureLoop()
  scheduleFlush()
}

function release(codes: string[]) {
  for (const c of codes) {
    const n = (refCounts.get(c) || 1) - 1
    if (n <= 0) {
      refCounts.delete(c)
      entries.delete(c)
    } else {
      refCounts.set(c, n)
    }
  }
  maybeStopLoop()
}

/** 订阅单个代码的实时报价 */
export function useQuote(code: string): ComputedRef<HubQuote | null> {
  onMounted(() => code && acquire([code]))
  onBeforeUnmount(() => code && release([code]))
  return computed(() => (code ? entries.get(code) ?? null : null))
}

/** 订阅一批代码的实时报价表 */
export function useQuotes(getCodes: () => string[]): ComputedRef<Record<string, HubQuote>> {
  let held: string[] = []
  onMounted(() => {
    held = [...new Set(getCodes().filter(Boolean))]
    acquire(held)
  })
  onBeforeUnmount(() => release(held))
  return computed(() => {
    const out: Record<string, HubQuote> = {}
    for (const c of getCodes()) {
      const e = entries.get(c)
      if (e) out[c] = e
    }
    return out
  })
}
