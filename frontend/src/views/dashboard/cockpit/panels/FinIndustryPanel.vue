<template>
  <CockpitPanel title="行业盈利榜" icon="ri-building-line" :accent="SERIES[3]" body-class="fin-body">
    <template #right>
      <div v-if="!empty" class="fi-tools">
        <PeriodTabs />
        <span class="fi-sep" />
        <TabBar :tabs="MODES" :active="mode" accent="cyan" size="xs" @change="(k) => (mode = k as 'bar' | 'tree')" />
        <span v-if="board?.disclosed != null" class="fi-disc">已披露{{ board.disclosed }}家</span>
      </div>
    </template>
    <AsyncContent :loading="loading" :error="error" :empty="empty" empty-message="当前非财报密集披露期" :skeleton-rows="12" @retry="retry">
      <div ref="boxRef" class="fi-box">
        <!-- 树状图 -->
        <svg v-if="mode === 'tree'" :width="size.w" :height="size.h" class="fi-svg">
          <defs>
            <clipPath v-for="(r, i) in treeRects" :id="`fi-tm-clip-${i}`" :key="'clip-' + i">
              <rect :x="r.x" :y="r.y" :width="Math.max(r.w - 2, 0)" :height="Math.max(r.h - 2, 0)" />
            </clipPath>
          </defs>
          <g v-for="(r, i) in treeRects" :key="r.name" :clip-path="`url(#fi-tm-clip-${i})`" @mouseenter="hover = i" @mouseleave="hover = -1">
            <rect
              :x="r.x" :y="r.y" :width="Math.max(r.w - 1, 0)" :height="Math.max(r.h - 1, 0)" rx="2"
              :fill="r.yoy >= 0 ? UP : DOWN" fill-opacity="0.12" :stroke="r.yoy >= 0 ? UP : DOWN" stroke-opacity="0.4" stroke-width="1"
            />
            <rect v-if="hover === i" :x="r.x" :y="r.y" :width="Math.max(r.w - 1, 0)" :height="Math.max(r.h - 1, 0)" rx="2" fill="#fff" opacity="0.08" />
            <text v-if="showName(r)" :x="r.x + 4" :y="r.y + 12" font-size="9.5" fill="#e2e8f0" font-weight="600">{{ truncName(r) }}</text>
            <text v-if="showVal(r)" :x="r.x + 4" :y="r.y + 23" font-size="8.5" :fill="FLAT">
              {{ fmtYi(r.v) }}<tspan :fill="r.yoy >= 0 ? UP : DOWN" dx="3">{{ r.yoy > 0 ? '+' : '' }}{{ r.yoy.toFixed(1) }}%</tspan>
            </text>
          </g>
        </svg>
        <!-- 条形图 -->
        <svg v-else :width="size.w" :height="size.h" class="fi-svg">
          <g v-for="v in barChart.ticks" :key="v">
            <line :x1="barChart.X(v)" y1="4" :x2="barChart.X(v)" :y2="size.h - AXIS_H" :stroke="GRID" stroke-width="1" />
            <text :x="barChart.X(v)" :y="size.h - 5" font-size="8" :fill="AXIS" text-anchor="middle">{{ (v / 1e8).toFixed(0) }}亿</text>
          </g>
          <g v-for="(d, i) in list" :key="d.name" @mouseenter="hover = i" @mouseleave="hover = -1">
            <rect v-if="hover === i" x="0" :y="i * barChart.rowH" :width="size.w" :height="barChart.rowH" :fill="GRID" opacity="0.5" />
            <text x="4" :y="i * barChart.rowH + barChart.rowH / 2 + 3" font-size="9" :fill="FLAT">{{ d.name.slice(0, 6) }}</text>
            <rect
              :x="NAME_W" :y="i * barChart.rowH + (barChart.rowH - barH) / 2" :width="Math.max(barChart.X(d.netProfit) - NAME_W, 2)" :height="barH" rx="1.5"
              :fill="d.yoy >= 0 ? UP : DOWN" fill-opacity="0.25" :stroke="d.yoy >= 0 ? UP : DOWN" stroke-width="1" stroke-opacity="0.6"
              :stroke-dasharray="d.yoy >= 0 ? undefined : '2 2'" :opacity="d.yoy >= 0 ? 1 : 0.4"
            />
            <text :x="NAME_W + Math.max(barChart.X(d.netProfit) - NAME_W, 2) + 4" :y="i * barChart.rowH + barChart.rowH / 2 + 3" font-size="8.5">
              <tspan fill="#cbd5e1">{{ fmtYi(d.netProfit) }} </tspan>
              <tspan :fill="d.yoy >= 0 ? UP : DOWN">{{ d.yoy > 0 ? '+' : '' }}{{ d.yoy.toFixed(1) }}%</tspan>
            </text>
          </g>
        </svg>
      </div>
    </AsyncContent>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import AsyncContent from '../components/AsyncContent.vue'
import TabBar from '../components/TabBar.vue'
import PeriodTabs from '../components/PeriodTabs.vue'
import { useElementSize } from '../composables/useElementSize'
import { useFinBoard } from '../store/finContext'
import { fmtYi } from '../lib/format'
import { GRID, AXIS, FLAT, SERIES, UP, DOWN } from '../lib/colors'

const NAME_W = 64
const LABEL_W = 92
const AXIS_H = 16
const barH = 9

const MODES = [
  { key: 'bar', label: '条形' },
  { key: 'tree', label: '树状' },
]
const mode = ref<'bar' | 'tree'>('tree')
const hover = ref(-1)
const { board, error, loading, retry } = useFinBoard()
const { boxRef, size } = useElementSize()

const list = computed(() => (board.value?.industries ?? []).filter((d) => d.netProfit > 0).slice(0, 15))
const empty = computed(() => list.value.length === 0)

interface TMItem { name: string; v: number; yoy: number }
interface TMRect extends TMItem { x: number; y: number; w: number; h: number }

function layoutTreemap(items: TMItem[], X: number, Y: number, W: number, H: number): TMRect[] {
  const total = items.reduce((s, d) => s + d.v, 0)
  if (total <= 0 || W <= 0 || H <= 0) return []
  const scale = (W * H) / total
  const out: TMRect[] = []
  let x = X, y = Y, w = W, h = H
  let row: TMItem[] = []
  let i = 0
  const worst = (r: TMItem[], side: number) => {
    const s = r.reduce((a, d) => a + d.v * scale, 0)
    let mx = 0
    for (const d of r) {
      const a = d.v * scale
      mx = Math.max(mx, Math.max((side * side * a) / (s * s), (s * s) / (side * side * a)))
    }
    return mx
  }
  const layoutRow = (r: TMItem[]) => {
    const s = r.reduce((a, d) => a + d.v * scale, 0)
    if (w >= h) {
      const rw = s / h
      let cy = y
      for (const d of r) { const dh = (d.v * scale) / rw; out.push({ ...d, x, y: cy, w: rw, h: dh }); cy += dh }
      x += rw; w -= rw
    } else {
      const rh = s / w
      let cx = x
      for (const d of r) { const dw = (d.v * scale) / rh; out.push({ ...d, x: cx, y, w: dw, h: rh }); cx += dw }
      y += rh; h -= rh
    }
  }
  while (i < items.length) {
    const side = Math.min(w, h)
    const next = items[i]
    if (row.length === 0 || worst([...row, next], side) <= worst(row, side)) { row.push(next); i++ }
    else { layoutRow(row); row = [] }
  }
  if (row.length) layoutRow(row)
  return out
}

const treeRects = computed(() => {
  if (mode.value !== 'tree' || !list.value.length) return []
  const items = list.value.map((d) => ({ name: d.name, v: d.netProfit, yoy: d.yoy }))
  return layoutTreemap(items, 1, 1, size.w - 2, size.h - 2)
})

const barChart = computed(() => {
  const W = size.w, H = size.h
  const rowH = list.value.length ? Math.min(16, (H - AXIS_H) / list.value.length) : 16
  const barW = W - NAME_W - LABEL_W - 12
  const maxLog = Math.log10(Math.max(...list.value.map((d) => d.netProfit), 1))
  const X = (v: number) => NAME_W + (Math.log10(Math.max(v, 1)) / (maxLog || 1)) * barW
  const maxV = Math.max(...list.value.map((d) => d.netProfit), 1)
  const step = Math.max(Math.ceil(maxV / 3 / 1e10) * 1e10, 1e10)
  const ticks = [step, step * 2, step * 3].filter((v) => v <= maxV * 1.05)
  return { rowH, X, ticks }
})

const charW = 5.9
const truncName = (r: TMRect) => {
  const n = Math.max(1, Math.floor((r.w - 8) / charW))
  return r.name.length <= n ? r.name : n >= 3 ? `${r.name.slice(0, n - 1)}…` : r.name.slice(0, n)
}
const showName = (r: TMRect) => r.w >= 28 && r.h >= 16
const showVal = (r: TMRect) => r.w >= 86 && r.h >= 34
</script>

<style scoped>
:deep(.fin-body) { padding: 0; }
.fi-tools { display: flex; align-items: center; gap: 8px; font-size: 10px; }
.fi-sep { width: 1px; height: 12px; background: #334155; }
.fi-disc { font-size: 9px; color: #64748b; font-variant-numeric: tabular-nums; }
.fi-box { height: 100%; min-height: 0; }
.fi-svg { display: block; }
</style>
