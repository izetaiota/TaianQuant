<template>
  <div v-if="!chart.line" class="spark-empty" :style="{ width: fluid ? '100%' : width + 'px', height: height + 'px' }">
    {{ emptyLabel }}
  </div>
  <svg
    v-else
    :width="fluid ? '100%' : width"
    :height="height"
    :viewBox="`0 0 ${width} ${height}`"
    preserveAspectRatio="none"
    :class="fluid ? 'spark-fluid' : 'spark-fixed'"
  >
    <polygon :points="chart.area" :fill="chart.color" opacity="0.18" />
    <line :x1="1" :y1="chart.refY" :x2="width - 1" :y2="chart.refY" stroke="#64748b" stroke-width="0.8" stroke-dasharray="2,3" />
    <polyline
      :points="chart.line"
      fill="none"
      :stroke="chart.color"
      stroke-width="1.8"
      stroke-linejoin="round"
      stroke-linecap="round"
      vector-effect="non-scaling-stroke"
    />
  </svg>
</template>

<script setup lang="ts">
// 日内分时迷你走势图
// X 轴按实际交易时间计算宽度（A股时段 / 24h 品种 / 日线均分）
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    points: { t: string; p: number }[]
    prec: number
    width?: number
    height?: number
    fluid?: boolean
    emptyLabel?: string
    session?: 'ashare' | 'h24' | 'daily'
  }>(),
  { width: 120, height: 36, fluid: false, emptyLabel: '休市', session: 'ashare' },
)

/** 解析时间字符串为分钟数，支持 "0930" / "09:30" / "2024-01-01 09:30" */
function toMinute(t: string): number {
  const s = t.includes(':') ? t.trim().split(/\s+/).pop() ?? t : t
  if (s.includes(':')) {
    const [hh, mm] = s.split(':')
    return parseInt(hh, 10) * 60 + parseInt(mm, 10)
  }
  return parseInt(s.slice(0, 2), 10) * 60 + parseInt(s.slice(2, 4), 10)
}

const chart = computed(() => {
  const { points, prec, width, height, session } = props
  if (!points || points.length < 2) {
    return { line: '', area: '', refY: 0, color: '#64748b' }
  }
  const base = prec > 0 ? prec : points[0].p
  const ps = points.map((d) => d.p)
  let min = Math.min(...ps, base)
  let max = Math.max(...ps, base)
  if (max - min < 1e-9) {
    max += 1
    min -= 1
  }
  const pad = (max - min) * 0.08
  min -= pad
  max += pad

  let xs: number[]
  if (session === 'daily') {
    xs = points.map((_, i) => 1 + (i / (points.length - 1)) * (width - 2))
  } else if (session === 'h24') {
    const GAP_MIN = 5
    const tl = [0]
    for (let i = 1; i < points.length; i++) {
      let d = toMinute(points[i].t) - toMinute(points[i - 1].t)
      if (d < -720) d += 1440
      if (d < 0 || d > GAP_MIN) d = 1
      tl.push(tl[i - 1] + d)
    }
    const span = Math.max(tl[tl.length - 1], 1)
    xs = tl.map((v) => (v / span) * (width - 2) + 1)
  } else {
    const OPEN = 9 * 60 + 30
    const LUNCH_S = 11 * 60 + 30
    const LUNCH_E = 13 * 60
    const SESSION = 240
    xs = points.map((d) => {
      const m = toMinute(d.t)
      let e = m - OPEN
      if (m >= LUNCH_E) e -= LUNCH_E - LUNCH_S
      return (Math.max(0, Math.min(e, SESSION)) / SESSION) * (width - 2) + 1
    })
  }
  if (xs.some((x) => !Number.isFinite(x))) {
    xs = points.map((_, i) => 1 + (i / (points.length - 1)) * (width - 2))
  }
  const Y = (v: number) => height - 3 - ((v - min) / (max - min)) * (height - 6)
  const last = ps[ps.length - 1]
  const color = last - base > 0 ? '#fda4af' : last - base < 0 ? '#6ee7b7' : '#cbd5e1'
  const line = points.map((d, i) => `${xs[i].toFixed(1)},${Y(d.p).toFixed(1)}`).join(' ')
  const area = `${xs[0].toFixed(1)},${height - 1} ${line} ${xs[xs.length - 1].toFixed(1)},${height - 1}`
  return { line, area, refY: Y(base), color }
})
</script>

<style scoped>
.spark-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
  color: #475569;
}
.spark-fluid {
  display: block;
  min-width: 0;
}
.spark-fixed {
  flex-shrink: 0;
}
</style>
