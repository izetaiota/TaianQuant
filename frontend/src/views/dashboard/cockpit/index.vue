<template>
  <div class="cockpit" :class="{ 'cockpit--embedded': embedded }">
    <!-- Header -->
    <header class="cp-header">
      <div
        v-if="!embedded"
        class="cp-brand cp-brand--clickable"
        title="返回工作台"
        @click="backToWorkbench"
      >
        <span class="cp-logo">TQ</span>
        <h1 class="cp-h1">
          泰安量化驾驶舱
          <span class="cp-sub">TAIAN QUANT COCKPIT</span>
        </h1>
      </div>
      <div v-if="!embedded" class="cp-divider"></div>

      <!-- 同花顺风格版面页签 -->
      <nav class="cp-view-tabs" aria-label="驾驶舱版面">
        <button
          v-for="tab in TAB_PRESETS"
          :key="tab.id"
          type="button"
          class="cp-view-tab"
          :class="{ on: layoutStore.activeTab === tab.id }"
          @click="layoutStore.setActiveTab(tab.id)"
        >
          {{ tab.label }}
        </button>
      </nav>

      <div class="cp-tagline">{{ layoutStore.currentTabPreset.tagline }}</div>

      <div class="cp-header-right">
        <span v-if="layoutStore.saving" class="cp-save-tip">保存中…</span>

        <button
          type="button"
          class="cp-hbtn"
          :class="{ active: layoutStore.editing }"
          @click="layoutStore.editing = !layoutStore.editing"
        >
          {{ layoutStore.editing ? '完成编辑' : '编辑版面' }}
        </button>
        <button
          type="button"
          class="cp-hbtn cp-hbtn--accent"
          @click="layoutStore.drawerOpen = true"
        >
          + 添加板块
        </button>

        <RouterLink
          v-if="embedded"
          class="cp-hbtn cp-navlink"
          to="/cockpit"
          title="独立全屏打开驾驶舱"
        >
          独立大屏
        </RouterLink>
        <button
          v-else
          type="button"
          class="cp-hbtn cp-navlink"
          title="返回工作台"
          @click="backToWorkbench"
        >
          ← 返回工作台
        </button>

        <span class="cp-live"><span class="cp-live-dot"></span>实时行情</span>
        <span class="cp-market" :class="market.cls">
          <span class="cp-market-dot"></span>{{ market.label }}
          <b v-if="market.count">{{ market.count }}</b>
        </span>
        <span class="cp-date">{{ dateStr }} 星期{{ week }}</span>
        <span class="cp-clock">{{ clock }}</span>
        <button
          type="button"
          class="cp-hbtn cp-icon-btn"
          @click="toggleFullscreen"
          :title="isFullscreen ? '退出全屏' : '全屏'"
        >
          <svg
            v-if="!isFullscreen"
            class="cp-fs-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <polyline points="15 3 21 3 21 9" />
            <polyline points="9 21 3 21 3 15" />
            <line x1="21" y1="3" x2="14" y2="10" />
            <line x1="3" y1="21" x2="10" y2="14" />
          </svg>
          <svg
            v-else
            class="cp-fs-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <polyline points="4 14 10 14 10 20" />
            <polyline points="20 10 14 10 14 4" />
            <line x1="14" y1="10" x2="21" y2="3" />
            <line x1="3" y1="21" x2="10" y2="14" />
          </svg>
        </button>
      </div>
    </header>

    <!-- Ticker tape -->
    <div class="cp-ticker">
      <div class="cp-ticker-track">
        <template v-for="pass in 2" :key="pass">
          <span v-for="it in tickerItems" :key="pass + it.key" class="cp-tick">
            <span class="cp-tick-label">{{ it.label }}</span>
            <span class="cp-tick-price">{{ fmt(it.price) }}</span>
            <span class="cp-tick-pct" :class="cls(it.pct)">{{ fmtPct(it.pct) }}</span>
          </span>
        </template>
      </div>
    </div>

    <!-- 12列可滚动自定义板块网格 -->
    <main class="cp-grid-scroll" :class="{ 'is-single-full': isSingleFull }">
      <div v-if="resolvedWidgets.length" class="cp-grid">
        <div
          v-for="(item, idx) in resolvedWidgets"
          :key="item.placement.id"
          class="cp-grid-item"
          :class="{
            'is-editing': layoutStore.editing,
            'is-drag-over': dragOverIdx === idx && dragIdx !== idx,
            'is-span-4': item.placement.span === 4,
            'is-span-6': item.placement.span === 6,
            'is-span-8': item.placement.span === 8,
            'is-span-12': item.placement.span === 12,
          }"
          :style="{
            height: isSingleFull ? '100%' : item.meta.height + 'px',
          }"
          :draggable="layoutStore.editing"
          @dragstart="onDragStart(idx, $event)"
          @dragover.prevent="onDragOver(idx)"
          @drop.prevent="onDrop(idx)"
          @dragend="onDragEnd"
        >
          <!-- 编辑态控制条（纯原生轻量：调宽 / 排序 / 拖拽 / 移除） -->
          <div v-if="layoutStore.editing" class="cp-edit-bar">
            <span class="cp-drag-handle" title="按住拖动调整顺序">⋮⋮ {{ item.meta.title }}</span>
            <div class="cp-edit-actions">
              <div class="cp-span-pills">
                <button
                  v-for="opt in SPAN_OPTIONS"
                  :key="opt.value"
                  type="button"
                  class="cp-edit-pill"
                  :class="{ on: item.placement.span === opt.value }"
                  @click="layoutStore.setWidgetSpan(item.placement.id, opt.value)"
                >
                  {{ opt.label }}
                </button>
              </div>
              <button
                type="button"
                class="cp-edit-icon"
                :disabled="idx === 0"
                title="前移"
                @click="layoutStore.moveWidget(item.placement.id, -1)"
              >
                ←
              </button>
              <button
                type="button"
                class="cp-edit-icon"
                :disabled="idx === resolvedWidgets.length - 1"
                title="后移"
                @click="layoutStore.moveWidget(item.placement.id, 1)"
              >
                →
              </button>
              <button
                type="button"
                class="cp-edit-icon danger"
                title="移除此板块"
                @click="layoutStore.toggleWidget(item.placement.id)"
              >
                ×
              </button>
            </div>
          </div>

          <component :is="item.meta.component" v-bind="item.meta.props || {}" />
        </div>
      </div>

      <div v-else class="cp-empty-board">
        <p>当前版面暂无启用板块</p>
        <div class="cp-empty-actions">
          <button type="button" class="cp-hbtn cp-hbtn--accent" @click="layoutStore.drawerOpen = true">
            + 添加板块
          </button>
          <button type="button" class="cp-hbtn" @click="layoutStore.resetActiveTab()">
            恢复默认版面
          </button>
        </div>
      </div>
    </main>

    <!-- 添加 / 管理板块抽屉 -->
    <WidgetDrawer />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import request from '@/utils/http'
import WidgetDrawer from './components/WidgetDrawer.vue'
import { SPAN_OPTIONS, TAB_PRESETS, WIDGET_MAP, type WidgetMeta } from './config/widgets'
import { useCockpitLayoutStore } from './store/layoutStore'
import { useQuotes } from './store/quoteHub'
import { INDICES, FOREX } from './lib/indices'
import { api } from './lib/api'
import { COMMODITIES, EXTRA_INDICES, TREASURY } from './mock'
import type { CockpitWidgetPlacement } from '@/api/auth'

const { embedded = false } = defineProps<{ embedded?: boolean }>()

const router = useRouter()
const layoutStore = useCockpitLayoutStore()

const resolvedWidgets = computed(() => {
  const list: { placement: CockpitWidgetPlacement; meta: WidgetMeta }[] = []
  for (const placement of layoutStore.activeWidgets) {
    const meta = WIDGET_MAP[placement.id]
    if (meta) list.push({ placement, meta })
  }
  return list
})

const isSingleFull = computed(
  () =>
    resolvedWidgets.value.length === 1 &&
    resolvedWidgets.value[0].placement.span === 12 &&
    !layoutStore.editing
)

// ── 原生拖拽排序 ─────────────────────────────────────────
const dragIdx = ref<number | null>(null)
const dragOverIdx = ref<number | null>(null)

function onDragStart(idx: number, e: DragEvent) {
  if (!layoutStore.editing) return
  dragIdx.value = idx
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move'
    e.dataTransfer.setData('text/plain', String(idx))
  }
}

function onDragOver(idx: number) {
  if (dragIdx.value === null) return
  dragOverIdx.value = idx
}

function onDrop(idx: number) {
  if (dragIdx.value !== null && dragIdx.value !== idx) {
    layoutStore.reorderWidgets(dragIdx.value, idx)
  }
  dragIdx.value = null
  dragOverIdx.value = null
}

function onDragEnd() {
  dragIdx.value = null
  dragOverIdx.value = null
}

// ── ticker items ─────────────────────────────────────────
interface TickItem {
  key: string
  label: string
  price: number
  pct: number
}

const cnIndices = ref<TickItem[]>([])
const liveTickerQuotes = useQuotes(() => [
  ...INDICES.filter((i) => i.region !== 'CN').map((i) => i.code),
  ...FOREX.map((f) => f.code),
])
const liveCommodities = ref<TickItem[]>([])
const liveTreasuries = ref<TickItem[]>([])

const tickerItems = computed<TickItem[]>(() => {
  const extra = EXTRA_INDICES.map((e) => {
    const live = liveTickerQuotes.value[e.code]
    return {
      key: e.code,
      label: e.name,
      price: live?.price || e.price,
      pct: live?.price ? live.pct : e.pct,
    }
  })
  const comms = liveCommodities.value.length
    ? liveCommodities.value
    : COMMODITIES.map((c) => ({ key: 'com-' + c.code, label: c.name, price: c.price, pct: c.pct }))
  const treas = liveTreasuries.value.length
    ? liveTreasuries.value
    : TREASURY.filter((t) => ['US2Y', 'US10Y'].includes(t.symbol)).map((t) => ({
        key: t.symbol,
        label: '美债' + t.label,
        price: t.yield,
        pct: t.change / 100,
      }))
  return [...cnIndices.value, ...extra, ...comms, ...treas]
})

async function loadTickerIndices() {
  const [idxRes, comRes, trRes] = await Promise.allSettled([
    request.get({ url: '/api/v1/market/indices', showErrorMessage: false }),
    api.commodities(),
    api.treasuries(),
  ])
  if (idxRes.status === 'fulfilled' && Array.isArray(idxRes.value) && idxRes.value.length) {
    cnIndices.value = idxRes.value.map((it: any) => ({
      key: it.ts_code,
      label: it.name,
      price: it.close,
      pct: it.pct_chg,
    }))
  }
  if (comRes.status === 'fulfilled' && Array.isArray(comRes.value) && comRes.value.length) {
    liveCommodities.value = comRes.value
      .filter((c) => c.price != null)
      .map((c) => ({ key: 'com-' + c.code, label: c.name, price: c.price!, pct: c.pct ?? 0 }))
  }
  if (trRes.status === 'fulfilled' && Array.isArray(trRes.value) && trRes.value.length) {
    liveTreasuries.value = trRes.value
      .filter((t) => ['US2Y', 'US10Y'].includes(t.symbol))
      .map((t) => ({ key: t.symbol, label: '美债' + t.label, price: t.yield, pct: t.change / 100 }))
  }
}

// ── clock ────────────────────────────────────────────────
const clock = ref('')
const dateStr = ref('')
const week = ref('')
const market = ref<{ label: string; count: string; cls: string }>({
  label: '休市',
  count: '',
  cls: 'closed',
})
let clockTimer: number | undefined

function fmtCountdown(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  const p = (x: number) => String(x).padStart(2, '0')
  return `${p(Math.floor(s / 3600))}:${p(Math.floor((s % 3600) / 60))}:${p(s % 60)}`
}

function calcMarket(n: Date) {
  const dow = n.getDay()
  const mins = n.getHours() * 60 + n.getMinutes()
  const at = (h: number, m: number) => {
    const d = new Date(n)
    d.setHours(h, m, 0, 0)
    return d.getTime()
  }
  if (dow === 0 || dow === 6) {
    market.value = { label: '周末休市', count: '', cls: 'closed' }
    return
  }
  if (mins < 9 * 60 + 30)
    market.value = { label: '距开盘', count: fmtCountdown(at(9, 30) - n.getTime()), cls: 'pre' }
  else if (mins < 11 * 60 + 30)
    market.value = {
      label: '交易中 · 距午休',
      count: fmtCountdown(at(11, 30) - n.getTime()),
      cls: 'open',
    }
  else if (mins < 13 * 60)
    market.value = {
      label: '午间休市 · 距开盘',
      count: fmtCountdown(at(13, 0) - n.getTime()),
      cls: 'pre',
    }
  else if (mins < 15 * 60)
    market.value = {
      label: '交易中 · 距收盘',
      count: fmtCountdown(at(15, 0) - n.getTime()),
      cls: 'open',
    }
  else market.value = { label: '已收盘', count: '', cls: 'closed' }
}

function tickClock() {
  const n = new Date()
  const p = (x: number) => String(x).padStart(2, '0')
  clock.value = `${p(n.getHours())}:${p(n.getMinutes())}:${p(n.getSeconds())}`
  dateStr.value = `${n.getFullYear()}-${p(n.getMonth() + 1)}-${p(n.getDate())}`
  week.value = ['日', '一', '二', '三', '四', '五', '六'][n.getDay()]
  calcMarket(n)
}

// ── fullscreen & navigation ──────────────────────────────
const isFullscreen = ref(false)
function syncFullscreen() {
  isFullscreen.value = Boolean(document.fullscreenElement)
}
function toggleFullscreen() {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen?.()
  } else {
    document.exitFullscreen?.()
  }
}
async function backToWorkbench() {
  if (document.fullscreenElement) {
    try {
      await document.exitFullscreen()
    } catch {
      // 忽略退出全屏异常，继续返回工作台
    }
    isFullscreen.value = false
  }
  router.push('/dashboard/console')
}

// ── format ───────────────────────────────────────────────
const cls = (v?: number | null) => (v == null ? '' : v > 0 ? 'up' : v < 0 ? 'down' : '')
const fmt = (v?: number | null) =>
  v == null
    ? '--'
    : v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const fmtPct = (v?: number | null) =>
  v == null ? '--' : (v >= 0 ? '+' : '') + v.toFixed(2) + '%'

onMounted(() => {
  layoutStore.loadLayout()
  tickClock()
  clockTimer = window.setInterval(tickClock, 1000)
  loadTickerIndices()
  document.addEventListener('fullscreenchange', syncFullscreen)
})
onBeforeUnmount(() => {
  if (clockTimer) window.clearInterval(clockTimer)
  document.removeEventListener('fullscreenchange', syncFullscreen)
})
</script>

<style scoped>
.cockpit {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
  background: #031528;
  color: #e2e8f0;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

.cockpit.cockpit--embedded {
  height: var(--art-full-height, calc(100vh - 120px));
  border-radius: 8px;
  border: 1px solid rgba(51, 65, 85, 0.5);
}

/* ── Header ─────────────────────────────────────────── */
.cp-header {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 42px;
  flex-shrink: 0;
  padding: 0 12px;
  border-bottom: 1px solid rgba(51, 65, 85, 0.5);
  background: linear-gradient(90deg, #031528, #061c36, #031528);
}
.cp-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.cp-brand--clickable {
  cursor: pointer;
}
.cp-logo {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 800;
  color: #061018;
  background: linear-gradient(135deg, #22d3ee, #38bdf8);
  box-shadow: 0 0 12px rgba(34, 211, 238, 0.45);
}
.cp-h1 {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: #f1f5f9;
}
.cp-sub {
  margin-left: 8px;
  font-size: 8px;
  font-weight: 500;
  letter-spacing: 0.2em;
  color: rgba(56, 189, 248, 0.8);
}
.cp-divider {
  width: 1px;
  height: 16px;
  background: #334155;
  flex-shrink: 0;
}

.cp-view-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}
.cp-view-tab {
  border: 1px solid transparent;
  background: transparent;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 500;
  padding: 4px 10px;
  border-radius: 5px;
  cursor: pointer;
  transition: all 0.15s;
}
.cp-view-tab:hover {
  color: #e2e8f0;
  background: rgba(30, 41, 59, 0.5);
}
.cp-view-tab.on {
  color: #67e8f9;
  font-weight: 600;
  background: rgba(34, 211, 238, 0.14);
  border-color: rgba(34, 211, 238, 0.45);
}

.cp-tagline {
  font-size: 11px;
  color: #64748b;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}
@media (max-width: 1440px) {
  .cp-tagline {
    display: none;
  }
}

.cp-header-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.cp-save-tip {
  font-size: 11px;
  color: #38bdf8;
}
.cp-hbtn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid rgba(51, 65, 85, 0.7);
  background: rgba(30, 41, 59, 0.45);
  color: #cbd5e1;
  font-size: 11px;
  padding: 4px 9px;
  border-radius: 5px;
  cursor: pointer;
  text-decoration: none;
  transition: all 0.15s;
}
.cp-hbtn:hover {
  border-color: rgba(34, 211, 238, 0.6);
  color: #67e8f9;
}
.cp-hbtn.active {
  border-color: #22d3ee;
  background: rgba(34, 211, 238, 0.18);
  color: #67e8f9;
  font-weight: 600;
}
.cp-hbtn--accent {
  border-color: rgba(56, 189, 248, 0.5);
  background: rgba(56, 189, 248, 0.14);
  color: #7dd3fc;
}
.cp-icon-btn {
  padding: 4px 7px;
}
.cp-fs-icon {
  width: 14px;
  height: 14px;
  display: block;
}
.cp-live {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: #34d399;
}
.cp-live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #34d399;
  box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.6);
  animation: cp-ping 1.4s infinite;
}
@keyframes cp-ping {
  0% {
    box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.5);
  }
  70% {
    box-shadow: 0 0 0 6px rgba(52, 211, 153, 0);
  }
  100% {
    box-shadow: 0 0 0 0 rgba(52, 211, 153, 0);
  }
}
.cp-market {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  border: 1px solid rgba(51, 65, 85, 0.6);
  border-radius: 4px;
  padding: 2px 7px;
}
.cp-market b {
  font-family: monospace;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.cp-market-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}
.cp-market.open {
  color: #f87171;
  background: rgba(248, 113, 113, 0.1);
  border-color: rgba(248, 113, 113, 0.4);
}
.cp-market.open .cp-market-dot {
  background: #f87171;
  animation: cp-ping 1.4s infinite;
}
.cp-market.pre {
  color: #fbbf24;
  background: rgba(251, 191, 36, 0.1);
  border-color: rgba(251, 191, 36, 0.4);
}
.cp-market.pre .cp-market-dot {
  background: #fbbf24;
}
.cp-market.closed {
  color: #64748b;
}
.cp-market.closed .cp-market-dot {
  background: #64748b;
}
.cp-date {
  font-size: 11px;
  color: #94a3b8;
  font-variant-numeric: tabular-nums;
}
.cp-clock {
  border: 1px solid rgba(51, 65, 85, 0.6);
  background: rgba(30, 41, 59, 0.4);
  padding: 2px 8px;
  border-radius: 4px;
  font-family: monospace;
  font-size: 12px;
  font-weight: 700;
  color: #67e8f9;
  font-variant-numeric: tabular-nums;
}

/* ── Ticker ─────────────────────────────────────────── */
.cp-ticker {
  position: relative;
  height: 28px;
  flex-shrink: 0;
  overflow: hidden;
  border-bottom: 1px solid rgba(51, 65, 85, 0.4);
  background: #031528;
}
.cp-ticker-track {
  display: inline-flex;
  align-items: center;
  height: 28px;
  white-space: nowrap;
  will-change: transform;
  animation: cp-scroll 40s linear infinite;
}
@keyframes cp-scroll {
  from {
    transform: translateX(0);
  }
  to {
    transform: translateX(-50%);
  }
}
.cp-tick {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  margin: 0 18px;
  font-size: 11px;
}
.cp-tick-label {
  color: #94a3b8;
}
.cp-tick-price {
  font-weight: 600;
  color: #f1f5f9;
  font-variant-numeric: tabular-nums;
}
.cp-tick-pct {
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

/* ── 12列可滚动网格 ───────────────────────────────────── */
.cp-grid-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 8px;
}
.cp-grid-scroll::-webkit-scrollbar {
  width: 6px;
}
.cp-grid-scroll::-webkit-scrollbar-thumb {
  background: rgba(51, 65, 85, 0.6);
  border-radius: 3px;
}

.cp-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 8px;
  align-items: stretch;
}

.cp-grid-scroll.is-single-full {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 4px;
}
.cp-grid-scroll.is-single-full > .cp-grid {
  flex: 1;
  min-height: 0;
  height: 100%;
  grid-template-rows: 1fr;
}

.cp-grid-item {
  position: relative;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-radius: 6px;
  transition: box-shadow 0.15s, transform 0.15s;
}
.cp-grid-item > :deep(.cp-panel) {
  flex: 1;
  min-height: 0;
}

.is-span-4 {
  grid-column: span 4;
}
.is-span-6 {
  grid-column: span 6;
}
.is-span-8 {
  grid-column: span 8;
}
.is-span-12 {
  grid-column: span 12;
}

@media (max-width: 1280px) {
  .is-span-4 {
    grid-column: span 6;
  }
  .is-span-8 {
    grid-column: span 12;
  }
}

@media (max-width: 820px) {
  .is-span-4,
  .is-span-6,
  .is-span-8,
  .is-span-12 {
    grid-column: span 12;
  }
  .cp-date,
  .cp-live {
    display: none;
  }
}

.cp-grid-item.is-editing {
  outline: 1px dashed rgba(34, 211, 238, 0.55);
  outline-offset: 1px;
}
.cp-grid-item.is-drag-over {
  outline: 2px solid #22d3ee;
  box-shadow: 0 0 18px rgba(34, 211, 238, 0.25);
}

.cp-edit-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 8px;
  background: rgba(6, 36, 68, 0.96);
  border-bottom: 1px solid rgba(34, 211, 238, 0.35);
  border-radius: 6px 6px 0 0;
  flex-shrink: 0;
}
.cp-drag-handle {
  font-size: 11px;
  font-weight: 600;
  color: #67e8f9;
  cursor: grab;
  user-select: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cp-edit-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}
.cp-span-pills {
  display: flex;
  gap: 2px;
  margin-right: 4px;
}
.cp-edit-pill {
  border: 1px solid rgba(51, 65, 85, 0.7);
  background: rgba(3, 21, 40, 0.8);
  color: #94a3b8;
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 3px;
  cursor: pointer;
}
.cp-edit-pill.on {
  border-color: #22d3ee;
  background: rgba(34, 211, 238, 0.2);
  color: #67e8f9;
  font-weight: 600;
}
.cp-edit-icon {
  border: 1px solid rgba(51, 65, 85, 0.7);
  background: rgba(3, 21, 40, 0.8);
  color: #cbd5e1;
  font-size: 11px;
  width: 22px;
  height: 20px;
  border-radius: 3px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.cp-edit-icon:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.cp-edit-icon.danger:hover {
  border-color: rgba(248, 113, 113, 0.7);
  color: #f87171;
}

.cp-empty-board {
  height: 100%;
  min-height: 260px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: #64748b;
  font-size: 13px;
}
.cp-empty-actions {
  display: flex;
  gap: 8px;
}

:deep(.cp-scroll) {
  overflow-y: auto;
  padding: 4px;
}
:deep(.cp-scroll)::-webkit-scrollbar {
  width: 6px;
}
:deep(.cp-scroll)::-webkit-scrollbar-thumb {
  background: rgba(51, 65, 85, 0.6);
  border-radius: 3px;
}

.up {
  color: #f87171;
}
.down {
  color: #4ade80;
}
</style>
