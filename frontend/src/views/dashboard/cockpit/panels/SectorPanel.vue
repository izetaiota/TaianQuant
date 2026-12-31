<template>
  <CockpitPanel title="市场板块实时热点" icon="ri-stack-line" accent="#22d3ee" body-class="sec-body">
    <template #right>
      <div class="sec-tools">
        <input v-model="q" placeholder="搜索板块" class="sec-search" />
        <button
          class="sec-tab"
          :class="{ on: auto }"
          :title="auto ? '轮播中(10s)，点击暂停' : '已暂停，点击恢复轮播'"
          @click="auto = !auto"
        >
          轮播
        </button>
        <div class="sec-tabs">
          <button
            v-for="k in KINDS"
            :key="k.key"
            class="sec-tab"
            :class="{ on: kind === k.key }"
            @click="kind = k.key"
          >
            {{ k.label }}
          </button>
        </div>
        <span class="sec-sep"></span>
        <div class="sec-tabs">
          <button
            v-for="d in DIRS"
            :key="d.key"
            class="sec-tab"
            :class="{ on: dir === d.key }"
            @click="dir = d.key"
          >
            {{ d.label }}
          </button>
        </div>
      </div>
    </template>

    <div class="sec-layout">
      <!-- 板块列表（同花顺精简列：星标 + 板块名/强度 + 涨跌幅 + 领涨股） -->
      <div class="sec-boards">
        <div class="sec-board-head">
          <span></span>
          <span>板块 / 强度 ({{ filtered.length }})</span>
          <span class="r">涨跌幅</span>
          <span class="r">领涨股</span>
        </div>

        <div
          v-for="b in filtered"
          :key="b.code"
          class="sec-board-row"
          :class="{ active: active?.code === b.code }"
          @click="active = b"
        >
          <button
            type="button"
            class="sec-star-btn"
            :class="{ starred: layoutStore.isFavoriteBoard(b.code) }"
            :title="layoutStore.isFavoriteBoard(b.code) ? '取消关注板块' : '关注此板块'"
            @click.stop="layoutStore.toggleFavoriteBoard(b.code)"
          >
            {{ layoutStore.isFavoriteBoard(b.code) ? '★' : '☆' }}
          </button>
          <span class="sec-b-name-col">
            <span class="sec-b-name">{{ b.name }}</span>
            <span class="sec-b-track">
              <span
                class="sec-b-fill"
                :style="{ width: barW(b.pct) + '%', background: hexChg(b.pct) }"
              />
            </span>
          </span>
          <span class="sec-b-pct" :class="cls(b.pct)">{{ fmtPct(b.pct) }}</span>
          <span class="sec-b-lead">
            {{ b.leadName }} <span :class="cls(b.leadPct)">{{ fmtPct(b.leadPct) }}</span>
          </span>
        </div>

        <div v-if="!filtered.length" class="sec-empty">
          {{ kind === 'fav' ? '暂无关注板块，可在「行业 / 概念」中点 ★ 添加' : '暂无匹配板块' }}
        </div>
      </div>

      <!-- 成分股侧栏 -->
      <div v-if="active" class="sec-side">
        <div class="sec-side-head">
          <div class="sec-side-title-wrap">
            <span class="sec-side-name">{{ active.name }}</span>
            <button
              type="button"
              class="sec-side-star"
              :class="{ starred: layoutStore.isFavoriteBoard(active.code) }"
              @click="layoutStore.toggleFavoriteBoard(active.code)"
            >
              {{ layoutStore.isFavoriteBoard(active.code) ? '★ 已关注' : '☆ 关注' }}
            </button>
          </div>
          <span class="sec-side-pct" :class="cls(active.pct)">{{ fmtPct(active.pct) }}</span>
        </div>
        <div class="sec-side-meta">
          <span>5日 <span :class="cls(active.pct5)">{{ fmtPct(active.pct5) }}</span></span>
          <span>20日 <span :class="cls(active.pct20)">{{ fmtPct(active.pct20) }}</span></span>
        </div>
        <div v-if="constituents.length" class="sec-strength-bar">
          <span class="sec-str-badge" :class="sectorStrength.hasEffect ? 'is-hot' : 'is-weak'">
            {{ sectorStrength.hasEffect ? '主线效应' : '跟风不足' }}
          </span>
          <span>≥5% {{ sectorStrength.strongCnt }}只 (涨停{{ sectorStrength.limitCnt }})</span>
          <span v-if="sectorStrength.heavyAvg != null">
            中军均值 <b :class="cls(sectorStrength.heavyAvg)">{{ fmtPct(sectorStrength.heavyAvg) }}</b>
          </span>
        </div>
        <div class="sec-side-list">
          <div v-for="s in constituents" :key="toMarketCode(s.code)" class="sec-con-row">
            <QuoteRow
              class="sec-con-quote"
              :code="toMarketCode(s.code)"
              :name="s.name"
              :price="s.price > 0 ? s.price : undefined"
              :pct="Number.isFinite(s.pct) ? s.pct : undefined"
              :amount="s.amount > 0 ? fmtYuan(s.amount) : undefined"
              :turnover="fmtTurnover(s.turnover)"
              spark
              boards
              flow
            />
            <button
              type="button"
              class="sec-wl-btn"
              :class="{ added: isInWatchlist(s.code) }"
              :title="isInWatchlist(s.code) ? '已在自选股中' : '加入自选股'"
              @click="addToWatchlist(s)"
            >
              {{ isInWatchlist(s.code) ? '已加' : '+自选' }}
            </button>
          </div>
          <div v-if="constituents.length" class="sec-side-foot">
            {{ dir === 0 ? '领涨' : '领跌' }}前 {{ constituents.length }} 只成分股
          </div>
          <div v-else-if="loadingStocks" class="sec-side-foot">成分股加载中…</div>
          <div v-else class="sec-side-foot">暂无成分股数据</div>
        </div>
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import request from '@/utils/http'
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import { api, type BoardStock } from '../lib/api'
import { toMarketCode } from '../lib/code'
import { fmtTurnover, fmtYuan } from '../lib/format'
import { POLL } from '../lib/intervals'
import { genBoards, type Board } from '../mock'
import { useCockpitLayoutStore } from '../store/layoutStore'

const layoutStore = useCockpitLayoutStore()

const KINDS = [
  { key: 'fav', label: '自选' },
  { key: '01', label: '行业' },
  { key: '02', label: '概念' },
]
const DIRS = [
  { key: 0 as const, label: '领涨' },
  { key: 1 as const, label: '领跌' },
]

const kind = ref('01')
const dir = ref<0 | 1>(0)
const auto = ref(false)
const q = ref('')

const boards = ref<Board[]>(genBoards(0, 500))

const filtered = computed(() => {
  const favSet = new Set(layoutStore.favoriteBoards)
  const list = boards.value.filter((b) => {
    if (kind.value === 'fav' && !favSet.has(b.code)) return false
    if (q.value && !b.name.includes(q.value)) return false
    return true
  })
  // 在行业/概念列表里也把已关注板块排在前面，方便一眼查看
  if (kind.value !== 'fav' && favSet.size > 0) {
    return [...list].sort((a, b) => Number(favSet.has(b.code)) - Number(favSet.has(a.code)))
  }
  return list
})

async function fetchKind(k: '01' | '02'): Promise<Board[]> {
  try {
    const res = (await request.get({
      url: '/api/v1/market/boards',
      params: { kind: k, dir: dir.value, n: 60 },
      showErrorMessage: false,
    })) as unknown as any[]
    return Array.isArray(res) && res.length
      ? res
      : genBoards(dir.value, k === '01' ? 500 : 800)
  } catch {
    return genBoards(dir.value, k === '01' ? 500 : 800)
  }
}

async function loadBoards() {
  if (kind.value === 'fav') {
    const [ind, con] = await Promise.all([fetchKind('01'), fetchKind('02')])
    const seen = new Set<string>()
    const merged: Board[] = []
    for (const b of [...ind, ...con]) {
      if (!seen.has(b.code)) {
        seen.add(b.code)
        merged.push(b)
      }
    }
    boards.value = merged
  } else {
    boards.value = await fetchKind(kind.value as '01' | '02')
  }
}

watch([kind, dir], loadBoards)
onMounted(loadBoards)

const active = ref<Board | null>(null)
watch(
  filtered,
  (list) => {
    if (!list.length) {
      active.value = null
      return
    }
    if (!active.value || !list.some((b) => b.code === active.value!.code)) {
      active.value = list[0]
    }
  },
  { immediate: true }
)

let rotTimer: number | undefined
watch(
  auto,
  (on) => {
    if (rotTimer) {
      window.clearInterval(rotTimer)
      rotTimer = undefined
    }
    if (on) {
      rotTimer = window.setInterval(() => {
        const list = filtered.value
        if (!list.length) return
        const idx = active.value ? list.findIndex((b) => b.code === active.value!.code) : -1
        active.value = list[(idx + 1) % list.length]
      }, 10000)
    }
  },
  { immediate: true }
)
onBeforeUnmount(() => {
  if (rotTimer) window.clearInterval(rotTimer)
  if (stkTimer) window.clearInterval(stkTimer)
})

const constituents = ref<BoardStock[]>([])
const loadingStocks = ref(false)
let stkTimer: number | undefined
async function loadStocks() {
  if (!active.value) return
  loadingStocks.value = true
  try {
    const res = await api.boardStocks(active.value.code, 15, dir.value)
    constituents.value = Array.isArray(res) ? res : []
  } catch {
    constituents.value = []
  } finally {
    loadingStocks.value = false
  }
}
watch(
  () => active.value?.code,
  () => {
    constituents.value = []
    loadStocks()
  },
  { immediate: true }
)
onMounted(() => {
  stkTimer = window.setInterval(loadStocks, POLL.SECTOR)
})

function isInWatchlist(code: string) {
  const mCode = toMarketCode(code)
  return layoutStore.watchlist.some((w) => w.code === mCode)
}

function addToWatchlist(s: BoardStock) {
  layoutStore.addWatchlistRow(toMarketCode(s.code), s.name)
}

const maxAbs = computed(() => Math.max(...filtered.value.map((b) => Math.abs(b.pct)), 0.01))

const sectorStrength = computed(() => {
  const list = constituents.value
  const limitCnt = list.filter((s) => s.pct >= 9.5).length
  const strongCnt = list.filter((s) => s.pct >= 5).length
  const byAmt = [...list].filter((s) => s.amount > 0).sort((a, b) => b.amount - a.amount).slice(0, 2)
  const heavyAvg = byAmt.length ? byAmt.reduce((sum, s) => sum + s.pct, 0) / byAmt.length : null
  return {
    limitCnt,
    strongCnt,
    hasEffect: limitCnt >= 3 || strongCnt >= 3,
    heavyAvg,
  }
})

const barW = (pct: number) => Math.min(100, (Math.abs(pct) / maxAbs.value) * 100)
const cls = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : '')
const fmtPct = (v: number) => (v >= 0 ? '+' : '') + v.toFixed(2) + '%'
const hexChg = (v: number) => (v > 0 ? '#ef4444' : v < 0 ? '#22c55e' : '#64748b')
</script>

<style scoped>
:deep(.sec-body) {
  padding: 0;
}
.sec-tools {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sec-search {
  width: 86px;
  border: 1px solid rgba(51, 65, 85, 0.5);
  background: rgba(30, 41, 59, 0.4);
  border-radius: 3px;
  padding: 1px 6px;
  font-size: 11px;
  color: #e2e8f0;
  outline: none;
}
.sec-search::placeholder {
  color: #475569;
}
.sec-tabs {
  display: flex;
  gap: 2px;
}
.sec-tab {
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 10px;
  padding: 2px 6px;
  border-radius: 3px;
  cursor: pointer;
}
.sec-tab:hover {
  color: #cbd5e1;
}
.sec-tab.on {
  color: #67e8f9;
  background: rgba(34, 211, 238, 0.15);
}
.sec-sep {
  width: 1px;
  height: 12px;
  background: #334155;
}

.sec-layout {
  display: flex;
  height: 100%;
  min-height: 0;
}
.sec-boards {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: 6px;
}
.sec-board-head {
  display: grid;
  grid-template-columns: 20px 1fr 66px 104px;
  gap: 8px;
  padding: 2px 6px;
  font-size: 10px;
  color: #64748b;
}
.sec-board-head .r,
.sec-b-pct,
.sec-b-lead {
  text-align: right;
}
.sec-board-row {
  display: grid;
  grid-template-columns: 20px 1fr 66px 104px;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 5px 6px;
  border-radius: 4px;
  background: transparent;
  cursor: pointer;
  text-align: left;
}
.sec-board-row:hover {
  background: rgba(30, 41, 59, 0.4);
}
.sec-board-row.active {
  background: rgba(34, 211, 238, 0.1);
  box-shadow: inset 0 0 0 1px rgba(34, 211, 238, 0.4);
}

.sec-star-btn {
  border: none;
  background: transparent;
  color: #475569;
  font-size: 12px;
  line-height: 1;
  padding: 0;
  cursor: pointer;
}
.sec-star-btn:hover,
.sec-star-btn.starred {
  color: #fbbf24;
}

.sec-b-name-col {
  min-width: 0;
}
.sec-b-name {
  display: block;
  font-size: 12px;
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sec-b-track {
  display: block;
  height: 4px;
  margin-top: 2px;
  border-radius: 2px;
  background: rgba(51, 65, 85, 0.5);
  overflow: hidden;
}
.sec-b-fill {
  display: block;
  height: 100%;
  border-radius: 2px;
}
.sec-b-pct {
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.sec-b-lead {
  font-size: 11px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sec-empty {
  padding: 24px 8px;
  text-align: center;
  font-size: 11px;
  color: #64748b;
}

.sec-side {
  width: min(440px, 50%);
  flex-shrink: 0;
  overflow-y: auto;
  border-left: 1px solid rgba(51, 65, 85, 0.4);
  padding: 8px;
}
.sec-side-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}
.sec-side-title-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.sec-side-name {
  font-size: 12px;
  font-weight: 600;
  color: #67e8f9;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sec-side-star {
  border: 1px solid rgba(51, 65, 85, 0.6);
  background: rgba(30, 41, 59, 0.35);
  color: #94a3b8;
  border-radius: 3px;
  font-size: 10px;
  padding: 1px 5px;
  cursor: pointer;
  flex-shrink: 0;
}
.sec-side-star.starred {
  color: #fbbf24;
  border-color: rgba(251, 191, 36, 0.45);
  background: rgba(251, 191, 36, 0.1);
}
.sec-side-pct {
  font-size: 12px;
  font-weight: 600;
  flex-shrink: 0;
}
.sec-side-meta {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  font-size: 10px;
  color: #64748b;
  margin-bottom: 6px;
}
.sec-strength-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  color: #94a3b8;
  background: rgba(15, 23, 42, 0.45);
  border: 1px solid rgba(51, 65, 85, 0.45);
  border-radius: 4px;
  padding: 4px 6px;
  margin-bottom: 6px;
}
.sec-str-badge {
  font-size: 9px;
  font-weight: 600;
  padding: 1px 5px;
  border-radius: 3px;
}
.sec-str-badge.is-hot {
  color: #fca5a5;
  background: rgba(239, 68, 68, 0.18);
  border: 1px solid rgba(239, 68, 68, 0.35);
}
.sec-str-badge.is-weak {
  color: #94a3b8;
  background: rgba(100, 116, 139, 0.18);
  border: 1px solid rgba(100, 116, 139, 0.3);
}
.sec-side-list {
  display: flex;
  flex-direction: column;
}
.sec-con-row {
  display: flex;
  align-items: center;
  gap: 4px;
}
.sec-con-quote {
  flex: 1;
  min-width: 0;
}
.sec-wl-btn {
  flex-shrink: 0;
  border: 1px solid rgba(51, 65, 85, 0.6);
  background: rgba(30, 41, 59, 0.45);
  color: #94a3b8;
  font-size: 10px;
  padding: 2px 5px;
  border-radius: 3px;
  cursor: pointer;
}
.sec-wl-btn:hover {
  border-color: rgba(251, 191, 36, 0.6);
  color: #fbbf24;
}
.sec-wl-btn.added {
  border-color: rgba(52, 211, 153, 0.4);
  background: rgba(52, 211, 153, 0.1);
  color: #34d399;
}
.sec-side-foot {
  padding: 4px 6px 0;
  text-align: right;
  font-size: 9px;
  color: #475569;
}

.up {
  color: #f87171;
}
.down {
  color: #4ade80;
}
</style>
