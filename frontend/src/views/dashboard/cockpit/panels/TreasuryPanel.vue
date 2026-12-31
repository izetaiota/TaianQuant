<template>
  <CockpitPanel title="美债国债市场" icon="ri-bank-line" accent="#a78bfa" body-class="tr-body">
    <template #right><span class="cp-hint">CNBC · 60s</span></template>
    <div class="tr-wrap">
      <!-- 利差指标 -->
      <div class="tr-cards">
        <div class="tr-card">
          <div class="tr-card-label">10Y 收益率</div>
          <div class="tr-card-val violet">{{ y10.toFixed(3) }}%</div>
        </div>
        <div class="tr-card">
          <div class="tr-card-label">2s10s 利差</div>
          <div class="tr-card-val" :class="cls(spread2s10s)">{{ bp(spread2s10s) }}</div>
        </div>
        <div class="tr-card">
          <div class="tr-card-label">3M-10Y {{ spread3m10y < 0 ? '(倒挂)' : '' }}</div>
          <div class="tr-card-val" :class="cls(spread3m10y)">{{ bp(spread3m10y) }}</div>
        </div>
      </div>

      <!-- 图例 -->
      <div v-if="highlights.length" class="tr-legend">
        <span v-for="h in highlights" :key="h.date" class="tr-leg">
          <i :style="{ background: h.color }"></i>{{ h.date.slice(0, 4) }}
        </span>
        <span class="tr-leg"><i style="background:#c4b5fd"></i>当前</span>
        <span class="tr-leg-note">历年{{ Number(currentMonth) }}月曲线 · 财政部存档</span>
      </div>

      <!-- 曲线 -->
      <div class="tr-chart">
        <svg v-if="tenors.length >= 3" :viewBox="`0 0 ${W} ${H}`" preserveAspectRatio="none" class="tr-svg">
          <g v-for="f in [0.25, 0.5, 0.75]" :key="f">
            <line :x1="34" :y1="gridY(f)" :x2="W - 12" :y2="gridY(f)" stroke="#1e293b" stroke-width="1" />
            <text :x="4" :y="gridY(f) + 3" font-size="9" fill="#64748b">{{ gridVal(f).toFixed(2) }}</text>
          </g>
          <!-- 历史同期底色曲线（未高亮年份） -->
          <polyline v-for="c in backgrounds" :key="c.date" :points="linePts(c.ys)" fill="none"
            stroke="#475569" stroke-opacity="0.3" stroke-width="1" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
          <!-- 高亮年份曲线 -->
          <polyline v-for="h in highlights" :key="h.date" :points="linePts(h.ys)" fill="none"
            :stroke="h.color" stroke-opacity="0.85" stroke-width="1.5" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
          <polyline :points="curPts" fill="none" stroke="#c4b5fd" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
          <g v-for="(t, i) in tenors" :key="t.symbol">
            <circle :cx="X(i)" :cy="Y(t.yield)" :r="t.symbol === 'US10Y' ? 4 : 2.5"
              fill="#051b32" :stroke="t.symbol === 'US10Y' ? '#c4b5fd' : '#a78bfa'" stroke-width="1.5" />
            <text :x="X(i)" :y="H - 6" font-size="9" fill="#94a3b8" text-anchor="middle">{{ t.label }}</text>
          </g>
        </svg>
        <div v-else class="tr-empty">收益率曲线加载中…</div>
      </div>

      <!-- 期限列表 -->
      <div class="tr-tenors">
        <span v-for="t in tenors" :key="t.symbol" class="tr-tenor">
          <span class="tr-tenor-l">{{ t.label }}</span>
          <span class="tr-tenor-y">{{ t.yield.toFixed(3) }}</span>
          <span :class="cls(t.change)">{{ t.change > 0 ? '+' : '' }}{{ t.change.toFixed(1) }}</span>
        </span>
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import { usePolling } from '../composables/usePolling'
import { api, type Treasury, type TreasuryHistPoint } from '../lib/api'
import { POLL } from '../lib/intervals'

const ORDER = ['US3M', 'US6M', 'US1Y', 'US2Y', 'US3Y', 'US5Y', 'US7Y', 'US10Y', 'US20Y', 'US30Y']
// 关键利率周期高亮：2001互联网泡沫 / 2006加息顶点 / 2011扭曲操作 / 2016低利率 / 2021零利率 / 2023倒挂峰值 / 近两年
const HIGHLIGHT_COLORS: Record<string, string> = {
  '2001': '#f472b6', '2006': '#fb923c', '2011': '#fbbf24', '2016': '#a3e635',
  '2021': '#34d399', '2023': '#22d3ee', '2025': '#818cf8', '2026': '#fb7185',
}

const { data: live } = usePolling<Treasury[]>(() => api.treasuries(), POLL.TREASURY_LIVE)
const { data: hist } = usePolling<TreasuryHistPoint[]>(() => api.treasuryHistory(), POLL.TREASURY)

const tenors = computed<Treasury[]>(() =>
  (live.value ? ORDER.map((s) => live.value!.find((d) => d.symbol === s)).filter(Boolean) as Treasury[] : []))

const currentMonth = String(new Date().getMonth() + 1).padStart(2, '0')

// 历史同期月度曲线（只取与当前月份相同的历史月份，且期限齐整）
const histCurves = computed(() =>
  (hist.value || [])
    .filter((h) => h.date.slice(5, 7) === currentMonth)
    .map((h) => ({ date: h.date, ys: ORDER.map((s) => h.yields[s]).filter((v) => Number.isFinite(v) && v > 0) }))
    .filter((c) => c.ys.length === ORDER.length))

const highlights = computed(() =>
  histCurves.value
    .map((c) => ({ ...c, color: HIGHLIGHT_COLORS[c.date.slice(0, 4)] }))
    .filter((c) => !!c.color) as ({ date: string; ys: number[]; color: string })[])
const backgrounds = computed(() => histCurves.value.filter((c) => !HIGHLIGHT_COLORS[c.date.slice(0, 4)]))

const W = 300, H = 150
const yieldOf = (sym: string) => tenors.value.find((t) => t.symbol === sym)?.yield ?? 0
const y10 = computed(() => yieldOf('US10Y'))
const spread2s10s = computed(() => (y10.value - yieldOf('US2Y')) * 100)
const spread3m10y = computed(() => (y10.value - yieldOf('US3M')) * 100)

const allYs = computed(() => [...tenors.value.map((t) => t.yield), ...histCurves.value.flatMap((c) => c.ys)])
const minV = computed(() => (allYs.value.length ? Math.min(...allYs.value) : 0) - 0.06)
const maxV = computed(() => (allYs.value.length ? Math.max(...allYs.value) : 5) + 0.06)

const X = (i: number) => 34 + (i / Math.max(1, tenors.value.length - 1)) * (W - 46)
const Y = (v: number) => 10 + (1 - (v - minV.value) / (maxV.value - minV.value)) * (H - 30)
const gridY = (f: number) => Y(maxV.value - f * (maxV.value - minV.value))
const gridVal = (f: number) => maxV.value - f * (maxV.value - minV.value)
const linePts = (ys: number[]) => ys.map((v, i) => `${X(i)},${Y(v)}`).join(' ')
const curPts = computed(() => tenors.value.map((t, i) => `${X(i)},${Y(t.yield)}`).join(' '))

const cls = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : '')
const bp = (v: number) => (v > 0 ? '+' : '') + v.toFixed(1) + 'bp'
</script>

<style scoped>
.cp-hint { font-size: 10px; color: #64748b; }
:deep(.tr-body) { padding: 10px; }
.tr-wrap { display: flex; flex-direction: column; height: 100%; }
.tr-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 8px; }
.tr-card { border: 1px solid rgba(51, 65, 85, 0.3); background: rgba(30, 41, 59, 0.2); border-radius: 4px; padding: 4px 8px; }
.tr-card-label { font-size: 10px; color: #64748b; }
.tr-card-val { font-size: 14px; font-weight: 600; font-variant-numeric: tabular-nums; }
.tr-card-val.violet { color: #c4b5fd; }
.tr-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 8px; color: #64748b; margin-bottom: 2px; }
.tr-leg { display: flex; align-items: center; gap: 3px; }
.tr-leg i { display: inline-block; width: 10px; height: 2px; border-radius: 1px; }
.tr-leg-note { margin-left: auto; color: #475569; }
.tr-chart { flex: 1; min-height: 110px; }
.tr-empty { display: flex; height: 100%; align-items: center; justify-content: center; font-size: 11px; color: #475569; }
.tr-svg { width: 100%; height: 100%; display: block; }
.tr-tenors { display: flex; flex-wrap: wrap; gap: 4px 14px; border-top: 1px solid rgba(51, 65, 85, 0.3); padding-top: 8px; margin-top: 6px; }
.tr-tenor { font-size: 10px; font-variant-numeric: tabular-nums; }
.tr-tenor-l { color: #64748b; }
.tr-tenor-y { color: #cbd5e1; margin: 0 3px; }
.up { color: #f87171; } .down { color: #4ade80; }
</style>
