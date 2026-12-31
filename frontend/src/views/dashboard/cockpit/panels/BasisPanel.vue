<template>
  <CockpitPanel title="现期对照 · 基差" icon="ri-table-line" accent="#38bdf8" body-class="cp-scroll">
    <template #right><span class="bp-count">{{ data ? data.rows.length + ' 品种' : '' }}</span></template>
    <div class="bp-head">
      <button
        v-for="(c, i) in COLS" :key="c.label"
        class="bp-col-btn" :class="{ on: colIdx === i }"
        @click="clickSort(i)"
      >
        {{ c.label }}
        <span v-if="colIdx === i">{{ headSuffix(i) }}</span>
      </button>
    </div>
    <div class="bp-list">
      <QuoteRow
        v-for="r in rows" :key="r.name"
        :code="''" :name="r.name"
        :unit="`${EXCH_SHORT[r.exchange] || r.exchange} ${r.contract}`"
        variant="compact"
        :basis="{ spot: r.spot, futures: r.futures, basis: r.basis, basisPct: r.basisPct }"
        :spark-data="sparkOf(r.name)"
      />
      <div v-if="!data" class="bp-loading">现期数据加载中…</div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import { useSharedPolling } from '../composables/useSharedPolling'
import { api, type SpotRow, type SpotTable } from '../lib/api'
import { EXCH_SHORT } from '../lib/goods'
import { POLL } from '../lib/intervals'

type SortKey = 'name' | 'spot' | 'futures' | 'basis' | 'basisPct'
const COLS: { keys: SortKey[]; label: string }[] = [
  { keys: ['name'], label: '品种' },
  { keys: ['spot', 'futures'], label: '现货·期货' },
  { keys: ['basis', 'basisPct'], label: '基差·基差率' },
]

const { data } = useSharedPolling<SpotTable>('spot:table', () => api.spotTable(), POLL.SPOT)
const colIdx = ref<number | null>(null)
const keyIdx = ref(0)
const sortDir = ref<1 | -1>(-1)

const sortKey = computed<SortKey | null>(() => (colIdx.value == null ? null : COLS[colIdx.value].keys[keyIdx.value]))

const rows = computed<SpotRow[]>(() => {
  const rs = [...(data.value?.rows || [])]
  const key = sortKey.value
  if (!key) {
    rs.sort((a, b) => Math.abs(b.basisPct) - Math.abs(a.basisPct))
  } else {
    rs.sort((a, b) => {
      const va = a[key]
      const vb = b[key]
      const cmp = typeof va === 'string' ? va.localeCompare(vb as string, 'zh') : (va as number) - (vb as number)
      return sortDir.value * cmp
    })
  }
  return rs
})

function clickSort(i: number) {
  const grp = COLS[i]
  if (colIdx.value === i) {
    if (keyIdx.value < grp.keys.length - 1) keyIdx.value += 1
    else {
      keyIdx.value = 0
      sortDir.value = sortDir.value === 1 ? -1 : 1
    }
  } else {
    colIdx.value = i
    keyIdx.value = 0
    sortDir.value = grp.keys[0] === 'name' ? 1 : -1
  }
}

function headSuffix(i: number): string {
  const grp = COLS[i]
  const k = grp.keys[keyIdx.value]
  const arrow = sortDir.value === 1 ? '↑' : '↓'
  const label = keyIdx.value > 0 ? (k === 'futures' ? '·期货' : k === 'basisPct' ? '·基差率' : '') : ''
  return ` ${label}${arrow}`
}

function sparkOf(name: string) {
  const hist = (data.value?.history[name] || [])
  if (hist.length < 2) return undefined
  return { points: hist.map((h) => ({ t: h.t, p: h.p })), prec: hist[0].p, session: 'daily' as const }
}
</script>

<style scoped>
.bp-count { font-size: 10px; color: #64748b; }
.bp-head { display: grid; grid-template-columns: 72px minmax(0, 1fr) 110px 110px; gap: 4px; padding: 4px 10px; font-size: 10px; color: #64748b; }
.bp-head .bp-col-btn:nth-child(2) { grid-column: 3; }
.bp-head .bp-col-btn:nth-child(3) { grid-column: 4; }
.bp-col-btn { border: none; background: transparent; color: #64748b; font-size: 10px; text-align: left; cursor: pointer; padding: 0; }
.bp-col-btn:hover { color: #cbd5e1; }
.bp-col-btn.on { color: #67e8f9; }
.bp-list { display: flex; flex-direction: column; }
.bp-list > :deep(.qr) { border-bottom: 1px solid rgba(30, 41, 59, 0.4); border-radius: 0; }
.bp-loading { padding: 16px; text-align: center; font-size: 10px; color: #475569; }
</style>
