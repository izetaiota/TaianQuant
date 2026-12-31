// AI 页图表纯计算
import type { OrUsageDay, AiInfraPoint } from './api'

export function fmtT(t: number): string {
  if (t >= 1e12) return (t / 1e12).toFixed(1) + 'T'
  if (t >= 1e9) return (t / 1e9).toFixed(1) + 'B'
  if (t >= 1e6) return (t / 1e6).toFixed(1) + 'M'
  return String(t)
}

const PALETTE = [
  '#4e79a7', '#f28e2b', '#e15759', '#76b7b2', '#59a14f',
  '#edc948', '#b07aa1', '#ff9da7', '#9c755f', '#bab0ac',
  '#86bcb6', '#d4a6c8', '#f1ce63', '#a0cbe8', '#e377c2',
  '#7f7f7f', '#00bcd4', '#ff5722', '#8bc34a',
]

const KNOWN_COLORS: Record<string, string> = {
  腾讯: '#4e79a7', 小米: '#f28e2b', DeepSeek: '#e15759', Anthropic: '#76b7b2',
  Google: '#59a14f', OpenAI: '#edc948', 智谱GLM: '#b07aa1', 月之暗面: '#ff9da7',
  MiniMax: '#9c755f', 阶跃星辰: '#bab0ac', NVIDIA: '#86bcb6', Mistral: '#d4a6c8',
  Meta: '#f1ce63', xAI: '#a0cbe8', Cohere: '#e377c2', 通义千问: '#7f7f7f',
  Poolside: '#00bcd4', inclusionai: '#ff5722', 'nex-agi': '#8bc34a',
  其他: '#64748b', '🇨🇳中国': '#ef4444', '🇺🇸美国': '#3b82f6', '🌍其他': '#64748b',
}

/** 名字→颜色: 已知用固定色, 未知按名字哈希从调色板稳定取色 */
export function vendorColor(name: string): string {
  const known = KNOWN_COLORS[name]
  if (known) return known
  let h = 0
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) | 0
  return PALETTE[Math.abs(h) % PALETTE.length]
}

export const RANGE_DAYS: Record<'7d' | '14d' | '30d' | '60d' | '180d' | '1y', number> = {
  '7d': 7, '14d': 14, '30d': 30, '60d': 60, '180d': 180, '1y': 365,
}

/** 按 7 天桶聚合为周数据 */
export function aggregateWeekly(days: OrUsageDay[]): OrUsageDay[] {
  const out: OrUsageDay[] = []
  let bucket: OrUsageDay | null = null
  let weekStart = 0
  for (const d of days) {
    const t = Date.parse(`${d.date}T00:00:00Z`)
    if (!bucket || t - weekStart >= 7 * 86400000) {
      if (bucket) out.push(bucket)
      weekStart = t
      bucket = { date: d.date, total: 0, providers: [], countries: [] }
    }
    bucket.date = d.date
    bucket.total += d.total
    for (const key of ['providers', 'countries'] as const) {
      const target = bucket[key]
      for (const p of d[key]) {
        const ex = target.find((x) => x.name === p.name)
        if (ex) { ex.tokens += p.tokens; ex.pct = p.pct }
        else target.push({ date: d.date, name: p.name, tokens: p.tokens, pct: p.pct })
      }
    }
  }
  if (bucket) out.push(bucket)
  return out
}

const TOP_N = 15

/** Catmull-Rom 平滑路径 */
function smoothPath(pts: { x: number; y: number }[]): string {
  if (pts.length < 2) return ''
  const fmt = (n: number) => n.toFixed(1)
  let d = `M${fmt(pts[0].x)},${fmt(pts[0].y)}`
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(pts.length - 1, i + 2)]
    const t = 0.3
    d += `C${fmt(p1.x + (p2.x - p0.x) * t)},${fmt(p1.y + (p2.y - p0.y) * t)} ${fmt(p2.x - (p3.x - p1.x) * t)},${fmt(p2.y - (p3.y - p1.y) * t)} ${fmt(p2.x)},${fmt(p2.y)}`
  }
  return d
}

export interface OrStackedDay { date: string; total: number; m: Record<string, number>; other: number }
export interface OrChart {
  W: number; H: number; PL: number; PR: number; PT: number; PB: number
  areas: { name: string; d: string }[]
  yTicks: { v: number; y: number }[]
  xLabels: { label: string; x: number }[]
  last: number; chg: number; chgPct: number; dailyRate: number; avg7: number; avg: number
  dayCount: number; stacked: OrStackedDay[]; ord: string[]
  X: (i: number) => number; Y: (v: number) => number
}

export function computeOrChart(
  allDays: OrUsageDay[],
  days: OrUsageDay[],
  mode: 'vendor' | 'country',
  size: { w: number; h: number },
): OrChart | null {
  if (!days || days.length < 2) return null
  const { w: W, h: H } = size
  if (!W || !H || W < 100 || H < 50) return null
  const ch = H - 36, PL = 50, PR = 18, PT = 8, PB = 34
  const iw = W - PL - PR, ih = ch - PT - PB
  if (iw < 40 || ih < 20) return null
  const n = days.length
  const source = mode === 'country' ? 'countries' : 'providers'

  const cum: Record<string, number> = {}
  for (const d of allDays) for (const p of d[source]) cum[p.name] = (cum[p.name] || 0) + p.tokens
  let topNames = Object.keys(cum).filter((v) => v !== '其他').sort((a, b) => cum[b] - cum[a])
  topNames = topNames.filter((v) => v !== 'openrouter')

  const keep = mode === 'vendor' ? topNames.slice(0, TOP_N) : topNames
  const keepSet = new Set(keep)
  const stacked = days.map((d) => {
    const m: Record<string, number> = {}
    let other = 0
    for (const p of d[source]) if (keepSet.has(p.name)) m[p.name] = p.tokens; else other += p.tokens
    return { date: d.date, total: d.total, m, other }
  })

  const allVals = stacked.flatMap((s) => [s.total, ...Object.values(s.m), s.other])
  let lo = Math.min(...allVals) * 0.92, hi = Math.max(...allVals) * 1.08
  if (hi - lo < 1) { hi = lo + 1 || 1; lo = 0 }
  const X = (i: number) => PL + (i / Math.max(n - 1, 1)) * iw
  const Y = (v: number) => PT + ih - ((v - lo) / (hi - lo)) * ih
  const ord = [...keep, '其他']

  const areas = ord.map((v) => {
    const top: { x: number; y: number }[] = [], bot: { x: number; y: number }[] = []
    for (let i = 0; i < n; i++) {
      const s = stacked[i]
      let b = 0
      for (const o of ord) { if (o === v) break; b += o === '其他' ? s.other : (s.m[o] || 0) }
      const val = v === '其他' ? s.other : (s.m[v] || 0)
      top.push({ x: X(i), y: Y(b + val) })
      bot.push({ x: X(i), y: Y(b) })
    }
    return { name: v, d: smoothPath(top) + smoothPath([...bot].reverse()).replace(/^M/, 'L') + 'Z' }
  })

  const yTicks: { v: number; y: number }[] = []
  for (let i = 0; i <= 4; i++) yTicks.push({ v: lo + ((hi - lo) / 4) * i, y: Y(lo + ((hi - lo) / 4) * i) })
  const xStep = Math.max(1, Math.floor(n / 8))
  const xLabels: { label: string; x: number }[] = []
  const span = n > 1 ? (new Date(days[n - 1].date).getTime() - new Date(days[0].date).getTime()) / 86400000 : 0
  const fmt = span > 200 ? (d: string) => d.slice(0, 7) : (d: string) => d.slice(5)
  for (let i = 0; i < n; i += xStep) xLabels.push({ label: fmt(days[i].date), x: X(i) })
  const lastX = X(n - 1)
  if (!xLabels.length || xLabels[xLabels.length - 1].x < lastX - 20) xLabels.push({ label: fmt(days[n - 1].date), x: lastX })
  const last = stacked[n - 1].total, first = stacked[0].total, chg = last - first
  const chgPct = first ? ((last / first) - 1) * 100 : 0
  const dayCount = n - 1
  const dailyRate = dayCount > 0 && first ? ((last / first) ** (1 / dayCount) - 1) * 100 : 0
  const avg7 = stacked.slice(-7).reduce((s, d) => s + d.total, 0) / Math.min(7, n)
  const avg = stacked.reduce((s, d) => s + d.total, 0) / n
  return { W, H, PL, PR, PT, PB, areas, yTicks, xLabels, last, chg, chgPct, dailyRate, avg7, avg, dayCount, stacked, ord, X, Y }
}

// ── AI 基础设施剪刀差图 ──
export type SeriesKey = 'capexB' | 'grid' | 'costPerM' | 'pricePerM' | 'roiPct'

/** 折线 path(实/虚分段由 actual 决定 — 返回两段 + 连接段) */
export function seriesPath(
  points: AiInfraPoint[],
  key: SeriesKey,
  X: (i: number) => number,
  Y: (v: number) => number,
): { actual: string; forecast: string; bridge: string } {
  let actual = '', forecast = ''
  let cur = '', curActual: boolean | null = null
  let started = false
  let lastActualSeg = '', firstForecastSeg = ''
  let sawActual = false, sawForecast = false
  const flush = () => { if (!cur) return; if (curActual) actual += cur; else forecast += cur }
  for (let i = 0; i < points.length; i++) {
    const v = points[i][key]
    if (v == null || !Number.isFinite(v)) { flush(); cur = ''; curActual = null; started = false; continue }
    const a = points[i].actual
    if (curActual !== a) { flush(); cur = ''; curActual = a; started = false }
    const cmd = started ? 'L' : 'M'
    cur += `${cmd}${X(i).toFixed(1)},${Y(v).toFixed(1)}`
    if (a) { lastActualSeg = `${cmd}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; sawActual = true }
    else if (!sawForecast) { firstForecastSeg = `${cmd}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; sawForecast = true }
    started = true
  }
  flush()
  const bridge = sawActual && sawForecast && lastActualSeg.startsWith('L')
    ? `M${lastActualSeg.slice(1)} L${firstForecastSeg.slice(1)}`
    : ''
  return { actual, forecast, bridge }
}
