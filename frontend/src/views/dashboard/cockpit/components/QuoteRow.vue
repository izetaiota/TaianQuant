<template>
  <component
    :is="rootEl"
    ref="rootRef"
    class="qr"
    :class="[variantCls, { 'qr-active': active, 'qr-card': variant === 'card', 'qr-clickable': !!onClickable }]"
    @click="onClickable && $emit('click')"
  >
    <span v-if="accent" class="qr-accent" :style="{ background: accent }" />

    <!-- ============ index 变体 ============ -->
    <div v-if="variant === 'index'" class="qr-grid qr-grid-index">
      <div v-if="badge" class="qr-badge qr-rowspan">{{ badge }}</div>
      <div class="qr-name qr-rowspan">
        <span class="qr-nm">{{ name }}</span>
        <span class="qr-sub qr-sub-9">{{ subtitle }}</span>
      </div>
      <div class="qr-spark qr-spark-16">
        <Spark v-if="sp && sp.points.length > 1" :points="sp.points" :prec="sp.prec" :width="120" :height="16" fluid empty-label="—" :session="sp.session || 'ashare'" />
        <span v-else class="qr-dash">——</span>
      </div>
      <span class="qr-price qr-price-12" :style="{ color: p != null ? hexChg(p) : '#475569' }">{{ p != null ? fmtPrice(p) : '—' }}</span>
      <span class="qr-amt">{{ amount || '—' }}</span>
      <span class="qr-pct-pill" :style="pc != null ? pillStyle(pc) : undefined">{{ pc != null ? fmtPct(pc) : '' }}</span>
    </div>

    <!-- ============ compact + basis 变体（现期基差表） ============ -->
    <div v-else-if="variant === 'compact' && basis" class="qr-grid qr-grid-basis">
      <div class="qb-name">
        <span class="qr-nm">{{ name }}</span>
        <span class="qb-sub">{{ subtitle }}</span>
      </div>
      <div class="qb-spark">
        <Spark v-if="sp && sp.points.length > 1" :points="sp.points" :prec="sp.prec" :width="160" :height="20" fluid empty-label="—" :session="sp.session || 'daily'" />
      </div>
      <span class="qb-cell qb-c31"><i>现货</i><b>{{ fmtPrice(basis.spot) }}</b></span>
      <span class="qb-cell qb-c32"><i>期货</i><b class="qb-dim">{{ fmtPrice(basis.futures) }}</b></span>
      <span class="qb-cell qb-c41"><i>基差</i><b :style="{ color: hexChg(basis.basis) }">{{ basis.basis > 0 ? '+' : '' }}{{ fmtPrice(basis.basis) }}</b></span>
      <span class="qb-cell qb-c42"><i>基差率</i><b class="qb-pill" :style="pillStyle(basis.basisPct)">{{ fmtPct(basis.basisPct) }}</b></span>
    </div>

    <!-- ============ compact 变体（商品/现货） ============ -->
    <template v-else-if="variant === 'compact'">
      <span v-if="badge" class="qr-badge">{{ badge }}</span>
      <div class="qr-name-72">
        <div class="qr-nm">{{ name }}</div>
        <div v-if="subtitle" class="qr-sub qr-sub-8">{{ subtitle }}</div>
      </div>
      <span class="qr-price-72" :style="{ color: pc != null ? hexChg(pc) : '#94a3b8' }">{{ p != null ? fmtPrice(p) : '—' }}</span>
      <span class="qr-pct-pill qr-pct-52" :style="pc != null ? pillStyle(pc) : undefined">{{ pc != null ? fmtPct(pc) : '' }}</span>
      <span class="qr-spark-flex">
        <Spark v-if="sp && sp.points.length > 1" :points="sp.points" :prec="sp.prec" :width="120" :height="20" fluid empty-label="—" :session="sp.session || 'ashare'" />
        <span v-else class="qr-dash">——</span>
      </span>
    </template>

    <!-- ============ finance 变体（财报行：leadTop/leadBottom + sparkExtra 槽） ============ -->
    <div v-else-if="isFinance" class="qr-grid qr-grid-fin" :style="{ gridTemplateColumns: finCols }">
      <div v-if="rank != null" class="qr-rank qr-rowspan" :style="{ color: rankColor }">{{ rank }}</div>
      <div v-if="badge" class="qr-badge qr-rowspan">{{ badge }}</div>
      <div v-if="hasLead" class="qr-fin-lead"><slot name="leadTop" /></div>
      <div class="qr-name qr-rowspan">
        <span class="qr-nm">{{ name }}</span>
        <span class="qr-sub">{{ subtitle }}</span>
      </div>
      <div class="qr-spark qr-spark-20">
        <Spark v-if="sp && sp.points.length > 1" :points="sp.points" :prec="sp.prec" :width="160" :height="20" fluid empty-label="—" :session="sp.session || 'ashare'" />
        <span v-else class="qr-dash">——</span>
      </div>
      <span class="qr-fin-stat"><span class="qr-stat-l">价</span><span class="qr-stat-v" :style="{ color: p != null ? hexChg(p) : '#475569', fontWeight: 600 }">{{ p != null ? fmtPrice(p) : '—' }}</span></span>
      <div v-if="hasLead" class="qr-fin-lead"><slot name="leadBottom" /></div>
      <div class="qr-fin-extra"><slot name="sparkExtra" /></div>
      <span class="qr-fin-stat"><span class="qr-stat-l">幅</span><span class="qr-stat-v" :style="{ color: pc != null ? hexChg(pc) : '#475569', fontWeight: 600 }">{{ pc != null ? fmtPct(pc, 2) : '' }}</span></span>
    </div>

    <!-- ============ plain / card 双行 Grid（个股） ============ -->
    <template v-else>
      <div class="qr-grid" :style="{ gridTemplateColumns: gridCols, gridTemplateRows: '20px 16px' }">
        <div v-if="rank != null" class="qr-rank qr-rowspan" :style="{ color: rankColor }">{{ rank }}</div>
        <div v-if="badge" class="qr-badge qr-rowspan">{{ badge }}</div>
        <div class="qr-name qr-rowspan">
          <span class="qr-nm">{{ name }}</span>
          <span class="qr-sub">{{ subtitle }}</span>
        </div>
        <div class="qr-spark qr-spark-20" :style="{ gridColumn: `span ${sparkColSpan}` }">
          <Spark v-if="sp && sp.points.length > 1" :points="sp.points" :prec="sp.prec" :width="160" :height="20" fluid empty-label="—" :session="sp.session || 'ashare'" />
          <span v-else class="qr-dash">——</span>
        </div>

        <!-- 第一行右侧列 -->
        <template v-if="hasFlow || hasAmount">
          <span v-if="hasAmount" class="qr-stat"><span class="qr-stat-l">额</span><span class="qr-stat-v">{{ amount }}</span></span>
          <div v-else />
        </template>
        <span v-if="hasFlow || hasAmount || hasTurnover" class="qr-stat"><span class="qr-stat-l">价</span><span class="qr-stat-v">{{ p != null ? fmtPrice(p) : '—' }}</span></span>
        <div v-if="onRemovable" class="qr-rowspan qr-rm-wrap">
          <button class="qr-rm" title="移除" @click.stop="$emit('remove')">×</button>
        </div>

        <!-- 第二行 -->
        <template v-if="hasFlow">
          <span class="qr-stat"><span class="qr-stat-l">{{ compact ? '净' : '主力净额' }}</span><span class="qr-stat-v" :style="{ color: fl ? hexChg(fl.net) : '#475569', fontWeight: 600 }">{{ fl ? fmtYuan(fl.net) : '—' }}</span></span>
          <div class="qr-ratio">
            <span class="qr-stat-l">{{ compact ? '占' : '净占比' }}</span>
            <span class="qr-bar"><span class="qr-bar-fill" :style="{ width: ratioBar + '%', background: fl && fl.netRatio < 0 ? 'rgba(52,211,153,0.8)' : 'rgba(251,113,133,0.8)' }" /></span>
            <span class="qr-stat-v" :style="{ color: fl ? hexChg(fl.netRatio) : '#475569' }">{{ fl ? fl.netRatio.toFixed(1) + '%' : '—' }}</span>
          </div>
          <span v-if="hasTurnover" class="qr-stat"><span class="qr-stat-l">换</span><span class="qr-stat-v">{{ turnover }}</span></span>
          <div v-else />
          <span class="qr-stat"><span class="qr-stat-l">幅</span><span class="qr-stat-v" :style="{ color: pc != null ? hexChg(pc) : '#475569', fontWeight: 600 }">{{ pc != null ? fmtPct(pc, variant === 'card' ? 1 : 2) : '' }}</span></span>
        </template>
        <template v-else-if="hasAmount || hasTurnover">
          <div />
          <span v-if="hasTurnover" class="qr-stat"><span class="qr-stat-l">换</span><span class="qr-stat-v">{{ turnover }}</span></span>
          <div v-else />
          <span class="qr-stat"><span class="qr-stat-l">幅</span><span class="qr-stat-v" :style="{ color: pc != null ? hexChg(pc) : '#475569', fontWeight: 600 }">{{ pc != null ? fmtPct(pc, variant === 'card' ? 1 : 2) : '' }}</span></span>
        </template>
        <template v-else>
          <div />
          <span class="qr-stat"><span class="qr-stat-l">价</span><span class="qr-stat-v">{{ p != null ? fmtPrice(p) : '—' }}</span></span>
          <span class="qr-stat"><span class="qr-stat-l">幅</span><span class="qr-stat-v" :style="{ color: pc != null ? hexChg(pc) : '#475569', fontWeight: 600 }">{{ pc != null ? fmtPct(pc, 1) : '' }}</span></span>
        </template>
      </div>

      <!-- 行业/概念标签行 -->
      <div v-if="tag || (boards && bd)" class="qr-tags">
        <span v-if="tag" class="qr-tag">{{ tag }}</span>
        <span v-if="boards && bd && (bd.industry || (bd.concepts?.length ?? 0) > 0)" class="qr-boards">
          <span v-if="bd.industry" class="qr-ind">{{ bd.industry }}</span>
          <span v-if="(bd.concepts?.length ?? 0) > 0" class="qr-cpt">{{ bd.industry ? ' · ' : '' }}{{ (bd.concepts ?? []).join('/') }}</span>
        </span>
      </div>
    </template>
  </component>
</template>

<script setup lang="ts">
// 统一行组件
// 覆盖 index / compact / plain(card) 三变体；内部订阅 quoteHub + 分时/资金流/板块
import { ref, computed, onMounted, onBeforeUnmount, watch, shallowRef, useSlots } from 'vue'
import Spark from './Spark.vue'
import { fmtPrice, fmtPct, fmtYuan, hexChg } from '../lib/format'
import { RANK_GOLD, RANK_SILVER, RANK_BRONZE } from '../lib/colors'
import { useQuote } from '../store/quoteHub'
import { type FlowStock } from '../lib/api'
import { fetchBoardsCached, fetchFlowBatched, fetchMinuteBatched } from '../lib/batchHub'

interface StockBoards {
  code: string
  industry: string
  area: string
  concepts: string[]
}

const props = withDefaults(
  defineProps<{
    code: string
    name: string
    price?: number
    pct?: number
    tag?: string
    rank?: number
    amount?: string
    turnover?: string
    spark?: boolean
    boards?: boolean
    flow?: boolean
    variant?: 'index' | 'compact' | 'plain' | 'card'
    active?: boolean
    unit?: string
    sparkData?: { points: { t: string; p: number }[]; prec: number; session?: 'ashare' | 'h24' | 'daily' }
    accent?: string
    badge?: string
    clickable?: boolean
    removable?: boolean
    basis?: { spot: number; futures: number; basis: number; basisPct: number }
  }>(),
  { variant: 'plain' },
)

defineEmits<{ click: []; remove: [] }>()

const COMPACT_WIDTH = 400

const rootRef = ref<HTMLElement | null>(null)
const rowWidth = ref(0)
let ro: ResizeObserver | undefined

const onClickable = computed(() => props.clickable)
const onRemovable = computed(() => props.removable)
const rootEl = computed(() => (props.clickable ? 'button' : 'div'))

// 报价中心订阅
const hub = useQuote(props.code)
const p = computed(() => hub.value?.price ?? props.price)
const pc = computed(() => hub.value?.pct ?? props.pct)

// 分时（spark 且无外部 sparkData 时拉取）
const minute = shallowRef<{ points: { t: string; p: number }[]; prec: number; session?: 'ashare' | 'h24' | 'daily' } | null>(null)
const fl = shallowRef<FlowStock | null>(null)
const bd = shallowRef<StockBoards | null>(null)
let minTimer: number | undefined
let flowTimer: number | undefined

const sp = computed(() => props.sparkData ?? (props.spark && minute.value ? minute.value : null))

const compact = computed(() => rowWidth.value > 0 && rowWidth.value < COMPACT_WIDTH)
const hasFlow = computed(() => props.flow && !!fl.value)
const hasAmount = computed(() => !!props.amount)
const hasTurnover = computed(() => !!props.turnover)
const ratioBar = computed(() => (fl.value ? Math.min(100, Math.abs(fl.value.netRatio) * 2) : 0))
const subtitle = computed(() => props.unit ?? props.code)

const rankColor = computed(() => {
  if (props.rank == null) return '#64748b'
  return props.rank <= 3 ? [RANK_GOLD, RANK_SILVER, RANK_BRONZE][props.rank - 1] : '#64748b'
})

const variantCls = computed(() => `qr-${props.variant}`)

// finance 变体：plain 且提供 leadTop/sparkExtra 槽时启用（财报面板行）
const slots = useSlots()
const hasLead = computed(() => !!slots.leadTop)
const isFinance = computed(() => props.variant === 'plain' && (!!slots.leadTop || !!slots.sparkExtra))
const finCols = computed(() => {
  const prefix = (props.rank != null ? 'auto ' : '') + (props.badge ? 'auto ' : '')
  return `${prefix}${hasLead.value ? '40px ' : ''}72px minmax(0,1fr) 68px`
})

// plain/card 网格列
const nameW = computed(() => (props.variant === 'card' ? '56px' : '72px'))
const gridCols = computed(() => {
  const prefix = (props.rank != null ? 'auto ' : '') + (props.badge ? 'auto ' : '')
  const suffix = props.removable ? ' auto' : ''
  const last = props.variant === 'card' ? '64px' : '72px'
  if (hasFlow.value) return `${prefix}${nameW.value} minmax(0,1fr) minmax(0,1fr) ${hasAmount.value ? '64px' : '0px'} ${last}${suffix}`
  if (hasAmount.value || hasTurnover.value) return `${prefix}${nameW.value} minmax(0,1fr) 64px ${last}${suffix}`
  return `${prefix}${nameW.value} minmax(0,1fr) 72px 66px${suffix}`
})
const sparkColSpan = computed(() => (hasFlow.value ? 2 : hasAmount.value || hasTurnover.value ? 1 : 3))

function pillStyle(v: number) {
  if (v > 0) return { background: 'rgba(244,63,94,0.15)', color: '#fda4af' }
  if (v < 0) return { background: 'rgba(16,185,129,0.15)', color: '#6ee7b7' }
  return { background: 'rgba(100,116,139,0.15)', color: '#cbd5e1' }
}

async function loadMinute() {
  if (!props.code || !props.spark || props.sparkData || document.hidden) return
  try {
    const m = await fetchMinuteBatched(props.code)
    if (m) minute.value = { points: m.points, prec: m.prec }
  } catch {
    /* ignore */
  }
}
async function loadFlow() {
  if (!props.code || !props.flow || document.hidden) return
  try {
    fl.value = await fetchFlowBatched(props.code)
  } catch {
    /* ignore */
  }
}
async function loadBoards() {
  if (!props.code || !props.boards) return
  try {
    bd.value = await fetchBoardsCached(props.code)
  } catch {
    /* ignore */
  }
}

onMounted(() => {
  if (props.flow && rootRef.value) {
    ro = new ResizeObserver((entries) => (rowWidth.value = entries[0].contentRect.width))
    ro.observe(rootRef.value)
  }
  loadMinute()
  loadFlow()
  loadBoards()
  if (props.spark && !props.sparkData) minTimer = window.setInterval(loadMinute, 60000)
  if (props.flow) flowTimer = window.setInterval(loadFlow, 30000)
})
onBeforeUnmount(() => {
  ro?.disconnect()
  if (minTimer) window.clearInterval(minTimer)
  if (flowTimer) window.clearInterval(flowTimer)
})

watch(() => props.code, () => {
  minute.value = null
  fl.value = null
  bd.value = null
  loadMinute()
  loadFlow()
  loadBoards()
})
</script>

<style scoped>
.qr {
  position: relative;
  display: block;
  width: 100%;
  border: none;
  background: transparent;
  border-radius: 4px;
  padding: 4px 8px;
  text-align: left;
  color: inherit;
  transition: background 0.15s, box-shadow 0.15s;
}
.qr-clickable { cursor: pointer; }
.qr-index { padding: 2px 6px; }
.qr-compact { display: flex; align-items: center; gap: 6px; padding: 3px 4px; }
.qr:hover { background: rgba(30, 41, 59, 0.4); box-shadow: inset 0 0 0 1px rgba(34, 211, 238, 0.22); }
.qr-active { background: rgba(6, 182, 212, 0.1); box-shadow: inset 0 0 0 1px rgba(6, 182, 212, 0.4); }
.qr-card { border: 1px solid rgba(51, 65, 85, 0.25); background: rgba(30, 41, 59, 0.15); }
.qr-card:hover { border-color: rgba(6, 182, 212, 0.4); background: rgba(30, 41, 59, 0.3); }
.qr-accent { position: absolute; left: 0; top: 0; height: 100%; width: 3px; border-radius: 4px 0 0 4px; opacity: 0.55; }

.qr-grid { display: grid; align-items: center; column-gap: 6px; }
.qr-grid-index { grid-template-columns: auto 72px minmax(0, 1fr) 70px; grid-template-rows: 16px 14px; }
.qr-grid-basis { width: 100%; grid-template-columns: 72px minmax(0, 1fr) 110px 110px; grid-template-rows: 20px 16px; column-gap: 4px; }
.qr-grid-fin { grid-template-rows: 20px 16px; column-gap: 4px; }
.qr-fin-lead { display: flex; align-items: center; gap: 4px; min-width: 0; overflow: hidden; white-space: nowrap; line-height: 1; }
.qr-fin-stat { display: flex; align-items: center; justify-content: flex-end; gap: 4px; }
.qr-fin-extra { display: flex; align-items: center; justify-content: space-between; gap: 6px; min-width: 0; }
.qb-name { grid-row: span 2; display: flex; flex-direction: column; justify-content: center; gap: 2px; min-width: 0; }
.qb-sub { font-size: 10px; color: #64748b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.qb-spark { grid-row: span 2; display: flex; align-items: center; min-width: 0; }
.qb-cell { display: flex; align-items: center; justify-content: flex-end; gap: 4px; font-variant-numeric: tabular-nums; }
.qb-cell i { font-style: normal; font-size: 9px; color: #64748b; flex-shrink: 0; }
.qb-cell b { font-size: 11px; font-weight: 600; color: #e2e8f0; }
.qb-cell b.qb-dim { font-weight: 400; color: #94a3b8; }
.qb-cell b.qb-pill { border-radius: 3px; padding: 0 3px; }
.qb-c31 { grid-column: 3; grid-row: 1; }
.qb-c32 { grid-column: 3; grid-row: 2; }
.qb-c41 { grid-column: 4; grid-row: 1; }
.qb-c42 { grid-column: 4; grid-row: 2; }
.qr-rowspan { grid-row: span 2; align-self: center; }

.qr-badge { width: 24px; flex-shrink: 0; border-radius: 2px; background: rgba(51, 65, 85, 0.5); text-align: center; font-size: 8px; line-height: 12px; color: #94a3b8; }
.qr-rank { font-size: 11px; font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; }

.qr-name { display: flex; min-width: 0; flex-direction: column; justify-content: center; gap: 2px; line-height: 1; }
.qr-name-72 { width: 72px; flex-shrink: 0; line-height: 1; }
.qr-nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px; color: #e2e8f0; }
.qr-sub { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 10px; color: #64748b; }
.qr-sub-9 { font-size: 9px; }
.qr-sub-8 { margin-top: 2px; font-size: 8px; }

.qr-spark { display: flex; min-width: 0; align-items: center; align-self: center; }
.qr-spark-16 { height: 16px; }
.qr-spark-20 { height: 20px; }
.qr-spark-flex { min-width: 0; flex: 1; }
.qr-dash { font-size: 10px; color: #475569; }

.qr-price { align-self: center; text-align: right; font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; }
.qr-price-12 { font-size: 12px; }
.qr-price-72 { width: 72px; flex-shrink: 0; text-align: right; font-size: 11px; font-weight: 600; font-variant-numeric: tabular-nums; }
.qr-amt { align-self: center; text-align: right; font-size: 9px; line-height: 1; color: #64748b; font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.qr-pct-pill { align-self: center; justify-self: end; border-radius: 4px; padding: 0 2px; font-size: 10px; font-weight: 600; line-height: 1; font-variant-numeric: tabular-nums; }
.qr-pct-52 { width: 52px; flex-shrink: 0; text-align: right; }

.qr-stat { display: flex; min-width: 0; align-items: center; justify-content: flex-end; gap: 4px; line-height: 1; }
.qr-stat-l { flex-shrink: 0; font-size: 9px; color: #475569; }
.qr-stat-v { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px; color: #cbd5e1; font-variant-numeric: tabular-nums; }

.qr-ratio { display: flex; min-width: 0; align-items: center; gap: 4px; overflow: hidden; white-space: nowrap; line-height: 1; }
.qr-bar { height: 4px; min-width: 0; flex: 1; align-self: center; border-radius: 9999px; background: #1e293b; }
.qr-bar-fill { display: block; height: 4px; border-radius: 9999px; }

.qr-rm-wrap { align-self: center; }
.qr-rm { border: none; background: transparent; font-size: 10px; line-height: 1; color: #475569; opacity: 0; cursor: pointer; transition: opacity 0.15s, color 0.15s; }
.qr:hover .qr-rm { opacity: 1; }
.qr-rm:hover { color: #fb7185; }

.qr-tags { margin-top: 2px; display: flex; height: 13px; min-width: 0; align-items: center; gap: 6px; font-size: 9px; line-height: 1; }
.qr-tag { flex-shrink: 0; border-radius: 2px; background: rgba(51, 65, 85, 0.4); padding: 1px 4px; font-size: 8px; color: #94a3b8; }
.qr-boards { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qr-ind { color: rgba(6, 182, 212, 0.8); }
.qr-cpt { color: #64748b; }
</style>
