<template>
  <CockpitPanel title="板块资金流向" icon="ri-pulse-line" accent="#f43f5e" body-class="bf-body">
    <template #right>
      <div class="bf-ctrls">
        <span class="bf-cd">{{ countdown }}s</span>
        <button class="bf-btn" @click="labelMode = labelMode === 'end' ? 'legend' : 'end'"
          :title="labelMode === 'end' ? '切换为图例' : '切换为端点标签'">{{ labelMode === 'end' ? '图例' : '标签' }}</button>
        <button class="bf-btn" @click="onReplay">{{ replayLabel }}</button>
      </div>
    </template>
    <div ref="boxRef" class="bf-box">
      <template v-if="chart">
        <svg width="100%" class="bf-svg" :viewBox="`0 0 ${chart.W} ${chart.chartH}`" preserveAspectRatio="none">
          <!-- Y 网格 + 刻度 -->
          <g v-for="(t, i) in chart.ticks" :key="'t' + i">
            <line :x1="PLOT_LEFT" :y1="t.y" :x2="chart.W - chart.labelW - PLOT_INSET" :y2="t.y" stroke="#1e293b" stroke-width="1" />
            <text :x="AXIS_TEXT_X" :y="t.y + 3" font-size="9" fill="#64748b" :style="TNUM">{{ Math.round(t.v) }}亿</text>
          </g>
          <!-- 零轴 -->
          <line :x1="PLOT_LEFT" :y1="chart.Y(0)" :x2="chart.W - chart.labelW - PLOT_INSET" :y2="chart.Y(0)" stroke="#334155" stroke-width="1" />
          <!-- 时间刻度 -->
          <text v-for="tk in X_TICKS" :key="tk.label" :x="chart.xt(tk.f)" :y="chart.chartH - 8"
            font-size="8" fill="#475569" :text-anchor="tk.anchor">{{ tk.label }}</text>
          <!-- 板块曲线 -->
          <g v-for="l in chart.lines" :key="l.id">
            <polyline :points="l.pts" fill="none" :stroke="l.color"
              :stroke-width="isActive(l.id) ? 1.4 : 0.7" :stroke-opacity="isActive(l.id) ? 1 : 0.18" stroke-linejoin="round" />
            <polyline :points="l.pts" fill="none" stroke="transparent" stroke-width="12"
              stroke-linejoin="round" style="cursor: pointer" @click.stop="toggleSel(l.id)" />
          </g>
          <!-- 端点标签 + 标线 -->
          <template v-if="labelMode === 'end'">
            <g v-for="l in chart.labels" :key="l.id + '-lbl'" :opacity="isActive(l.id) ? 1 : 0.2"
              style="cursor: pointer" @click.stop="toggleSel(l.id)">
              <line :x1="chart.W - chart.labelW - PLOT_INSET" :y1="l.lastY" :x2="chart.W - chart.labelW" :y2="l.labelY"
                :stroke="l.color" :stroke-width="isActive(l.id) ? 0.8 : 0.5" stroke-opacity="0.5" />
              <text :x="chart.W - chart.labelW + 2" :y="l.labelY + 3" :font-size="isActive(l.id) ? 9 : 8.5"
                :fill="l.color" :font-weight="isActive(l.id) ? 600 : 400" :style="TNUM">{{ l.name }} {{ l.lastV >= 0 ? '+' : '' }}{{ Math.round(l.lastV) }}</text>
            </g>
          </template>
          <!-- 重放游标 -->
          <g v-if="progress < 1">
            <line :x1="chart.cursorX" :y1="8" :x2="chart.cursorX" :y2="chart.chartH - 18" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3 3" />
            <text :x="chart.cursorX" :y="8" font-size="8" fill="#e2e8f0" text-anchor="middle" :style="TNUM">{{ chart.cursorT }}</text>
          </g>
        </svg>
        <!-- 图例模式 -->
        <div v-if="labelMode === 'legend'" class="bf-legend" :style="{ maxHeight: legendMaxH + 'px' }">
          <span v-for="l in chart.lines" :key="l.id" class="bf-leg"
            :style="{ opacity: isActive(l.id) ? 1 : 0.3 }" @click="toggleSel(l.id)">
            <span class="bf-dot" :style="{ background: l.color }"></span>
            <span class="bf-leg-name">{{ l.name }}</span>
            <span class="bf-leg-val" :style="{ color: l.color }">{{ l.lastV >= 0 ? '+' : '' }}{{ Math.round(l.lastV) }}</span>
          </span>
        </div>
      </template>
      <div v-else class="bf-empty">板块资金流加载中…</div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed, reactive, onMounted, onBeforeUnmount } from 'vue'
import request from '@/utils/http'
import CockpitPanel from '../components/CockpitPanel.vue'
import { genBoardFlow, type FlowLine } from '../mock'

// 流入红色系 / 流出绿色系（按名次渐变），对齐参考项目
const REDS = ['#fb7185', '#f43f5e', '#fca5a5', '#fb923c', '#fdba74', '#e11d48', '#fecdd3', '#fda4af', '#fcd34d', '#fbbf24']
const GREENS = ['#34d399', '#10b981', '#6ee7b7', '#059669', '#a7f3d0', '#4ade80', '#22c55e', '#86efac', '#16a34a', '#15803d']

const TNUM = { fontVariantNumeric: 'tabular-nums' } as const
const PLOT_LEFT = 34
const PLOT_INSET = 6
const AXIS_TEXT_X = 4
const END_LABEL_W = 86
// 时间刻度按占比放置（午休压缩：11:30 与 13:00 相邻）
const X_TICKS = [
  { f: 0, label: '09:30', anchor: 'middle' },
  { f: 0.247, label: '10:30', anchor: 'middle' },
  { f: 0.498, label: '11:30', anchor: 'end' },
  { f: 0.502, label: '13:00', anchor: 'start' },
  { f: 0.749, label: '14:00', anchor: 'middle' },
  { f: 1, label: '15:00', anchor: 'end' },
] as const

const lines = ref<FlowLine[]>(genBoardFlow())

// ── 容器实测尺寸（SVG 坐标按真实像素，避免文字变形） ──
const boxRef = ref<HTMLElement | null>(null)
const size = reactive({ w: 300, h: 200 })
let ro: ResizeObserver | undefined

// ── 选中高亮 ──
const sel = ref<string | null>(null)
const isActive = (id: string) => sel.value == null || sel.value === id
const toggleSel = (id: string) => { sel.value = sel.value === id ? null : id }

// ── 图例/端点 模式 ──
const labelMode = ref<'end' | 'legend'>('end')
const legendMaxH = computed(() => (labelMode.value === 'legend' ? Math.max(Math.round(size.h * 0.45), 48) : 0))

// ── 重放 ──
const progress = ref(1)
const playing = ref(false)
const DURATION = 12000, STEP = 100
let playTimer: number | undefined
const replayLabel = computed(() => (playing.value ? '⏸ 暂停' : progress.value < 1 ? '▶ 继续' : '▶ 重放'))
function tickPlay() {
  progress.value = Math.min(1, progress.value + STEP / DURATION)
  if (progress.value >= 1) stopPlay()
}
function startPlay() { if (playTimer) return; playing.value = true; playTimer = window.setInterval(tickPlay, STEP) }
function stopPlay() { playing.value = false; if (playTimer) { window.clearInterval(playTimer); playTimer = undefined } }
function onReplay() {
  if (progress.value >= 1) { progress.value = 0; startPlay() }
  else if (playing.value) stopPlay()
  else startPlay()
}

// ── 分钟 → A股时钟（重放游标） ──
function minuteToClock(m: number): string {
  const base = m <= 120 ? 9 * 60 + 30 + m : 13 * 60 + (m - 120)
  const hh = Math.floor(base / 60), mm = Math.round(base % 60)
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`
}

// ── 图形计算 ──
const chart = computed(() => {
  const series = lines.value.filter((s) => s.points.length > 2)
  if (!series.length) return null
  const W = size.w
  const H = size.h
  const chartH = labelMode.value === 'legend' ? Math.max(Math.round(H * 0.6), 80) : Math.max(H, 80)
  const labelW = labelMode.value === 'end' ? END_LABEL_W : 0
  const n = Math.max(...series.map((s) => s.points.length))
  const idx = Math.max(1, Math.min(n - 1, Math.floor(progress.value * (n - 1))))

  const visible = series.flatMap((s) => (progress.value < 1 ? s.points.slice(0, idx + 1) : s.points))
  let min = Math.min(...visible, 0)
  let max = Math.max(...visible, 0)
  const pad = (max - min) * 0.04 || 1
  min -= pad; max += pad

  const X = (i: number) => PLOT_LEFT + (i / Math.max(n - 1, 1)) * (W - 40 - labelW)
  const Y = (v: number) => 8 + (1 - (v - min) / (max - min)) * (chartH - 26)
  const xt = (f: number) => PLOT_LEFT + f * (W - 40 - labelW)

  let ri = 0, gi = 0
  const drawn = series.map((s) => {
    const color = s.net >= 0 ? REDS[ri++ % REDS.length] : GREENS[gi++ % GREENS.length]
    const seg = s.points.slice(0, idx + 1)
    const pts = seg.map((p, i) => `${X(i).toFixed(1)},${Y(p).toFixed(1)}`).join(' ')
    const lastV = seg[seg.length - 1]
    return { id: s.name, name: s.name, color, pts, lastY: Y(lastV), lastV }
  })

  const ticks = [0.2, 0.4, 0.6, 0.8].map((f) => { const v = max - f * (max - min); return { v, y: Y(v) } })

  // 端点标签防重叠：按 y 排序后均匀分布
  let labels: { id: string; name: string; color: string; lastY: number; lastV: number; labelY: number }[] = []
  if (labelMode.value === 'end') {
    labels = [...drawn].sort((a, b) => a.lastY - b.lastY).map((l) => ({ ...l, labelY: l.lastY }))
    const TOP = 10, BOTTOM = chartH - 18
    const gap = labels.length > 1 ? Math.min(11, (BOTTOM - TOP) / (labels.length - 1)) : 11
    let sy = Math.max(labels.length ? labels[0].labelY : TOP, TOP)
    sy = Math.min(sy, BOTTOM - gap * (labels.length - 1))
    sy = Math.max(sy, TOP)
    for (const l of labels) { l.labelY = sy; sy += gap }
  }

  const cursorX = X(idx)
  const cursorT = minuteToClock(Math.round((idx / Math.max(n - 1, 1)) * 240))
  return { W, chartH, labelW, X, Y, xt, lines: drawn, labels, ticks, cursorX, cursorT }
})

// ── 数据轮询（10s，与参考项目同频） ──
async function load() {
  try {
    const res = (await request.get({ url: '/api/v1/market/board-flow', params: { n: 20 }, showErrorMessage: false })) as unknown as any[]
    const valid = (res || []).filter((r) => Array.isArray(r.points) && r.points.length > 2)
    if (valid.length) {
      lines.value = valid.map((r) => ({ name: r.name, net: r.net, color: '', points: r.points }))
    }
  } catch { /* keep demo */ }
  countdown.value = 10
}

const countdown = ref(10)
let pollTimer: number | undefined
let cdTimer: number | undefined

onMounted(() => {
  ro = new ResizeObserver((entries) => {
    const r = entries[0]?.contentRect
    if (r) { size.w = Math.max(1, Math.round(r.width)); size.h = Math.max(1, Math.round(r.height)) }
  })
  if (boxRef.value) ro.observe(boxRef.value)
  load()
  pollTimer = window.setInterval(load, 10000)
  cdTimer = window.setInterval(() => { countdown.value = countdown.value > 0 ? countdown.value - 1 : 10 }, 1000)
})
onBeforeUnmount(() => {
  ro?.disconnect()
  if (pollTimer) window.clearInterval(pollTimer)
  if (cdTimer) window.clearInterval(cdTimer)
  stopPlay()
})
</script>

<style scoped>
.bf-ctrls { display: flex; align-items: center; gap: 8px; }
.bf-cd { font-size: 10px; color: #64748b; font-variant-numeric: tabular-nums; }
.bf-btn {
  font-size: 10px; color: #94a3b8; background: transparent; border: none;
  padding: 2px 6px; border-radius: 4px; cursor: pointer; transition: all 0.15s;
}
.bf-btn:hover { background: rgba(30, 41, 59, 0.6); color: #e2e8f0; }
:deep(.bf-body) { padding: 6px; }
.bf-box { display: flex; flex-direction: column; height: 100%; min-height: 0; width: 100%; }
.bf-svg { display: block; width: 100%; flex: 1; min-height: 0; }
.bf-empty { display: flex; height: 100%; align-items: center; justify-content: center; font-size: 11px; color: #64748b; }
.bf-legend {
  margin-top: 4px; display: flex; flex-wrap: wrap; align-content: flex-start;
  gap: 4px 12px; overflow-y: auto; padding: 0 4px; flex-shrink: 0;
}
.bf-leg { display: flex; align-items: center; gap: 4px; font-size: 9px; line-height: 1; cursor: pointer; }
.bf-dot { width: 10px; height: 5px; border-radius: 2px; flex-shrink: 0; }
.bf-leg-name { color: #94a3b8; flex-shrink: 0; }
.bf-leg-val { font-weight: 600; font-variant-numeric: tabular-nums; }
</style>
