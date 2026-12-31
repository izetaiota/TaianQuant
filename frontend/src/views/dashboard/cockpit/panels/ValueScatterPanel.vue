<template>
  <CockpitPanel title="智能 × 任务成本" icon="ri-bubble-chart-line" :accent="SERIES[6]" body-class="vs-body">
    <template #right>
      <span class="vs-cnt">{{ aa ? scatterable.length : '—' }} 个</span>
    </template>
    <div class="vs">
      <AsyncContent :loading="loading" :error="error" :empty="false" @retry="refresh">
        <div v-if="aa" class="vs-wrap">
          <div ref="boxRef" class="vs-box">
            <div v-if="W >= 120 && pts.length === 0" class="vs-empty">
              <div class="t1">智能指数数据暂不可用</div>
              <div class="t2">AA API 上游限流, 恢复后自动显示</div>
            </div>
            <svg v-else-if="W >= 120" :width="W" :height="H" class="vs-svg" @mousemove="onMove" @mouseleave="hover = null">
              <g v-for="(t, i) in xTicks" :key="'x' + i">
                <line :x1="x(t)" :x2="x(t)" :y1="PAD.t" :y2="H - PAD.b" :stroke="GRID" stroke-width="1" />
                <text :x="x(t)" :y="H - 6" text-anchor="middle" font-size="9" :fill="AXIS">{{ t.toFixed(0) }}</text>
              </g>
              <g v-for="t in yTicks" :key="'y' + t">
                <line :x1="PAD.l" :x2="W - PAD.r" :y1="y(t)" :y2="y(t)" :stroke="GRID" stroke-width="1" />
                <text :x="PAD.l - 4" :y="y(t) + 3" text-anchor="end" font-size="9" :fill="AXIS">{{ t >= 1 ? `$${t}` : `$${t.toFixed(2)}` }}</text>
              </g>
              <circle
                v-for="p in pts"
                :key="p.slug"
                :cx="x(p.intel!)"
                :cy="y(p.taskCost!)"
                :r="hover === p ? 5 : 4"
                :fill="colorOf(p)"
                :fill-opacity="hover === p ? 1 : 0.85"
                :stroke="hover === p ? '#fff' : 'none'"
                :stroke-width="hover === p ? 1 : 0"
              />
            </svg>
            <div v-if="hover" class="vs-tip">
              <div class="hl">{{ hover.name }}</div>
              <div class="dim">{{ hover.vendor }}</div>
              <div class="mono">智能 {{ hover.intel?.toFixed(1) }} · 任务成本 <b :style="{ color: colorOf(hover) }">{{ fmtUsd(hover.taskCost) }}</b></div>
            </div>
          </div>
          <div class="vs-legend">
            <span v-for="(v, i) in vendors" :key="v"><i :style="{ background: VENDOR_COLORS[i] }" />{{ v }}</span>
            <span><i :style="{ background: CROSSHAIR }" />其他</span>
          </div>
          <div class="vs-foot">{{ aa?.source ?? '' }}</div>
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
import { api, type AaModel } from '../lib/api'
import { POLL } from '../lib/intervals'
import { SERIES, GRID, AXIS, CROSSHAIR } from '../lib/colors'

const VENDOR_COLORS = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#008300', '#9085e9', '#e66767']

const fmtUsd = (v: number | null) =>
  v == null ? '—' : v >= 1000 ? `$${(v / 1000).toFixed(1)}k` : v >= 100 ? `$${v.toFixed(0)}` : v >= 10 ? `$${v.toFixed(1)}` : `$${v.toFixed(2)}`

const hover = ref<AaModel | null>(null)
const { data: aa, loading, error, refresh } = usePolling(() => api.aaModels(), POLL.AA_MODELS)
const { boxRef, size } = useElementSize()

const W = computed(() => size.w)
const H = computed(() => size.h)
const PAD = { l: 46, r: 10, t: 8, b: 18 }

const vendors = computed(() => {
  if (!aa.value) return []
  const cnt = new Map<string, number>()
  for (const m of aa.value.models) cnt.set(m.vendor, (cnt.get(m.vendor) || 0) + 1)
  return [...cnt.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([v]) => v)
})
const scatterable = computed(() => (aa.value?.models ?? []).filter((m) => m.intel != null && m.taskCost != null))
const pts = computed(() => (aa.value?.models ?? []).filter((m) => m.intel != null && m.taskCost != null && m.taskCost > 0))

const xMin = computed(() => Math.min(...pts.value.map((p) => p.intel!)) * 0.95)
const xMax = computed(() => Math.max(...pts.value.map((p) => p.intel!)) * 1.05)
const yMinLog = computed(() => Math.log10(Math.min(...pts.value.map((p) => p.taskCost!))))
const yMaxLog = computed(() => Math.log10(Math.max(...pts.value.map((p) => p.taskCost!))))
const x = (v: number) => PAD.l + ((v - xMin.value) / (xMax.value - xMin.value)) * (W.value - PAD.l - PAD.r)
const y = (v: number) => PAD.t + (1 - (Math.log10(v) - yMinLog.value) / (yMaxLog.value - yMinLog.value || 1)) * (H.value - PAD.t - PAD.b)

const yTicks = computed(() => {
  const out: number[] = []
  for (let k = Math.ceil(yMinLog.value); k <= Math.floor(yMaxLog.value); k++) out.push(10 ** k)
  return out
})
const xTicks = computed(() => [0, 1, 2, 3].map((i) => xMin.value + ((xMax.value - xMin.value) * i) / 3))

const colorOf = (m: AaModel) => {
  const i = vendors.value.indexOf(m.vendor)
  return i >= 0 ? VENDOR_COLORS[i] : CROSSHAIR
}

function onMove(e: MouseEvent) {
  const z = parseFloat(getComputedStyle(e.currentTarget as Element).getPropertyValue('--tv-zoom') || '1') || 1
  const mx = (e as MouseEvent).offsetX / z
  const my = (e as MouseEvent).offsetY / z
  let best: AaModel | null = null
  let bestD = 25
  for (const p of pts.value) {
    const d = Math.hypot(x(p.intel!) - mx, y(p.taskCost!) - my)
    if (d < bestD) { bestD = d; best = p }
  }
  hover.value = best
}
</script>

<style scoped>
:deep(.vs-body) { padding: 8px; padding-top: 4px; display: flex; flex-direction: column; }
.vs { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.vs-cnt { font-size: 9px; color: #64748b; }
.vs-wrap { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.vs-box { position: relative; min-height: 0; flex: 1; }
.vs-svg { display: block; }
.vs-empty { display: flex; height: 100%; flex-direction: column; align-items: center; justify-content: center; gap: 4px; color: #64748b; }
.vs-empty .t1 { font-size: 11px; } .vs-empty .t2 { font-size: 9px; }
.vs-tip { pointer-events: none; position: absolute; left: 8px; top: 4px; z-index: 10; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; background: rgba(10, 18, 32, 0.95); padding: 4px 8px; font-size: 9px; line-height: 16px; }
.vs-tip .hl { font-weight: 600; color: #e2e8f0; } .vs-tip .dim { color: #64748b; }
.vs-tip .mono { font-variant-numeric: tabular-nums; }
.vs-legend { display: flex; flex-wrap: wrap; gap: 1px 10px; padding-top: 4px; }
.vs-legend span { display: flex; align-items: center; gap: 4px; font-size: 9px; color: #64748b; }
.vs-legend i { width: 8px; height: 8px; border-radius: 50%; }
.vs-foot { padding-top: 2px; text-align: right; font-size: 9px; color: #475569; }
</style>
