<template>
  <CockpitPanel title="财报日历" icon="ri-calendar-line" accent="#38bdf8" body-class="fin-body">
    <template #right>
      <span v-if="board" class="fcal-hd">
        今日 <b class="amber">{{ view.todayCount }}</b> 家 · 峰值 {{ view.peak }} 家
      </span>
    </template>
    <AsyncContent :loading="loading" :error="error" :empty="false" @retry="retry">
      <div v-if="board" class="fcal">
        <!-- 21 天柱带 -->
        <div ref="boxRef" class="fcal-strip">
          <svg :width="W" :height="STRIP_H" class="fcal-svg">
            <g v-for="(d, i) in view.days" :key="d.key" style="cursor: pointer" @click="clickBar(d.key)">
              <rect :x="padX + i * slot" :y="0" :width="slot" :height="baseY" fill="transparent" />
              <rect
                v-if="d.count > 0"
                :x="barX(i)" :y="baseY - barH(d.count)" :width="bw" :height="barH(d.count)" rx="1.5"
                :fill="barFill(i, d)" :opacity="barOpacity(i, d)"
                :stroke="selDate === d.key ? (i === view.todayIdx ? '#fbbf24' : '#e2e8f0') : 'none'"
                :stroke-width="selDate === d.key ? 1 : 0"
              />
              <text
                v-if="d.count > 0" :x="barX(i) + bw / 2" :y="baseY - barH(d.count) - 2"
                font-size="8" :fill="barFill(i, d)" text-anchor="middle"
              >{{ d.count }}</text>
            </g>
            <line :x1="padX" :y1="baseY" :x2="W - padX" :y2="baseY" stroke="#1e293b" stroke-width="1" />
            <text :x="padX" :y="STRIP_H - 2" font-size="8" fill="#475569" text-anchor="start">-7d</text>
            <text :x="padX + view.PAST * slot + slot / 2" :y="STRIP_H - 2" font-size="8" fill="#fbbf24" text-anchor="middle">今天</text>
            <text :x="W - padX" :y="STRIP_H - 2" font-size="8" fill="#475569" text-anchor="end">+14d</text>
          </svg>
        </div>
        <!-- 清单 -->
        <div class="fcal-lbl">
          <span class="amber">{{ activeListLabel }}</span>
          <button v-if="selDate" class="fcal-reset" @click="selDate = null">× 返回自动</button>
        </div>
        <div class="fcal-list">
          <div v-if="activeList.length === 0" class="fcal-empty">
            {{ selDate ? '无披露安排' : '暂无披露安排' }}
          </div>
          <QuoteRow
            v-for="it in activeList" :key="it.date + '-' + it.code"
            variant="plain" spark clickable
            :code="prefixCode(it.code)" :name="it.name" :unit="it.code"
            @click="selectCompany(prefixCode(it.code), it.name)"
          >
            <template #leadTop>
              <span v-if="view.heavy.has(it.code)" class="fcal-star">★</span>
              <span v-else />
            </template>
            <template #leadBottom><span class="fcal-q">{{ quarterLabel(it.period) }}</span></template>
          </QuoteRow>
        </div>
      </div>
    </AsyncContent>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import AsyncContent from '../components/AsyncContent.vue'
import { useElementSize } from '../composables/useElementSize'
import { useFinBoard, selectCompany } from '../store/finContext'
import { prefixCode, quarterLabel } from '../lib/fin'
import type { FinCalendarItem } from '../lib/api'

const DAY = 86400000
const STRIP_H = 40
const PAST = 7
const FUTURE = 14

const selDate = ref<string | null>(null)
const { board, error, loading, retry } = useFinBoard()
const { boxRef, size } = useElementSize(40)

const dateKey = (t: number) => {
  const d = new Date(t)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

const view = computed(() => {
  const cal = board.value?.calendar ?? []
  const counts = new Map<string, number>()
  for (const it of cal) counts.set(it.date, (counts.get(it.date) ?? 0) + 1)
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const total = PAST + FUTURE
  const days = Array.from({ length: total }, (_, i) => {
    const offset = i - PAST
    const key = dateKey(today.getTime() + offset * DAY)
    return { key, offset, count: counts.get(key) ?? 0, past: offset < 0 }
  })
  const todayKey = days[PAST].key
  const peak = Math.max(...days.map((d) => d.count), 0)
  const byDate = new Map<string, FinCalendarItem[]>()
  for (const it of cal) {
    const arr = byDate.get(it.date) ?? []
    arr.push(it)
    byDate.set(it.date, arr)
  }
  let listDate = todayKey
  let listLabel = '今晚披露'
  if (!byDate.has(todayKey)) {
    let found = false
    for (let i = 1; i <= PAST; i++) {
      const k = dateKey(today.getTime() - i * DAY)
      if (byDate.has(k)) { listDate = k; listLabel = `${k.slice(5).replace('-', '/')} 已披露`; found = true; break }
    }
    if (!found) {
      const tmr = dateKey(today.getTime() + DAY)
      listDate = byDate.has(tmr) ? tmr : cal[0]?.date ?? todayKey
      listLabel = listDate === tmr ? '明日披露' : `${listDate.slice(5).replace('-', '/')} 披露`
    }
  }
  const heavy = new Set((board.value?.stocks ?? []).map((s) => s.code))
  return { days, todayKey, todayIdx: PAST, PAST, todayCount: counts.get(todayKey) ?? 0, peak, byDate, list: byDate.get(listDate) ?? [], listLabel, heavy }
})

const activeList = computed(() => (selDate.value ? view.value.byDate.get(selDate.value) ?? [] : view.value.list))
const activeListLabel = computed(() => {
  if (!selDate.value) return view.value.listLabel
  if (selDate.value === view.value.todayKey) return '今晚披露'
  return selDate.value < view.value.todayKey ? `${selDate.value.slice(5).replace('-', '/')} 已披露` : `${selDate.value.slice(5).replace('-', '/')} 披露`
})

const clickBar = (key: string) => (selDate.value = selDate.value === key ? null : key)

// 柱带几何
const W = computed(() => size.w || 300)
const padX = 6
const slot = computed(() => (W.value - padX * 2) / view.value.days.length)
const bw = computed(() => Math.max(3, slot.value * 0.55))
const baseY = STRIP_H - 10
const peakV = computed(() => Math.max(view.value.peak, 1))
const barX = (i: number) => padX + i * slot.value + (slot.value - bw.value) / 2
const barH = (count: number) => (count > 0 ? Math.max(2, (count / peakV.value) * (baseY - 12)) : 0)
const barFill = (i: number, d: { past: boolean }) => (i === view.value.todayIdx && !selDate.value ? '#fbbf24' : d.past ? '#64748b' : '#22d3ee')
const barOpacity = (i: number, d: { past: boolean }) => (i === view.value.todayIdx && !selDate.value ? 1 : d.past ? 0.5 : 0.4)
</script>

<style scoped>
:deep(.fin-body) { padding: 0; display: flex; flex-direction: column; }
.fcal-hd { font-size: 10px; color: #64748b; font-variant-numeric: tabular-nums; }
.fcal-hd .amber, .amber { color: #fbbf24; }
.fcal { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.fcal-strip { flex-shrink: 0; }
.fcal-svg { display: block; width: 100%; }
.fcal-lbl { display: flex; flex-shrink: 0; align-items: center; gap: 6px; border-top: 1px solid rgba(30, 41, 59, 0.6); padding: 2px 8px 0; font-size: 9px; }
.fcal-reset { border: none; background: transparent; font-size: 8px; color: #64748b; cursor: pointer; }
.fcal-reset:hover { color: #cbd5e1; }
.fcal-list { min-height: 0; flex: 1; overflow-y: auto; padding: 2px 0; }
.fcal-empty { display: flex; height: 100%; align-items: center; justify-content: center; font-size: 11px; color: #64748b; }
.fcal-star { color: #fbbf24; font-size: 10px; }
.fcal-q { font-size: 9px; color: #64748b; }
</style>
