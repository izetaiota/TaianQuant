<template>
  <svg
    :width="fluid ? '100%' : width"
    :height="height"
    :viewBox="`0 0 ${width} ${height}`"
    preserveAspectRatio="none"
    :class="fluid ? 'spark-fluid' : 'spark-fixed'"
  >
    <polygon v-if="chart.line" :points="chart.area" :fill="chart.color" opacity="0.15" />
    <line
      v-if="chart.line"
      :x1="1" :y1="chart.refY" :x2="width - 1" :y2="chart.refY"
      stroke="currentColor" stroke-width="0.8" stroke-dasharray="2,3" opacity="0.4"
    />
    <polyline
      v-if="chart.line"
      :points="chart.line"
      fill="none"
      :stroke="chart.color"
      stroke-width="1.5"
      stroke-linejoin="round"
      stroke-linecap="round"
      vector-effect="non-scaling-stroke"
    />
  </svg>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  points: { t: string; p: number }[]
  base?: number | null
  width?: number
  height?: number
  fluid?: boolean
}>(), {
  width: 120,
  height: 28,
  fluid: true,
})

const chart = computed(() => {
  const pts = props.points
  const w = props.width
  const h = props.height

  if (!pts || pts.length < 2) {
    return { line: '', area: '', refY: 0, color: '#94a3b8' }
  }
  const prec = props.base != null && props.base > 0 ? props.base : pts[0].p

  const ps = pts.map(d => d.p)
  let min = Math.min(...ps, prec)
  let max = Math.max(...ps, prec)
  if (max - min < 1e-9) { max += 1; min -= 1 }
  const pad = (max - min) * 0.08
  min -= pad
  max += pad

  const xs = pts.map((_, i) => 1 + (i / (pts.length - 1)) * (w - 2))
  const Y = (v: number) => h - 3 - ((v - min) / (max - min)) * (h - 6)

  const last = ps[ps.length - 1]
  const c = last - prec > 0 ? '#ef4444' : last - prec < 0 ? '#22c55e' : '#94a3b8'
  const ln = pts.map((d, i) => `${xs[i].toFixed(1)},${Y(d.p).toFixed(1)}`).join(' ')
  const ar = `${xs[0].toFixed(1)},${h - 1} ${ln} ${xs[xs.length - 1].toFixed(1)},${h - 1}`

  return { line: ln, area: ar, refY: Y(prec), color: c }
})
</script>

<style scoped>
.spark-fluid { display: block; width: 100%; min-width: 0; }
.spark-fixed { flex-shrink: 0; }
</style>
