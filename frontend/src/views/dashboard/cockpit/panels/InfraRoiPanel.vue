<template>
  <CockpitPanel title="AI 基础设施资本出清与复合 ROI" icon="ri-pulse-line" accent="#fbbf24" body-class="ir-body">
    <div class="ir">
      <AsyncContent :loading="loading" :error="error" :empty="false" @retry="refresh">
        <div class="ir-legend">
          <span class="ir-leg"><i style="background:#38bdf8" />售价 <em>($/M)</em></span>
          <span class="ir-leg"><i style="background:#fb7185" />生产成本 <em>($/M)</em></span>
          <span class="ir-leg"><i style="background:#a78bfa" />AI专项ROI <em>(右轴%)</em></span>
          <span class="ir-leg"><i style="background:#fbbf24" />CapEx <em>($B, 归一)</em></span>
          <span class="ir-leg"><i style="background:#34d399" />电网 <em>(指数, 归一)</em></span>
          <span class="ir-note">历史 2022-2026 · 预测 2027-2035</span>
        </div>
        <div ref="boxRef" class="ir-box">
          <svg v-if="chart" ref="svgRef" :width="size.w" :height="size.h" class="ir-svg" @mouseleave="hover = null" @mousemove="onMove">
            <line v-for="t in chart.lTicks" :key="'l' + t" :x1="chart.PL" :y1="chart.lY(t)" :x2="size.w - chart.PR" :y2="chart.lY(t)" stroke="#1e293b" stroke-width="0.5" />
            <line v-for="t in chart.rTicks" :key="'r' + t" :x1="chart.PL" :y1="chart.rY(t)" :x2="size.w - chart.PR" :y2="chart.rY(t)" stroke="rgba(148,163,184,0.08)" stroke-width="0.5" stroke-dasharray="2 3" />
            <line :x1="chart.X(4.5)" :y1="chart.PT" :x2="chart.X(4.5)" :y2="size.h - chart.PB" stroke="rgba(251,191,36,0.35)" stroke-width="0.8" stroke-dasharray="4 3" />
            <text :x="chart.X(5)" :y="chart.PT + 7" fill="#fbbf24" font-size="8" font-family="monospace" opacity="0.7">预测→</text>
            <line v-if="hover != null" :x1="chart.X(hover)" :y1="chart.PT" :x2="chart.X(hover)" :y2="size.h - chart.PB" stroke="rgba(148,163,184,0.5)" stroke-width="0.8" />
            <!-- 预测虚线 -->
            <path :d="chart.costPath.forecast" fill="none" stroke="#fb7185" stroke-width="1.4" stroke-dasharray="4 3" opacity="0.8" />
            <path :d="chart.pricePath.forecast" fill="none" stroke="#38bdf8" stroke-width="1.4" stroke-dasharray="4 3" opacity="0.8" />
            <path :d="chart.roiPath.forecast" fill="none" stroke="#a78bfa" stroke-width="1.2" stroke-dasharray="4 3" opacity="0.8" />
            <path :d="chart.capexPath.forecast" fill="none" stroke="#fbbf24" stroke-width="1.1" stroke-dasharray="4 3" opacity="0.8" />
            <path :d="chart.gridPath.forecast" fill="none" stroke="#34d399" stroke-width="1.1" stroke-dasharray="4 3" opacity="0.8" />
            <!-- 历史实线 -->
            <path :d="chart.costPath.actual" fill="none" stroke="#fb7185" stroke-width="1.6" />
            <path :d="chart.pricePath.actual" fill="none" stroke="#38bdf8" stroke-width="1.6" />
            <path :d="chart.roiPath.actual" fill="none" stroke="#a78bfa" stroke-width="1.4" />
            <path :d="chart.capexPath.actual" fill="none" stroke="#fbbf24" stroke-width="1.3" />
            <path :d="chart.gridPath.actual" fill="none" stroke="#34d399" stroke-width="1.3" />
            <!-- 连接段 -->
            <path :d="chart.costPath.bridge" fill="none" stroke="#fb7185" stroke-width="1.2" stroke-dasharray="2 2" />
            <path :d="chart.pricePath.bridge" fill="none" stroke="#38bdf8" stroke-width="1.2" stroke-dasharray="2 2" />
            <path :d="chart.roiPath.bridge" fill="none" stroke="#a78bfa" stroke-width="1.1" stroke-dasharray="2 2" />
            <path :d="chart.capexPath.bridge" fill="none" stroke="#fbbf24" stroke-width="1.1" stroke-dasharray="2 2" />
            <path :d="chart.gridPath.bridge" fill="none" stroke="#34d399" stroke-width="1.1" stroke-dasharray="2 2" />
            <!-- 轴标签 -->
            <text v-for="t in chart.lTicks" :key="'lt' + t" :x="chart.PL - 4" :y="chart.lY(t) + 3" text-anchor="end" fill="#64748b" font-size="8" font-family="monospace">{{ fmtM(t) }}</text>
            <text v-for="t in chart.rTicks" :key="'rt' + t" :x="size.w - chart.PR + 4" :y="chart.rY(t) + 3" text-anchor="start" fill="#475569" font-size="8" font-family="monospace">{{ t }}</text>
            <text v-for="(xl, i) in chart.xLabels" :key="'x' + i" :x="xl.x" :y="size.h - 8" text-anchor="middle" fill="#94a3b8" font-size="9" font-family="monospace">{{ xl.label }}</text>
            <circle v-if="hover != null" :cx="chart.X(hover)" :cy="chart.lY(chart.pts[hover].pricePerM)" r="2.5" fill="#38bdf8" />
          </svg>
          <div v-if="hover != null && chart" class="ir-tip" :style="tipStyle">
            <div class="ir-tip-h">{{ chart.pts[hover].year }}<em v-if="!chart.pts[hover].actual">预测</em></div>
            <div class="ir-tip-b">
              <div><i style="background:#38bdf8" /><span>售价</span><b>${{ chart.pts[hover].pricePerM }}/M</b></div>
              <div><i style="background:#fb7185" /><span>成本</span><b>${{ chart.pts[hover].costPerM }}/M</b></div>
              <div><i style="background:#a78bfa" /><span>ROI</span><b :class="chart.pts[hover].roiPct >= 0 ? 'up' : 'down'">{{ chart.pts[hover].roiPct }}%</b></div>
              <div><i style="background:#fbbf24" /><span>CapEx</span><b>${{ chart.pts[hover].capexB }}B</b></div>
              <div><i style="background:#34d399" /><span>电网</span><b>{{ chart.pts[hover].grid }}</b></div>
            </div>
          </div>
        </div>
        <div class="ir-foot">
          <span>{{ last ? `ROI ${last.roiPct}% · CapEx $${last.capexB}B · 售价/成本 ${last.pricePerM}/${last.costPerM}$/M` : '—' }}</span>
          <span>数据: SEC/OpenRouter/FRED · 预测=模型假设</span>
        </div>
      </AsyncContent>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import AsyncContent from '../components/AsyncContent.vue'
import { useElementSize } from '../composables/useElementSize'
import { usePolling } from '../composables/usePolling'
import { api } from '../lib/api'
import { POLL } from '../lib/intervals'
import { seriesPath } from '../lib/ai-chart'

const fmtM = (v: number) => (v >= 1e3 ? `${(v / 1e3).toFixed(1)}k` : v >= 100 ? `${Math.round(v)}` : v >= 1 ? `${v.toFixed(1)}` : v.toFixed(3))

const { data, loading, error, refresh } = usePolling(() => api.aiInfra(), POLL.AA_MODELS)
const { boxRef, size } = useElementSize()
const svgRef = ref<SVGSVGElement | null>(null)
const hover = ref<number | null>(null)

const chart = computed(() => {
  const d = data.value
  if (!d?.series?.length || size.w < 120 || size.h < 60) return null
  const pts = d.series
  const n = pts.length
  const leftVals = pts.flatMap((p) => [p.costPerM, p.pricePerM]).filter((v): v is number => v != null && Number.isFinite(v) && v > 0)
  const leftLo = Math.min(...leftVals) * 0.5, leftHi = Math.max(...leftVals) * 1.2
  const roiVals = pts.map((p) => p.roiPct)
  const rightLo = Math.min(-90, Math.min(...roiVals) * 1.1), rightHi = Math.max(10, Math.min(100, Math.max(...roiVals) * 1.1))

  const PL = 40, PR = 44, PT = 8, PB = 22
  const iw = size.w - PL - PR, ih = size.h - PT - PB
  const X = (i: number) => PL + (i / Math.max(n - 1, 1)) * iw
  const lY = (v: number) => PT + ih - ((Math.log(Math.max(v, leftLo)) - Math.log(leftLo)) / (Math.log(leftHi) - Math.log(leftLo))) * ih
  const rY = (v: number) => { const raw = PT + ih - ((v - rightLo) / (rightHi - rightLo)) * ih; return Math.max(PT - 1, Math.min(PT + ih + 1, raw)) }

  const lTicks: number[] = []
  for (let m = 0.001; m <= leftHi * 1.1; m *= 10) for (const s of [1, 2, 5]) { const v = m * s; if (v >= leftLo && v <= leftHi) lTicks.push(v) }
  const rTicks: number[] = []
  for (let i = 0; i <= 4; i++) rTicks.push(+(rightLo + ((rightHi - rightLo) / 4) * i).toFixed(1))

  const costPath = seriesPath(pts, 'costPerM', X, lY)
  const pricePath = seriesPath(pts, 'pricePerM', X, lY)
  const roiPath = seriesPath(pts, 'roiPct', X, rY)
  const capVals = pts.map((p) => p.capexB)
  const capLo = Math.min(...capVals) * 0.9, capHi = Math.max(...capVals) * 1.05
  const capY = (v: number) => PT + ih - ((v - capLo) / (capHi - capLo)) * ih
  const gridVals = pts.map((p) => p.grid)
  const gridLo = Math.min(...gridVals) * 0.9, gridHi = Math.max(...gridVals) * 1.05
  const gridY = (v: number) => PT + ih - ((v - gridLo) / (gridHi - gridLo)) * ih
  const capexPath = seriesPath(pts, 'capexB', X, capY)
  const gridPath = seriesPath(pts, 'grid', X, gridY)

  const xLabels: { label: string; x: number }[] = []
  for (let i = 0; i < n; i += Math.max(1, Math.floor(n / 8))) xLabels.push({ label: String(pts[i].year), x: X(i) })

  return { pts, PL, PR, PT, PB, X, lY, rY, lTicks, rTicks, costPath, pricePath, roiPath, capexPath, gridPath, xLabels }
})

const last = computed(() => (chart.value ? chart.value.pts[chart.value.pts.length - 1] : null))

const tipStyle = computed(() => {
  if (hover.value == null || !chart.value) return {}
  const left = Math.min(Math.max(chart.value.X(hover.value) - 75, 4), size.w - 165)
  return { left: `${left}px`, top: '4px' }
})

function onMove(e: MouseEvent) {
  const rect = svgRef.value?.getBoundingClientRect()
  if (!rect || !chart.value) return
  const z = parseFloat(getComputedStyle(e.currentTarget as Element).getPropertyValue('--tv-zoom') || '1') || 1
  const n = chart.value.pts.length
  const i = Math.round((((e.clientX - rect.left) / z - chart.value.PL) / (size.w - chart.value.PL - chart.value.PR)) * (n - 1))
  hover.value = i >= 0 && i < n ? i : null
}
</script>

<style scoped>
:deep(.ir-body) { padding: 8px; padding-top: 4px; display: flex; flex-direction: column; }
.ir { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.ir-legend { display: flex; flex-shrink: 0; flex-wrap: wrap; align-items: center; gap: 1px 10px; padding-bottom: 4px; font-size: 9px; color: #cbd5e1; }
.ir-leg { display: flex; align-items: center; gap: 4px; }
.ir-leg i { display: inline-block; width: 14px; height: 3px; border-radius: 2px; }
.ir-leg em { color: #475569; font-style: normal; }
.ir-note { margin-left: auto; color: #475569; }
.ir-box { position: relative; min-height: 0; flex: 1; }
.ir-svg { display: block; overflow: visible; }
.ir-tip { pointer-events: none; position: absolute; z-index: 10; min-width: 150px; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; background: rgba(5, 27, 50, 0.95); padding: 6px; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.5); }
.ir-tip-h { margin-bottom: 4px; font-size: 10px; font-weight: 600; color: #e2e8f0; }
.ir-tip-h em { margin-left: 4px; font-size: 8px; font-style: normal; color: #fbbf24; }
.ir-tip-b > div { display: flex; align-items: center; gap: 6px; font-size: 9px; line-height: 12px; }
.ir-tip-b i { width: 6px; height: 6px; border-radius: 50%; }
.ir-tip-b span { width: 56px; color: #94a3b8; }
.ir-tip-b b { margin-left: auto; color: #e2e8f0; font-variant-numeric: tabular-nums; font-weight: 500; }
.ir-tip-b b.up { color: #34d399; } .ir-tip-b b.down { color: #f87171; }
.ir-foot { display: flex; justify-content: space-between; padding-top: 4px; font-size: 9px; color: #475569; }
</style>
