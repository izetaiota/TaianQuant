<template>
  <CockpitPanel title="公有云 Token 消耗" icon="ri-cpu-line" accent="#a78bfa" body-class="or-body">
    <template #right>
      <div class="or-ctl">
        <div class="or-seg">
          <button :class="{ on: agg === 'day' }" @click="agg = 'day'">日</button>
          <button :class="{ on: agg === 'week' }" @click="setWeek">周</button>
        </div>
        <div class="or-seg">
          <button :class="{ on: mode === 'vendor' }" @click="mode = 'vendor'">厂商</button>
          <button :class="{ on: mode === 'country' }" @click="mode = 'country'">中美</button>
        </div>
        <button
          v-for="r in RANGES"
          :key="r"
          class="or-rbtn"
          :class="{ on: range === r, off: aggOff(r) }"
          :disabled="aggOff(r)"
          @click="range = r"
        >{{ r }}</button>
      </div>
    </template>
    <div class="or">
      <AsyncContent :loading="loading" :error="error" :empty="!loading && !error && (data?.length ?? 0) === 0" empty-message="暂无数据（需配置 OPENROUTER_API_KEY）" @retry="refresh">
        <div ref="boxRef" class="or-box">
          <template v-if="chart">
            <div class="or-legend">
              <span v-for="a in chart.areas" :key="a.name" class="or-leg">
                <i :style="{ background: vendorColor(a.name) }" />{{ a.name }}
              </span>
            </div>
            <div class="or-stats">
              <span class="or-last">{{ fmtT(chart.last) }}</span>
              <span :class="chart.chg >= 0 ? 'up' : 'down'">
                {{ chart.chg >= 0 ? '↑' : '↓' }} {{ pctLabel(chart.chgPct) }}
              </span>
              <span class="dim">{{ agg === 'week' ? '周均' : '日均' }} {{ fmtT(Math.round(chart.avg)) }}</span>
              <span class="dim">{{ agg === 'week' ? '周增速' : '日增速' }} {{ rateLabel(chart.dailyRate) }}</span>
              <span class="dim">近{{ agg === 'week' ? '4周' : '7日' }} {{ fmtT(Math.round(chart.avg7)) }}/{{ agg === 'week' ? '周' : '日' }}</span>
            </div>
            <svg
              ref="svgRef"
              :width="chart.W"
              :height="chart.H - 36"
              class="or-svg"
              @mouseleave="hover = null; hoverLayer = null"
              @mousemove="onMove"
            >
              <line v-for="(t, i) in chart.yTicks" :key="'g' + i" :x1="chart.PL" :y1="t.y" :x2="chart.W - chart.PR" :y2="t.y" stroke="#1e293b" stroke-width="0.5" />
              <line v-if="hover != null" :x1="chart.X(hover)" y1="8" :x2="chart.X(hover)" :y2="chart.H - 36 - 4" stroke="rgba(148,163,184,0.6)" stroke-width="0.8" stroke-dasharray="3 3" />
              <path
                v-for="a in chart.areas"
                :key="a.name"
                :d="a.d"
                :fill="vendorColor(a.name)"
                :opacity="hoverLayer == null || hoverLayer === a.name ? 1 : 0.25"
                style="transition: opacity 0.15s"
                @mouseenter="hoverLayer = a.name"
                @mouseleave="hoverLayer = null"
              />
              <template v-for="(xl, i) in chart.xLabels" :key="'x' + i">
                <line :x1="xl.x" y1="8" :x2="xl.x" :y2="chart.H - 36 - 4" stroke="rgba(148,163,184,0.15)" stroke-width="0.5" />
                <text :x="xl.x" :y="chart.H - 52" text-anchor="middle" fill="#94a3b8" font-size="9" font-family="monospace">{{ xl.label }}</text>
              </template>
              <text v-for="(t, i) in chart.yTicks" :key="'yt' + i" :x="chart.PL - 4" :y="t.y + 3" text-anchor="end" fill="#64748b" font-size="8" font-family="monospace">{{ fmtT(Math.round(t.v)) }}</text>
              <circle v-if="hover != null" :cx="chart.X(hover)" :cy="chart.Y(chart.stacked[hover].total)" r="2.5" fill="#a78bfa" />
            </svg>
            <div v-if="hover != null && chart.stacked[hover]" class="or-tip" :style="tipStyle">
              <div class="or-tip-h">
                <span>{{ chart.stacked[hover].date }}</span>
                <span class="mono">{{ fmtT(chart.stacked[hover].total) }}</span>
              </div>
              <div class="or-tip-b">
                <template v-for="v in chart.ord" :key="v">
                  <div v-if="rowVal(v) > 0" class="or-tip-r">
                    <i :style="{ background: vendorColor(v) }" />
                    <span class="name">{{ v }}</span>
                    <span class="mono val">{{ fmtT(rowVal(v)) }}</span>
                    <span class="mono pct">{{ rowPct(v).toFixed(1) }}%</span>
                  </div>
                </template>
              </div>
            </div>
          </template>
          <div v-else class="or-empty">暂无数据</div>
        </div>
        <div class="or-foot"><span>数据: OpenRouter Rankings API</span><span>日更新</span></div>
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
import { computeOrChart, aggregateWeekly, vendorColor, fmtT, RANGE_DAYS } from '../lib/ai-chart'

type Range = '7d' | '14d' | '30d' | '60d' | '180d' | '1y'
const RANGES: Range[] = ['7d', '14d', '30d', '60d', '180d', '1y']

const range = ref<Range>('30d')
const mode = ref<'vendor' | 'country'>('vendor')
const agg = ref<'day' | 'week'>('day')
const hover = ref<number | null>(null)
const hoverLayer = ref<string | null>(null)

const { data, loading, error, refresh } = usePolling(() => api.openRouterUsage(), POLL.AA_MODELS)
const { boxRef, size } = useElementSize()
const svgRef = ref<SVGSVGElement | null>(null)

const aggOff = (r: Range) => agg.value === 'week' && (r === '7d' || r === '14d')
function setWeek() {
  agg.value = 'week'
  if (range.value === '7d' || range.value === '14d') range.value = '30d'
}

const sliced = computed(() => {
  if (!data.value || data.value.length === 0) return []
  const days = data.value.slice(-RANGE_DAYS[range.value])
  return agg.value === 'week' ? aggregateWeekly(JSON.parse(JSON.stringify(days))) : days
})

const chart = computed(() => computeOrChart(data.value || [], sliced.value, mode.value, { w: size.w, h: size.h }))

const pctLabel = (p: number) => (p > 0.01 || p < -0.01 ? `${p > 0 ? '+' : ''}${p.toFixed(1)}%` : '0%')
const rateLabel = (r: number) => (r > 0.001 ? `+${r.toFixed(2)}%` : `${r.toFixed(2)}%`)

const rowVal = (v: string) => {
  if (hover.value == null || !chart.value) return 0
  const s = chart.value.stacked[hover.value]
  return v === '其他' ? s.other : (s.m[v] || 0)
}
const rowPct = (v: string) => {
  if (hover.value == null || !chart.value) return 0
  const s = chart.value.stacked[hover.value]
  return s.total > 0 ? (rowVal(v) / s.total) * 100 : 0
}

const tipStyle = computed(() => {
  if (hover.value == null || !chart.value) return {}
  const left = Math.min(Math.max(chart.value.X(hover.value) - 75, 4), chart.value.W - 160)
  return { left: `${left}px`, top: '4px' }
})

function onMove(e: MouseEvent) {
  const rect = svgRef.value?.getBoundingClientRect()
  if (!rect || !chart.value) return
  const z = parseFloat(getComputedStyle(e.currentTarget as Element).getPropertyValue('--tv-zoom') || '1') || 1
  const mx = (e.clientX - rect.left) / z
  const n = chart.value.stacked.length
  const i = Math.round(((mx - chart.value.PL) / (chart.value.W - chart.value.PL - chart.value.PR)) * (n - 1))
  hover.value = i >= 0 && i < n ? i : null
}
</script>

<style scoped>
:deep(.or-body) { padding: 8px; padding-top: 4px; display: flex; flex-direction: column; }
.or { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.or-box { position: relative; display: flex; min-height: 0; flex: 1; flex-direction: column; }
.or-svg { display: block; flex: 1; overflow: visible; }
.or-empty { display: flex; height: 100%; align-items: center; justify-content: center; font-size: 11px; color: #475569; }
.or-legend { display: flex; flex-shrink: 0; flex-wrap: wrap; gap: 1px 12px; padding-bottom: 4px; font-size: 9px; color: #94a3b8; }
.or-leg { display: flex; align-items: center; gap: 4px; }
.or-leg i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; }
.or-stats { display: flex; flex-shrink: 0; align-items: baseline; gap: 12px; padding-bottom: 4px; font-size: 10px; }
.or-last { font-weight: 600; color: #e2e8f0; }
.or-stats .up { color: #34d399; } .or-stats .down { color: #f87171; }
.or-stats .dim { color: #64748b; }
.or-foot { display: flex; justify-content: space-between; padding-top: 4px; font-size: 9px; color: #475569; }
.or-tip { pointer-events: none; position: absolute; z-index: 10; min-width: 150px; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; background: rgba(10, 18, 32, 0.95); padding: 6px; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.5); }
.or-tip-h { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 4px; font-size: 10px; }
.or-tip-h span:first-child { font-weight: 600; color: #e2e8f0; }
.or-tip-h .mono { color: #94a3b8; font-variant-numeric: tabular-nums; }
.or-tip-b { max-height: 130px; overflow-y: auto; }
.or-tip-r { display: flex; align-items: center; gap: 6px; font-size: 9px; line-height: 12px; }
.or-tip-r i { display: inline-block; width: 6px; height: 6px; flex-shrink: 0; border-radius: 50%; }
.or-tip-r .name { width: 56px; flex-shrink: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #94a3b8; }
.or-tip-r .val { margin-left: auto; color: #e2e8f0; font-variant-numeric: tabular-nums; }
.or-tip-r .pct { width: 36px; text-align: right; color: #64748b; font-variant-numeric: tabular-nums; }
.or-ctl { display: flex; align-items: center; gap: 4px; }
.or-seg { display: flex; gap: 2px; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; padding: 2px; }
.or-seg button, .or-rbtn { border: none; background: transparent; border-radius: 3px; padding: 2px 6px; font-size: 10px; color: #64748b; cursor: pointer; transition: all 0.15s; }
.or-seg button.on, .or-rbtn.on { background: rgba(139, 92, 246, 0.2); color: #c4b5fd; }
.or-seg button:hover, .or-rbtn:hover { color: #cbd5e1; }
.or-rbtn { font-weight: 500; }
.or-rbtn.off { color: #334155; cursor: not-allowed; }
</style>
