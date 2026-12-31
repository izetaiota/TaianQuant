<template>
  <CockpitPanel title="同业对比" icon="ri-git-merge-line" accent="#a78bfa" body-class="fin-body">
    <template #right>
      <TabBar :tabs="MODE_TABS" :active="mode" accent="violet" @change="(k) => (mode = k as Mode)" />
    </template>
    <AsyncContent :loading="loading" :error="error" :empty="!peer || !main" empty-message="未找到该公司行业信息" @retry="retry">
      <div v-if="peer && main" class="fp">
        <div class="fp-hd">
          <span class="fp-ind">{{ peer.industry }}</span>
          <span class="fp-cnt">共 {{ peer.count }} 家</span>
          <span v-if="!peer.inBoard" class="fp-note">(未入榜,仅对比均值)</span>
        </div>

        <!-- 表格 -->
        <div v-if="mode === 'table'" class="fp-table">
          <div class="fp-th">
            <span class="fp-c1">指标</span>
            <span class="fp-c2">{{ shortName }}</span>
            <span class="fp-c3">行业均值</span>
            <span class="fp-c4">排名</span>
          </div>
          <div class="fp-rows">
            <div v-for="(m, i) in peer.metrics" :key="m.label" class="fp-row">
              <div class="fp-row-top">
                <span class="fp-c1">{{ m.label }}</span>
                <span class="fp-c2 strong" :class="m.colorCls">{{ m.companyStr }}</span>
                <span class="fp-c3">{{ m.peerStr }}</span>
                <span class="fp-c4">{{ m.rankStr }}</span>
              </div>
              <div v-if="i < peer.metrics.length - 1" class="fp-cmp">
                <span class="fp-cmp-v" :class="m.barVal >= m.barAvg ? 'up-bg' : 'down-bg'" :style="{ width: barW(m.barVal, m.barAvg) }" />
                <span class="fp-cmp-a" :style="{ width: barW(m.barAvg, m.barVal) }" />
              </div>
            </div>
          </div>
        </div>

        <!-- 雷达 -->
        <div v-else ref="boxRef" class="fp-radar">
          <svg :width="size.w" :height="plotH" class="fp-svg">
            <polygon v-for="(ring, li) in grids" :key="li" :points="ring" fill="none" stroke="#1e293b" stroke-width="1" />
            <line v-for="(ax, i) in axisLines" :key="'a' + i" :x1="CX" :y1="CY" :x2="ax.x" :y2="ax.y" stroke="#1e293b" stroke-width="1" />
            <polygon :points="peerPoly" fill="#fbbf24" fill-opacity="0.08" stroke="#fbbf24" stroke-width="1" stroke-dasharray="3 2" />
            <polygon :points="companyPoly" fill="#a78bfa" fill-opacity="0.15" stroke="#a78bfa" stroke-width="1.5" />
            <g v-for="(a, i) in radarAxes" :key="'l' + i">
              <text :x="labelPt(i).x" :y="labelPt(i).y" font-size="10" fill="#94a3b8" text-anchor="middle">{{ a.label }}</text>
              <text :x="labelPt(i).x" :y="labelPt(i).y + 11" font-size="9" fill="#a78bfa" text-anchor="middle">{{ a.companyStr }}</text>
              <text v-if="a.peerStr !== '—'" :x="labelPt(i).x" :y="labelPt(i).y + 21" font-size="9" fill="#fbbf24" text-anchor="middle">{{ a.peerStr }}</text>
            </g>
          </svg>
          <div class="fp-legend">
            <span><i class="vio" />{{ shortName }}</span>
            <span><i class="amb" />行业均值</span>
          </div>
        </div>
      </div>
    </AsyncContent>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import AsyncContent from '../components/AsyncContent.vue'
import TabBar from '../components/TabBar.vue'
import { useElementSize } from '../composables/useElementSize'
import { useFinBoard, useFinMain, finState } from '../store/finContext'
import { fmtYi, fmtPct } from '../lib/format'
import { normalizeStockCode } from '../lib/code'
import type { FinBoardStock } from '../lib/api'

type Mode = 'table' | 'radar'
const MODE_TABS = [
  { key: 'radar', label: '雷达' },
  { key: 'table', label: '表格' },
]
const mode = ref<Mode>('radar')

const { board, error: boardErr, loading: boardLoading, retry: retryBoard } = useFinBoard()
const { main, error: mainErr, loading: mainLoading, retry: retryMain } = useFinMain()
const loading = computed(() => boardLoading.value || mainLoading.value)
const error = computed(() => boardErr.value || mainErr.value)
const retry = () => { retryBoard(); retryMain() }

const shortName = computed(() => {
  const n = main.value?.name || finState.company.name
  return n.length > 6 ? n.slice(0, 6) : n
})

type MKey = 'np' | 'py' | 'ry' | 'roe' | 'eps'
const METRICS: { key: MKey; label: string; field: keyof FinBoardStock }[] = [
  { key: 'np', label: '净利', field: 'netProfit' },
  { key: 'py', label: '净利增速', field: 'profitYoY' },
  { key: 'ry', label: '营收增速', field: 'revenueYoY' },
  { key: 'roe', label: 'ROE', field: 'roe' },
  { key: 'eps', label: 'EPS', field: 'eps' },
]

const peer = computed(() => {
  const m = main.value
  const b = board.value
  if (!m || !b || !m.reports.length) return null
  const industry = m.industry
  if (!industry) return null
  const code6 = normalizeStockCode(finState.company.code)
  const peers = b.stocks.filter((s) => s.industry === industry)
  if (!peers.length) return null
  const inBoard = peers.some((s) => s.code === code6)
  const count = peers.length
  const r0 = m.reports[0]
  const companyVals: Record<MKey, number> = {
    np: r0.netProfit, py: r0.profitYoY, ry: r0.revenueYoY, roe: r0.roe, eps: r0.eps,
  }
  const metrics = METRICS.map((def) => {
    const vals = peers.map((s) => s[def.field] as number).filter((v) => Number.isFinite(v))
    const peerAvg = vals.length ? vals.reduce((a, v) => a + v, 0) / vals.length : null
    const cv = companyVals[def.key]
    const rank = 1 + vals.filter((v) => v > cv).length
    let companyStr = '', peerStr = '', colorCls: string | undefined
    if (def.key === 'np') { companyStr = fmtYi(cv); peerStr = peerAvg == null ? '—' : fmtYi(peerAvg) }
    else if (def.key === 'py' || def.key === 'ry') { companyStr = fmtPct(cv, 1); peerStr = peerAvg == null ? '—' : fmtPct(peerAvg, 1); colorCls = cv > 0 ? 'up' : cv < 0 ? 'down' : '' }
    else if (def.key === 'roe') { companyStr = `${cv.toFixed(1)}%`; peerStr = peerAvg == null ? '—' : `${peerAvg.toFixed(1)}%` }
    else { companyStr = cv.toFixed(2); peerStr = peerAvg == null ? '—' : peerAvg.toFixed(2) }
    const axisMax = Math.max(Math.abs(cv), Math.abs(peerAvg ?? 0)) * 1.1 || 1
    return {
      key: def.key, label: def.label, companyVal: cv, peerAvg,
      rank, rankStr: `${rank}/${count}`, companyStr, peerStr, colorCls,
      barVal: Math.abs(cv), barAvg: Math.abs(peerAvg ?? 0),
      radarC: Math.min(1, Math.abs(cv) / axisMax), radarP: Math.min(1, Math.abs(peerAvg ?? 0) / axisMax),
    }
  })
  return { industry, count, inBoard, metrics }
})

const barW = (a: number, b: number) => `${Math.max((a / Math.max(a, b, 1)) * 100, 2)}%`

// ── 雷达几何 ──
const { boxRef, size } = useElementSize()
const legendH = 20
const plotH = computed(() => Math.max(size.h - legendH, 80))
const CX = computed(() => size.w / 2)
const padding = 28
const CY = computed(() => (plotH.value - padding) / 2 + padding * 0.6)
const R = computed(() => Math.max(Math.min(CX.value - padding, CY.value - padding, (plotH.value - padding * 2) / 2) * 0.85, 10))
const radarAxes = computed(() => peer.value?.metrics ?? [])
const nAx = computed(() => radarAxes.value.length)
const angle = (i: number) => (Math.PI * 2 * i) / nAx.value - Math.PI / 2
const pt = (i: number, r: number) => ({ x: CX.value + r * Math.cos(angle(i)), y: CY.value + r * Math.sin(angle(i)) })
const grids = computed(() => Array.from({ length: 5 }, (_, li) => {
  const r = ((li + 1) / 5) * R.value
  return radarAxes.value.map((_, i) => { const p = pt(i, r); return `${p.x.toFixed(1)},${p.y.toFixed(1)}` }).join(' ')
}))
const axisLines = computed(() => radarAxes.value.map((_, i) => pt(i, R.value)))
const companyPoly = computed(() => radarAxes.value.map((a, i) => { const p = pt(i, a.radarC * R.value); return `${p.x.toFixed(1)},${p.y.toFixed(1)}` }).join(' '))
const peerPoly = computed(() => radarAxes.value.map((a, i) => { const p = pt(i, a.radarP * R.value); return `${p.x.toFixed(1)},${p.y.toFixed(1)}` }).join(' '))
const labelPt = (i: number) => pt(i, R.value + 30)
</script>

<style scoped>
:deep(.fin-body) { padding: 0; }
.fp { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.fp-hd { display: flex; flex-shrink: 0; align-items: center; gap: 8px; border-bottom: 1px solid rgba(30, 41, 59, 0.6); padding: 4px 8px; }
.fp-ind { font-size: 11px; font-weight: 600; color: #c4b5fd; }
.fp-cnt { font-size: 9px; color: #64748b; }
.fp-note { font-size: 8px; color: rgba(251, 191, 36, 0.7); }
.fp-table { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.fp-th { display: flex; align-items: center; gap: 8px; border-bottom: 1px solid rgba(30, 41, 59, 0.6); padding: 2px 8px; font-size: 9px; color: #64748b; }
.fp-c1 { width: 48px; flex-shrink: 0; }
.fp-c2 { min-width: 0; flex: 1; text-align: right; }
.fp-c3 { width: 52px; flex-shrink: 0; text-align: right; }
.fp-c4 { width: 36px; flex-shrink: 0; text-align: right; }
.fp-rows { min-height: 0; flex: 1; overflow-y: auto; }
.fp-row { display: flex; flex-direction: column; border-bottom: 1px solid rgba(30, 41, 59, 0.6); padding: 4px 8px; }
.fp-row:hover { background: rgba(30, 41, 59, 0.4); }
.fp-row-top { display: flex; align-items: center; gap: 8px; font-variant-numeric: tabular-nums; }
.fp-row-top .fp-c1 { font-size: 10px; color: #94a3b8; }
.fp-row-top .fp-c2 { font-size: 11px; }
.fp-row-top .fp-c2.strong { font-weight: 600; color: #e2e8f0; }
.fp-row-top .fp-c3 { font-size: 10px; color: #64748b; }
.fp-row-top .fp-c4 { font-size: 9px; color: #94a3b8; }
.fp-cmp { display: flex; height: 3px; width: 100%; gap: 1px; margin-top: 2px; }
.fp-cmp-v { height: 100%; } .fp-cmp-v.up-bg { background: rgba(251, 113, 133, 0.7); } .fp-cmp-v.down-bg { background: rgba(52, 211, 153, 0.7); }
.fp-cmp-a { height: 100%; border-radius: 0 2px 2px 0; background: rgba(245, 158, 11, 0.2); }
.fp-radar { display: flex; height: 100%; min-height: 0; flex-direction: column; align-items: center; justify-content: center; }
.fp-svg { display: block; }
.fp-legend { display: flex; align-items: center; gap: 16px; font-size: 10px; }
.fp-legend span { display: flex; align-items: center; gap: 4px; color: #94a3b8; }
.fp-legend i { display: inline-block; height: 8px; width: 12px; border-radius: 2px; }
.fp-legend i.vio { background: rgba(167, 139, 250, 0.4); }
.fp-legend i.amb { border: 1px solid rgba(251, 191, 36, 0.5); background: rgba(251, 191, 36, 0.1); }
.up { color: #f87171; } .down { color: #4ade80; }
</style>
