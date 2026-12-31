<template>
  <CockpitPanel title="LLM 价格趋势" icon="ri-line-chart-line" :accent="SERIES[5]" body-class="tt-body">
    <template #right>
      <TabBar :tabs="RANGES" :active="range" accent="violet" @change="(k) => (range = k as string)" />
    </template>
    <div class="tt">
      <AsyncContent :loading="loading" :error="error" :empty="false" @retry="refresh">
        <div v-if="si" class="tt-wrap">
          <div class="tt-head">
            <span>最新 <b class="hl">{{ fmtUsd(last?.ttsi ?? null) }}</b>/M</span>
            <span>指数点位 <b>{{ last?.indexPoint ?? '—' }}</b></span>
            <span>前沿溢价 <b>{{ last?.premium ?? '—' }}×</b></span>
          </div>
          <div ref="boxRef" class="tt-box">
            <svg v-if="W >= 120 && n >= 2" :width="W" :height="H" class="tt-svg" @mousemove="onMove" @mouseleave="hover = null">
              <defs>
                <linearGradient id="ttsi-grad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stop-color="#9085e9" stop-opacity="0.15" />
                  <stop offset="100%" stop-color="#9085e9" stop-opacity="0" />
                </linearGradient>
              </defs>
              <g v-for="t in ticks" :key="t">
                <line :x1="PAD.l" :x2="W - PAD.r" :y1="y(t)" :y2="y(t)" :stroke="GRID" stroke-width="1" />
                <text :x="PAD.l - 4" :y="y(t) + 3" text-anchor="end" font-size="9" :fill="AXIS">${{ t.toFixed(0) }}</text>
              </g>
              <text :x="PAD.l" :y="H - 4" font-size="9" :fill="AXIS">{{ points[0].date }}</text>
              <text :x="W - PAD.r" :y="H - 4" text-anchor="end" font-size="9" :fill="AXIS">{{ points[n - 1].date }}</text>
              <path v-if="areaPath" :d="areaPath" fill="url(#ttsi-grad)" stroke="none" />
              <path v-for="s in TREND_SERIES" :key="s.key" :d="buildPath(s.key)" fill="none" :stroke="s.color" :stroke-width="s.width" stroke-linejoin="round" />
              <g v-if="hp && hover != null && hp.ttsi != null">
                <line :x1="x(hover)" :x2="x(hover)" :y1="PAD.t" :y2="H - PAD.b" :stroke="AXIS" stroke-width="1" stroke-dasharray="3 3" />
                <circle :cx="x(hover)" :cy="y(hp.ttsi)" r="3" fill="#9085e9" :stroke="CHART_BG" stroke-width="1.5" />
              </g>
            </svg>
            <div v-if="hp && hover != null" class="tt-tip" :style="{ left: `${Math.min(x(hover) + 8, W - 130)}px` }">
              <div class="hl">{{ hp.date }}</div>
              <div class="mono"><span class="v">加权</span> {{ fmtUsd(hp.ttsi) }}<span v-if="hp.pct != null" :class="hp.pct >= 0 ? 'down' : 'up'"> {{ hp.pct >= 0 ? '+' : '' }}{{ hp.pct }}%</span></div>
              <div class="mono"><span class="c">闭源</span> {{ fmtUsd(hp.closed) }} · <span class="o">开源</span> {{ fmtUsd(hp.open) }}</div>
              <div class="mono">点位 {{ hp.indexPoint ?? '—' }} · 溢价 {{ hp.premium ?? '—' }}×</div>
            </div>
          </div>
          <div class="tt-legend">
            <span v-for="s in TREND_SERIES" :key="s.key"><i :style="{ background: s.color }" />{{ s.label }}</span>
            <span class="unit">$/M tokens</span>
          </div>
          <div class="tt-foot">数据: {{ si.source }} · {{ si.points.length }} 天 · 模型级价格历史自今日积累</div>
        </div>
      </AsyncContent>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import AsyncContent from '../components/AsyncContent.vue'
import TabBar from '../components/TabBar.vue'
import { useElementSize } from '../composables/useElementSize'
import { usePolling } from '../composables/usePolling'
import { api } from '../lib/api'
import { POLL } from '../lib/intervals'
import { SERIES, GRID, AXIS, CHART_BG } from '../lib/colors'

const fmtUsd = (v: number | null) =>
  v == null ? '—' : v >= 1000 ? `$${(v / 1000).toFixed(1)}k` : v >= 100 ? `$${v.toFixed(0)}` : v >= 10 ? `$${v.toFixed(1)}` : `$${v.toFixed(2)}`

const RANGES = [
  { key: '30d', label: '30d', n: 30 },
  { key: '90d', label: '90d', n: 90 },
  { key: '180d', label: '180d', n: 180 },
  { key: 'all', label: '全部', n: Infinity },
]
const TREND_SERIES = [
  { key: 'ttsi', label: '全市场加权', color: '#9085e9', width: 2 },
  { key: 'closed', label: '闭源前沿', color: '#d95926', width: 1.5 },
  { key: 'open', label: '开源权重', color: '#199e70', width: 1.5 },
] as const

const range = ref('all')
const hover = ref<number | null>(null)
const { data: si, loading, error, refresh } = usePolling(() => api.spendIndex(), POLL.AA_MODELS)
const { boxRef, size } = useElementSize()

const points = computed(() => (si.value ? si.value.points.slice(-RANGES.find((r) => r.key === range.value)!.n) : []))
const last = computed(() => points.value[points.value.length - 1])
const n = computed(() => points.value.length)
const W = computed(() => size.w)
const H = computed(() => size.h)
const PAD = { l: 38, r: 10, t: 8, b: 18 }

const allVals = computed(() => points.value.flatMap((p) => [p.ttsi, p.closed, p.open]).filter((v): v is number => v != null))
const yMax = computed(() => Math.max(Math.ceil(Math.max(...allVals.value, 0)), 1))
const x = (i: number) => PAD.l + (i / (n.value - 1)) * (W.value - PAD.l - PAD.r)
const y = (v: number) => PAD.t + (1 - v / (yMax.value || 1)) * (H.value - PAD.t - PAD.b)

const buildPath = (key: 'ttsi' | 'closed' | 'open') => {
  let d = ''
  let started = false
  points.value.forEach((p, i) => {
    const v = p[key]
    if (v == null) { started = false; return }
    d += `${started ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
    started = true
  })
  return d
}
const areaPath = computed(() => {
  const path = buildPath('ttsi')
  return path ? `${path} L${x(n.value - 1).toFixed(1)},${H.value - PAD.b} L${x(0).toFixed(1)},${H.value - PAD.b} Z` : ''
})
const ticks = computed(() => {
  const step = yMax.value <= 5 ? 1 : yMax.value <= 10 ? 2 : 5
  const out: number[] = []
  for (let t = 0; t <= yMax.value; t += step) out.push(t)
  return out
})
const hp = computed(() => (hover.value != null ? points.value[hover.value] : null))

function onMove(e: MouseEvent) {
  const z = parseFloat(getComputedStyle(e.currentTarget as Element).getPropertyValue('--tv-zoom') || '1') || 1
  const i = Math.round((((e as MouseEvent).offsetX / z - PAD.l) / (W.value - PAD.l - PAD.r)) * (n.value - 1))
  hover.value = Math.max(0, Math.min(n.value - 1, i))
}
</script>

<style scoped>
:deep(.tt-body) { padding: 8px; padding-top: 4px; display: flex; flex-direction: column; }
.tt { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.tt-wrap { display: flex; height: 100%; min-height: 0; flex-direction: column; gap: 4px; }
.tt-head { display: flex; align-items: baseline; gap: 12px; padding: 0 2px; font-size: 10px; color: #94a3b8; }
.tt-head b { color: #e2e8f0; font-variant-numeric: tabular-nums; }
.tt-head b.hl { font-size: 13px; color: #c4b5fd; }
.tt-box { position: relative; min-height: 0; flex: 1; }
.tt-svg { display: block; }
.tt-tip { pointer-events: none; position: absolute; top: 4px; z-index: 10; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; background: rgba(10, 18, 32, 0.95); padding: 4px 8px; font-size: 9px; line-height: 16px; }
.tt-tip .hl { font-weight: 600; color: #e2e8f0; }
.tt-tip .mono { font-variant-numeric: tabular-nums; }
.tt-tip .v { color: #c4b5fd; } .tt-tip .c { color: #d95926; } .tt-tip .o { color: #199e70; }
.tt-tip .up { color: #34d399; } .tt-tip .down { color: #fb7185; }
.tt-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding-top: 2px; font-size: 9px; color: #64748b; }
.tt-legend span { display: flex; align-items: center; gap: 4px; }
.tt-legend i { width: 12px; height: 2px; border-radius: 2px; }
.tt-legend .unit { margin-left: auto; color: #475569; }
.tt-foot { font-size: 9px; color: #475569; }
</style>
