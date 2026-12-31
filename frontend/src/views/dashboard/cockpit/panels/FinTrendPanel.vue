<template>
  <CockpitPanel title="公司趋势" icon="ri-line-chart-line" :accent="SERIES[0]" body-class="fin-body">
    <template #right>
      <TabBar :tabs="TABS" :active="tab" accent="cyan" @change="(k) => (tab = k as ChartTab)" />
    </template>
    <AsyncContent :loading="loading" :error="error" :empty="!!main && main.reports.length === 0" empty-message="暂无财报数据" @retry="retry">
      <div v-if="rows.length" class="ft">
        <div class="ft-legend">
          <span v-for="l in legend" :key="l.label" class="ft-leg"><i :style="{ background: l.color, borderColor: l.color }" :class="{ line: l.line, dash: l.dash }" />{{ l.label }}</span>
        </div>
        <div ref="boxRef" class="ft-box">
          <svg :width="W" :height="H" class="ft-svg" @mousemove="onMove" @mouseleave="hover = -1">
            <line v-for="(gy, i) in gridYs" :key="i" :x1="L" :y1="gy.y" :x2="W - R" :y2="gy.y" :stroke="GRID" stroke-width="1" />
            <text v-for="(gy, i) in gridYs" :key="'t' + i" :x="L - 3" :y="gy.y + 3" font-size="9" :fill="CROSSHAIR" text-anchor="end">{{ gy.label }}</text>
            <text v-for="(r, i) in rows" :key="'x' + r.date" v-show="i % 2 === 0" :x="cx(i)" :y="H - 4" font-size="9" :fill="AXIS" text-anchor="middle">{{ quarterLabel(r.date) }}</text>

            <!-- 业绩：营收/净利分组柱 -->
            <template v-if="tab === 'perf'">
              <line :x1="L" :y1="zeroY" :x2="W - R" :y2="zeroY" :stroke="ZERO" stroke-width="1.5" />
              <g v-for="(r, i) in rows" :key="'p' + r.date">
                <rect :x="cx(i) - bw - 1" :y="barY(r.revenue)" :width="bw" :height="barH(r.revenue)" :fill="SERIES[2]" opacity="0.7" />
                <rect :x="cx(i) + 1" :y="barY(r.netProfit)" :width="bw" :height="barH(r.netProfit)" :fill="r.netProfit >= 0 ? SERIES[1] : DOWN" opacity="0.85" />
              </g>
            </template>
            <!-- 质量：ROE/毛利率/净利率 折线 -->
            <template v-else-if="tab === 'quality'">
              <polyline :points="linePts('roe')" fill="none" :stroke="SERIES[0]" stroke-width="1.4" stroke-linejoin="round" />
              <polyline :points="linePts('grossMargin')" fill="none" :stroke="SERIES[4]" stroke-width="1.4" stroke-linejoin="round" />
              <polyline :points="linePts('netMargin')" fill="none" :stroke="SERIES[3]" stroke-width="1.4" stroke-dasharray="3 2" stroke-linejoin="round" />
            </template>
            <!-- 杠杆与回报：资产负债率柱 + ROIC/OCF 线 -->
            <template v-else>
              <g v-for="(r, i) in rows" :key="'d' + r.date">
                <rect :x="cx(i) - bw / 2" :y="pctY(r.debtRatio)" :width="bw" :height="H - B - pctY(r.debtRatio)" rx="1" :fill="SERIES[4]" opacity="0.55" />
              </g>
              <polyline :points="linePts('roic')" fill="none" :stroke="SERIES[0]" stroke-width="1.4" stroke-linejoin="round" />
              <polyline :points="ocfPts" fill="none" :stroke="SERIES[3]" stroke-width="1.2" stroke-dasharray="3 2" stroke-linejoin="round" />
            </template>

            <line :x1="L" :y1="H - B" :x2="W - R" :y2="H - B" :stroke="GRID" stroke-width="1" />
            <line v-if="hover >= 0" :x1="cx(hover)" :y1="T" :x2="cx(hover)" :y2="H - B" :stroke="AXIS" stroke-width="1" stroke-dasharray="3 3" />
          </svg>
          <div v-if="hoverRow" class="ft-tip">
            <div class="ft-tip-t">{{ quarterLabel(hoverRow.date) }}</div>
            <div class="ft-tip-b">
              <template v-if="tab === 'perf'"><span>营收 <b>{{ fmtYi(hoverRow.revenue) }}</b></span><span>净利 <b>{{ fmtYi(hoverRow.netProfit) }}</b></span></template>
              <template v-else-if="tab === 'quality'"><span>ROE <b>{{ hoverRow.roe.toFixed(1) }}%</b></span><span>毛利 <b>{{ hoverRow.grossMargin.toFixed(1) }}%</b></span><span>净利率 <b>{{ hoverRow.netMargin.toFixed(1) }}%</b></span></template>
              <template v-else><span>负债率 <b>{{ hoverRow.debtRatio.toFixed(1) }}%</b></span><span>ROIC <b>{{ hoverRow.roic.toFixed(1) }}%</b></span><span>OCF <b>{{ hoverRow.ocfPerShare.toFixed(2) }}</b></span></template>
            </div>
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
import { useFinMain } from '../store/finContext'
import { fmtYi } from '../lib/format'
import { quarterLabel } from '../lib/fin'
import { GRID, ZERO, AXIS, CROSSHAIR, SERIES, DOWN } from '../lib/colors'
import type { FinanceReport } from '../lib/api'

type ChartTab = 'perf' | 'quality' | 'leverage'
const TABS = [
  { key: 'perf', label: '业绩' },
  { key: 'quality', label: '质量' },
  { key: 'leverage', label: '杠杆与回报' },
]
const tab = ref<ChartTab>('perf')
const hover = ref(-1)
const { main, error, loading, retry } = useFinMain()
const { boxRef, size } = useElementSize()

const rows = computed<FinanceReport[]>(() => [...(main.value?.reports ?? [])].reverse().slice(-12))
const L = 34, R = 8, T = 8, B = 16
const W = computed(() => size.w || 300)
const H = computed(() => size.h || 200)
const n = computed(() => rows.value.length)
const slot = computed(() => (W.value - L - R) / Math.max(n.value, 1))
const bw = computed(() => slot.value * 0.28)
const cx = (i: number) => L + slot.value * (i + 0.5)

// 业绩：营收/净利柱，双向零轴
const maxAbs = computed(() => Math.max(...rows.value.flatMap((r) => [Math.abs(r.revenue), Math.abs(r.netProfit)]), 1))
const zeroY = computed(() => {
  const hasNeg = rows.value.some((r) => r.netProfit < 0)
  return hasNeg ? T + (H.value - T - B) * 0.62 : H.value - B
})
const barY = (v: number) => (v >= 0 ? zeroY.value - (v / maxAbs.value) * (zeroY.value - T) : zeroY.value)
const barH = (v: number) => {
  if (v >= 0) return (v / maxAbs.value) * (zeroY.value - T)
  return (Math.abs(v) / maxAbs.value) * (H.value - B - zeroY.value)
}

// 百分比类（quality/leverage）
const pctMax = computed(() => {
  if (tab.value === 'quality') return Math.max(...rows.value.flatMap((r) => [r.roe, r.grossMargin, r.netMargin]), 10)
  return Math.max(...rows.value.flatMap((r) => [r.debtRatio, r.roic]), 10)
})
const pctY = (v: number) => H.value - B - (v / pctMax.value) * (H.value - B - T)
const linePts = (key: 'roe' | 'grossMargin' | 'netMargin' | 'roic') =>
  rows.value.map((r, i) => `${cx(i)},${pctY(r[key])}`).join(' ')

// OCF 独立轴
const ocfRange = computed(() => {
  const vs = rows.value.map((r) => r.ocfPerShare)
  return { min: Math.min(...vs, 0), max: Math.max(...vs, 0.01) }
})
const ocfPts = computed(() => {
  const { min, max } = ocfRange.value
  const span = max - min || 1
  return rows.value.map((r, i) => `${cx(i)},${H.value - B - ((r.ocfPerShare - min) / span) * (H.value - B - T)}`).join(' ')
})

const gridYs = computed(() => {
  if (tab.value === 'perf') {
    return [0.25, 0.5, 0.75, 1].map((f) => ({ y: T + (zeroY.value - T) * (1 - f), label: `${((maxAbs.value * f) / 1e8).toFixed(0)}亿` }))
  }
  return [0.25, 0.5, 0.75, 1].map((f) => ({ y: H.value - B - (H.value - B - T) * f, label: `${(pctMax.value * f).toFixed(0)}%` }))
})

const legend = computed(() => {
  if (tab.value === 'perf') return [
    { label: '营收', color: SERIES[2], line: false, dash: false },
    { label: '净利', color: SERIES[1], line: false, dash: false },
  ]
  if (tab.value === 'quality') return [
    { label: 'ROE', color: SERIES[0], line: true, dash: false },
    { label: '毛利率', color: SERIES[4], line: true, dash: false },
    { label: '净利率', color: SERIES[3], line: true, dash: true },
  ]
  return [
    { label: '资产负债率', color: SERIES[4], line: false, dash: false },
    { label: 'ROIC', color: SERIES[0], line: true, dash: false },
    { label: '每股OCF', color: SERIES[3], line: true, dash: true },
  ]
})

const hoverRow = computed(() => (hover.value >= 0 && hover.value < n.value ? rows.value[hover.value] : null))
const onMove = (e: MouseEvent) => {
  const rect = (e.currentTarget as SVGElement).getBoundingClientRect()
  const x = e.clientX - rect.left
  hover.value = Math.max(0, Math.min(n.value - 1, Math.floor((x - L) / slot.value)))
}
</script>

<style scoped>
:deep(.fin-body) { padding: 4px; display: flex; flex-direction: column; }
.ft { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.ft-legend { display: flex; flex-shrink: 0; flex-wrap: wrap; align-items: center; gap: 4px 12px; padding: 0 2px 2px; font-size: 9px; color: #64748b; }
.ft-leg { display: flex; align-items: center; gap: 4px; }
.ft-leg i { display: inline-block; width: 12px; height: 7px; border-radius: 2px; }
.ft-leg i.line { height: 0; width: 16px; border-top: 2px solid; border-radius: 0; background: transparent !important; }
.ft-leg i.dash { border-top-style: dashed; }
.ft-box { position: relative; min-height: 0; flex: 1; }
.ft-svg { display: block; }
.ft-tip { pointer-events: none; position: absolute; left: 50%; top: 0; z-index: 10; transform: translateX(-50%); border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; background: rgba(5, 27, 50, 0.95); padding: 4px 8px; font-size: 9px; }
.ft-tip-t { font-weight: 600; color: #e2e8f0; }
.ft-tip-b { display: flex; gap: 8px; color: #94a3b8; font-variant-numeric: tabular-nums; }
.ft-tip-b b { color: #e2e8f0; }
</style>
