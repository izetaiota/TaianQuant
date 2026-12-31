<template>
  <aside v-if="visible" class="rw-panel">
    <div class="rw-header">
      <div class="rw-title-wrap">
        <Icon icon="ri:candlestick-chart-line" class="rw-title-icon" />
        <div class="rw-title-text">
          <div class="rw-name">
            <span>{{ stock ? `${stock.name} (${stock.ts_code})` : '交互式研判工作区' }}</span>
          </div>
          <div class="rw-sub">点击 K 线或结构标签，自动填充精确日期与点位提问</div>
        </div>
      </div>
      <div class="rw-header-actions">
        <button
          v-if="stock"
          class="rw-icon-btn"
          title="刷新行研数据"
          :disabled="loading"
          @click="loadData"
        >
          <Icon :icon="loading ? 'ri:loader-4-line' : 'ri:refresh-line'" :class="{ spin: loading }" />
        </button>
        <button class="rw-icon-btn" title="收起工作区" @click="$emit('close')">
          <Icon icon="ri:close-line" />
        </button>
      </div>
    </div>

    <div v-if="!stock" class="rw-empty">
      <Icon icon="ri:stock-line" class="rw-empty-icon" />
      <p>在下方输入框输入 <code>@</code> 关联一只 A 股标的，即可同步展示 K 线、因果支撑阻力与 CYQ 筹码摘要。</p>
    </div>

    <div v-else class="rw-body">
      <!-- 模式切换 & 状态摘要 -->
      <div class="rw-toolbar">
        <div class="rw-mode-group">
          <button
            class="rw-mode-btn"
            :class="{ active: pickMode === 'single' }"
            @click="switchMode('single')"
          >
            单日K线点选
          </button>
          <button
            class="rw-mode-btn"
            :class="{ active: pickMode === 'range' }"
            @click="switchMode('range')"
          >
            区间两点对比
          </button>
        </div>
        <span v-if="structure?.available && structure.structure_state_label" class="rw-state-badge">
          {{ structure.structure_state_label }} · {{ structure.confirm_label || '暂定' }}
          <template v-if="structure.timeframe_reconciliation">
            · {{ structure.timeframe_reconciliation.label }}
          </template>
        </span>
      </div>

      <div v-if="pickMode === 'range'" class="rw-range-hint">
        <template v-if="rangeStart">
          <span>起点已选: <b>{{ rangeStart.trade_date }}</b>（收盘 {{ fmtPrice(rangeStart.close) }}），请点击终点 K 线</span>
          <button class="rw-link-btn" @click="rangeStart = null">重置</button>
        </template>
        <template v-else>
          <span>依次点击图表中两根 K 线，即可生成区间涨跌与结构对比分析提问</span>
        </template>
      </div>

      <!-- K 线图区域 -->
      <div class="rw-chart-card">
        <div v-if="loading && bars.length === 0" class="rw-chart-loading">
          <Icon icon="ri:loader-4-line" class="spin" />
          <span>加载日线与因果结构中...</span>
        </div>
        <div v-else-if="errorMsg && bars.length === 0" class="rw-chart-loading is-err">
          <span>{{ errorMsg }}</span>
        </div>
        <div ref="chartRef" class="rw-chart-box" />
      </div>

      <!-- 因果结构 / CYQ / 空间风险比 快捷引用 -->
      <div v-if="structure?.available" class="rw-section">
        <div class="rw-section-title">因果结构与风控坐标（点击填入提问）</div>
        <div class="rw-pills">
          <button
            v-if="structure.support_zone || structure.resistance_zone"
            class="rw-pill"
            @click="emitStructurePrompt"
          >
            <div class="rw-pill-head">
              <span>支撑 / 阻力箱体</span>
              <Icon icon="ri:sparkling-2-line" />
            </div>
            <div class="rw-pill-val">
              支撑 {{ fmtZone(structure.support_zone) }} · 阻力 {{ fmtZone(structure.resistance_zone) }}
            </div>
            <div v-if="structure.box_pos_pct != null" class="rw-pill-meta">
              箱体分位 {{ structure.box_pos_pct.toFixed(1) }}% · 失效基准 {{ fmtPrice(structure.invalidation_ref) }}
            </div>
          </button>

          <button
            v-if="structure.cyq"
            class="rw-pill"
            @click="emitCyqPrompt"
          >
            <div class="rw-pill-head">
              <span>CYQ 筹码分布</span>
              <Icon icon="ri:bar-chart-horizontal-line" />
            </div>
            <div class="rw-pill-val">
              获利盘 {{ structure.cyq.benefit_part.toFixed(1) }}% · 均成本 {{ structure.cyq.avg_cost.toFixed(2) }}
            </div>
            <div class="rw-pill-meta">
              90%集中度 {{ structure.cyq.conc_90_pct.toFixed(1) }}% ({{ structure.cyq.cost_90_low.toFixed(2) }}~{{ structure.cyq.cost_90_high.toFixed(2) }})
            </div>
          </button>

          <button
            v-if="structure.space_risk_ratio != null || structure.max_entry_price != null"
            class="rw-pill"
            @click="emitSpaceRiskPrompt"
          >
            <div class="rw-pill-head">
              <span>空间风险比与仓位上限</span>
              <Icon icon="ri:scales-3-line" />
            </div>
            <div class="rw-pill-val">
              空间/风险比 {{ fmtNum(structure.space_risk_ratio, 2) }} · 建议买入上限 {{ fmtPrice(structure.max_entry_price) }}
            </div>
            <div class="rw-pill-meta">
              上一重阻力 {{ fmtPrice(structure.next_resistance_lower) }} · 100股风险额 {{ fmtNum(structure.max_shares_100, 0) }} 股
            </div>
          </button>

          <button
            v-if="structure.unfilled_gaps && structure.unfilled_gaps.length > 0"
            class="rw-pill"
            @click="emitGapsPrompt"
          >
            <div class="rw-pill-head">
              <span>未补缺口（{{ structure.unfilled_gaps.length }} 处）</span>
              <Icon icon="ri:split-cells-vertical" />
            </div>
            <div class="rw-pill-val">
              最近: {{ structure.unfilled_gaps[0].date }} {{ structure.unfilled_gaps[0].direction === 'up' ? '向上' : '向下' }}
              [{{ structure.unfilled_gaps[0].lower.toFixed(2) }}, {{ structure.unfilled_gaps[0].upper.toFixed(2) }}]
            </div>
          </button>
        </div>
      </div>

      <!-- 最近选中的 K 线明细 -->
      <div v-if="selectedBar" class="rw-selected-card">
        <div class="rw-selected-head">
          <span>已引用 {{ selectedBar.trade_date }} K 线</span>
          <span :class="(selectedBar.pct_chg ?? 0) >= 0 ? 'is-up' : 'is-down'">
            {{ (selectedBar.pct_chg ?? 0) >= 0 ? '+' : '' }}{{ fmtNum(selectedBar.pct_chg, 2) }}%
          </span>
        </div>
        <div class="rw-selected-grid">
          <span>开 {{ fmtPrice(selectedBar.open) }}</span>
          <span>高 {{ fmtPrice(selectedBar.high) }}</span>
          <span>低 {{ fmtPrice(selectedBar.low) }}</span>
          <span>收 {{ fmtPrice(selectedBar.close) }}</span>
        </div>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { echarts } from '@/plugins/echarts'
import { Icon } from '@iconify/vue'
import {
  fetchStockDaily,
  fetchStockStructure,
  type StockDaily,
  type StockStructureSnapshot,
} from '@/api/quant'
import type { AttachedStock } from './ChatComposer.vue'

const props = defineProps<{
  visible: boolean
  stock: AttachedStock | null
}>()

const emit = defineEmits<{
  close: []
  'fill-prompt': [prompt: string]
}>()

const loading = ref(false)
const errorMsg = ref('')
const bars = ref<StockDaily[]>([])
const structure = ref<StockStructureSnapshot | null>(null)
const pickMode = ref<'single' | 'range'>('single')
const selectedBar = ref<StockDaily | null>(null)
const rangeStart = ref<StockDaily | null>(null)

const chartRef = ref<HTMLElement | null>(null)
let chartInst: echarts.ECharts | null = null
let resizeObserver: ResizeObserver | null = null

function fmtPrice(v: number | null | undefined) {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(2) : '--'
}

function fmtNum(v: number | null | undefined, digits = 2) {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : '--'
}

function fmtZone(z: { lower: number; upper: number } | null | undefined) {
  if (!z) return '--'
  return `${z.lower.toFixed(2)}~${z.upper.toFixed(2)}`
}

function switchMode(mode: 'single' | 'range') {
  pickMode.value = mode
  rangeStart.value = null
}

function calcMa(values: (number | null)[], period: number): (number | null)[] {
  const out: (number | null)[] = []
  for (let i = 0; i < values.length; i++) {
    if (i < period - 1) {
      out.push(null)
      continue
    }
    let sum = 0
    let ok = true
    for (let j = 0; j < period; j++) {
      const v = values[i - j]
      if (v == null) {
        ok = false
        break
      }
      sum += v
    }
    out.push(ok ? Number((sum / period).toFixed(2)) : null)
  }
  return out
}

function renderChart() {
  if (!chartRef.value || bars.value.length === 0) return
  if (!chartInst) {
    chartInst = echarts.init(chartRef.value)
    chartInst.on('click', (params: any) => {
      if (typeof params.dataIndex !== 'number') return
      const bar = bars.value[params.dataIndex]
      if (!bar) return
      handleBarClick(bar)
    })
  }

  const dates = bars.value.map((b) => b.trade_date)
  const ohlc = bars.value.map((b) => [b.open ?? 0, b.close ?? 0, b.low ?? 0, b.high ?? 0])
  const closes = bars.value.map((b) => b.close)
  const ma5 = calcMa(closes, 5)
  const ma20 = calcMa(closes, 20)

  const markLines: any[] = []
  const st = structure.value
  if (st?.available) {
    if (st.resistance_zone?.upper != null) {
      markLines.push({
        yAxis: st.resistance_zone.upper,
        name: '阻力上沿',
        lineStyle: { color: '#ef4444', type: 'dashed', width: 1 },
        label: { formatter: `阻力 ${st.resistance_zone.upper.toFixed(2)}`, color: '#ef4444', fontSize: 10, position: 'insideEndTop' },
      })
    }
    if (st.support_zone?.lower != null) {
      markLines.push({
        yAxis: st.support_zone.lower,
        name: '支撑下沿',
        lineStyle: { color: '#16a34a', type: 'dashed', width: 1 },
        label: { formatter: `支撑 ${st.support_zone.lower.toFixed(2)}`, color: '#16a34a', fontSize: 10, position: 'insideEndBottom' },
      })
    }
    if (st.cyq?.avg_cost != null) {
      markLines.push({
        yAxis: st.cyq.avg_cost,
        name: 'CYQ均成本',
        lineStyle: { color: '#f59e0b', type: 'dotted', width: 1.5 },
        label: { formatter: `均成本 ${st.cyq.avg_cost.toFixed(2)}`, color: '#d97706', fontSize: 10, position: 'insideStartTop' },
      })
    }
    if (st.invalidation_ref != null) {
      markLines.push({
        yAxis: st.invalidation_ref,
        name: '失效基准',
        lineStyle: { color: '#64748b', type: 'dashed', width: 1 },
        label: { formatter: `失效 ${st.invalidation_ref.toFixed(2)}`, color: '#475569', fontSize: 10, position: 'insideStartBottom' },
      })
    }
  }

  chartInst.setOption(
    {
      animation: false,
      grid: { left: 48, right: 16, top: 24, bottom: 26 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'cross' },
        backgroundColor: 'rgba(15, 23, 42, 0.92)',
        borderWidth: 0,
        textStyle: { color: '#f8fafc', fontSize: 11.5 },
        formatter: (items: any) => {
          const idx = items?.[0]?.dataIndex
          const b = typeof idx === 'number' ? bars.value[idx] : null
          if (!b) return ''
          const chg = b.pct_chg != null ? `${b.pct_chg >= 0 ? '+' : ''}${b.pct_chg.toFixed(2)}%` : '--'
          return [
            `<div style="font-weight:600;margin-bottom:3px">${b.trade_date} (${chg})</div>`,
            `开 ${fmtPrice(b.open)} · 高 ${fmtPrice(b.high)}<br/>低 ${fmtPrice(b.low)} · 收 ${fmtPrice(b.close)}`,
            `<div style="color:#93c5fd;margin-top:3px">点击引用此 K 线提问</div>`,
          ].join('')
        },
      },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: true,
        axisLine: { lineStyle: { color: '#e2e8f0' } },
        axisLabel: { color: '#64748b', fontSize: 10 },
      },
      yAxis: {
        scale: true,
        splitLine: { lineStyle: { color: '#f1f5f9' } },
        axisLabel: { color: '#64748b', fontSize: 10 },
      },
      series: [
        {
          name: '日K',
          type: 'candlestick',
          data: ohlc,
          itemStyle: {
            color: '#ef4444',
            color0: '#16a34a',
            borderColor: '#ef4444',
            borderColor0: '#16a34a',
          },
          markLine: markLines.length
            ? { symbol: ['none', 'none'], silent: true, data: markLines }
            : undefined,
        },
        {
          name: 'MA5',
          type: 'line',
          data: ma5,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.2, color: '#3b82f6' },
        },
        {
          name: 'MA20',
          type: 'line',
          data: ma20,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.2, color: '#8b5cf6' },
        },
      ],
    },
    true,
  )
}

function handleBarClick(bar: StockDaily) {
  if (!props.stock) return
  selectedBar.value = bar
  const label = `${props.stock.ts_code}（${props.stock.name}）`

  if (pickMode.value === 'single') {
    const chg = bar.pct_chg != null ? `${bar.pct_chg >= 0 ? '+' : ''}${bar.pct_chg.toFixed(2)}%` : '--'
    const structPart = structure.value?.available
      ? `；当前参考支撑 ${fmtZone(structure.value.support_zone)}、阻力 ${fmtZone(structure.value.resistance_zone)}、CYQ 均成本 ${fmtPrice(structure.value.cyq?.avg_cost)}`
      : ''
    emit(
      'fill-prompt',
      `请结合 ${label} 在 ${bar.trade_date} 的 K 线表现（开 ${fmtPrice(bar.open)} / 高 ${fmtPrice(bar.high)} / 低 ${fmtPrice(bar.low)} / 收 ${fmtPrice(bar.close)}，涨跌幅 ${chg}${structPart}），诊断当日前后量价结构与当下可执行的风控位置。`,
    )
    return
  }

  if (!rangeStart.value) {
    rangeStart.value = bar
    return
  }

  const a = rangeStart.value
  const b = bar
  const [startBar, endBar] = a.trade_date <= b.trade_date ? [a, b] : [b, a]
  rangeStart.value = null
  const slice = bars.value.filter((x) => x.trade_date >= startBar.trade_date && x.trade_date <= endBar.trade_date)
  const highs = slice.map((x) => x.high).filter((v): v is number => v != null)
  const lows = slice.map((x) => x.low).filter((v): v is number => v != null)
  const maxHigh = highs.length ? Math.max(...highs) : endBar.high
  const minLow = lows.length ? Math.min(...lows) : startBar.low
  const retPct =
    startBar.close && endBar.close && startBar.close > 0
      ? (((endBar.close - startBar.close) / startBar.close) * 100).toFixed(2)
      : '--'
  emit(
    'fill-prompt',
    `请复盘 ${label} 在区间 [${startBar.trade_date} -> ${endBar.trade_date}]（共 ${slice.length} 个交易日）的走势：起点收 ${fmtPrice(startBar.close)}，终点收 ${fmtPrice(endBar.close)}，区间涨跌幅 ${retPct}%，区间最高 ${fmtPrice(maxHigh)}、最低 ${fmtPrice(minLow)}。结合当前结构状态（${structure.value?.structure_state_label || '常规'}），判断后续延续性或换手承压风险。`,
  )
}

function emitStructurePrompt() {
  if (!props.stock || !structure.value) return
  const st = structure.value
  emit(
    'fill-prompt',
    `基于 ${props.stock.ts_code}（${props.stock.name}）截止 ${st.trade_date || '最新'} 的因果结构快照（状态：${st.structure_state_label || '--'}，收盘 ${fmtPrice(st.last_close)}，支撑 ${fmtZone(st.support_zone)}，阻力 ${fmtZone(st.resistance_zone)}，箱体分位 ${fmtNum(st.box_pos_pct, 1)}%，失效基准 ${fmtPrice(st.invalidation_ref)}），请给出多空推演与触发条件。`,
  )
}

function emitCyqPrompt() {
  if (!props.stock || !structure.value?.cyq) return
  const c = structure.value.cyq
  emit(
    'fill-prompt',
    `请解读 ${props.stock.ts_code}（${props.stock.name}）的 CYQ 筹码分布特征：当前获利盘 ${c.benefit_part.toFixed(1)}%，市场均成本 ${c.avg_cost.toFixed(2)}，70% 筹码集中度 ${c.conc_70_pct.toFixed(1)}%（[${c.cost_70_low.toFixed(2)}, ${c.cost_70_high.toFixed(2)}]），90% 筹码集中度 ${c.conc_90_pct.toFixed(1)}%。上方套牢阻力与主峰支撑各自意味着什么？`,
  )
}

function emitSpaceRiskPrompt() {
  if (!props.stock || !structure.value) return
  const st = structure.value
  emit(
    'fill-prompt',
    `针对 ${props.stock.ts_code}（${props.stock.name}）当前空间风险测算（空间/风险比 ${fmtNum(st.space_risk_ratio, 2)}，建议买入上限 ${fmtPrice(st.max_entry_price)}，上一重阻力 ${fmtPrice(st.next_resistance_lower)}，失效基准 ${fmtPrice(st.invalidation_ref)}，单笔风险限额建议股数 ${fmtNum(st.max_shares_100, 0)} 股），评估当前盈亏比是否值得入场及分批计划。`,
  )
}

function emitGapsPrompt() {
  if (!props.stock || !structure.value?.unfilled_gaps?.length) return
  const gapsText = structure.value.unfilled_gaps
    .slice(0, 3)
    .map((g) => `${g.date} ${g.direction === 'up' ? '向上' : '向下'}[${g.lower.toFixed(2)}~${g.upper.toFixed(2)}]`)
    .join('、')
  emit(
    'fill-prompt',
    `${props.stock.ts_code}（${props.stock.name}）目前存在未回补缺口：${gapsText}。请结合近期 K 线判断这些缺口属于突破型还是普通震荡缺口，回踩确认如何应对？`,
  )
}

async function loadData() {
  if (!props.stock) return
  const code = props.stock.ts_code
  loading.value = true
  errorMsg.value = ''
  selectedBar.value = null
  rangeStart.value = null

  try {
    const [dailyRes, structRes] = await Promise.allSettled([
      fetchStockDaily(code, { limit: 90 }),
      fetchStockStructure(code, { limit: 180 }),
    ])

    if (dailyRes.status === 'fulfilled') {
      const items = [...(dailyRes.value?.items || [])]
      items.sort((a, b) => a.trade_date.localeCompare(b.trade_date))
      bars.value = items
    } else {
      bars.value = []
      errorMsg.value = '暂未拉取到该标的日线数据，可先在数据中心同步日线。'
    }

    structure.value = structRes.status === 'fulfilled' ? structRes.value : null

    await nextTick()
    renderChart()
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.stock?.ts_code, props.visible] as const,
  ([code, vis]) => {
    if (vis && code) {
      loadData()
    }
  },
  { immediate: true },
)

onMounted(() => {
  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => {
      chartInst?.resize()
    })
    if (chartRef.value) resizeObserver.observe(chartRef.value)
  }
})

watch(chartRef, (el) => {
  if (el && resizeObserver) {
    resizeObserver.observe(el)
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  chartInst?.dispose()
  chartInst = null
})
</script>

<style lang="scss" scoped>
.rw-panel {
  width: 420px;
  flex-shrink: 0;
  border-left: 1px solid #eef0f3;
  background: #fbfcfd;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.rw-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  border-bottom: 1px solid #eef0f3;
  background: #fff;
  gap: 8px;
}

.rw-title-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.rw-title-icon {
  font-size: 18px;
  color: #4f46e5;
  flex-shrink: 0;
}

.rw-title-text {
  min-width: 0;
}

.rw-name {
  font-size: 13.5px;
  font-weight: 600;
  color: #0f172a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.rw-sub {
  font-size: 11px;
  color: #64748b;
  margin-top: 1px;
}

.rw-header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.rw-icon-btn {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: #64748b;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;

  &:hover:not(:disabled) {
    background: #f1f5f9;
    color: #0f172a;
  }

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
}

.rw-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 28px 22px;
  text-align: center;
  color: #64748b;
  font-size: 12.5px;
  line-height: 1.6;

  .rw-empty-icon {
    font-size: 32px;
    color: #94a3b8;
    margin-bottom: 10px;
  }

  code {
    background: #e2e8f0;
    color: #0f172a;
    padding: 1px 6px;
    border-radius: 4px;
    font-weight: 600;
  }
}

.rw-body {
  flex: 1;
  overflow-y: auto;
  padding: 12px 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rw-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.rw-mode-group {
  display: inline-flex;
  background: #e2e8f0;
  border-radius: 8px;
  padding: 2px;
}

.rw-mode-btn {
  border: none;
  background: transparent;
  font-size: 11.5px;
  padding: 4px 9px;
  border-radius: 6px;
  color: #475569;
  cursor: pointer;
  transition: all 0.15s;

  &.active {
    background: #fff;
    color: #0f172a;
    font-weight: 600;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
  }
}

.rw-state-badge {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #eef2ff;
  color: #4338ca;
  font-weight: 500;
}

.rw-range-hint {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11.5px;
  color: #334155;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  padding: 6px 10px;
}

.rw-link-btn {
  border: none;
  background: transparent;
  color: #2563eb;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0;
}

.rw-chart-card {
  position: relative;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  height: 250px;
  overflow: hidden;
}

.rw-chart-box {
  width: 100%;
  height: 100%;
}

.rw-chart-loading {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 12px;
  color: #64748b;
  background: #fff;
  z-index: 2;

  &.is-err {
    color: #b45309;
    padding: 0 16px;
    text-align: center;
  }
}

.rw-section-title {
  font-size: 11.5px;
  font-weight: 600;
  color: #475569;
  margin-bottom: 6px;
}

.rw-pills {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.rw-pill {
  text-align: left;
  width: 100%;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  padding: 8px 10px;
  cursor: pointer;
  transition: all 0.15s;

  &:hover {
    border-color: #6366f1;
    background: #f8fafc;
    box-shadow: 0 2px 6px rgba(99, 102, 241, 0.08);
  }
}

.rw-pill-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  font-weight: 600;
  color: #4f46e5;
  margin-bottom: 3px;
}

.rw-pill-val {
  font-size: 12px;
  color: #0f172a;
  font-weight: 500;
  line-height: 1.4;
}

.rw-pill-meta {
  font-size: 11px;
  color: #64748b;
  margin-top: 2px;
}

.rw-selected-card {
  background: #fff;
  border: 1px solid #dbeafe;
  border-radius: 9px;
  padding: 8px 10px;
  font-size: 11.5px;
}

.rw-selected-head {
  display: flex;
  justify-content: space-between;
  font-weight: 600;
  color: #1e293b;
  margin-bottom: 4px;

  .is-up { color: #dc2626; }
  .is-down { color: #16a34a; }
}

.rw-selected-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 4px;
  color: #475569;
}

.spin {
  animation: rw-spin 0.9s linear infinite;
}

@keyframes rw-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@media (max-width: 1100px) {
  .rw-panel {
    width: 340px;
  }
}
</style>
