<template>
  <CockpitPanel title="现货价格" icon="ri-copper-diamond-line" accent="#f5c542" body-class="cp-scroll">
    <template #right><span class="sp-src">生意社{{ data?.date ? ' · ' + data.date : '' }}</span></template>
    <div class="sp-list">
      <template v-for="def in CHEM_SPOTS" :key="def.id">
        <QuoteRow
          v-if="chemMap[def.id]"
          :code="''" :name="def.name" :unit="def.unit"
          :price="chemMap[def.id].price" :pct="dailyPct(chemHist(def.id))"
          spark :spark-data="sparkOf(chemHist(def.id))"
        />
      </template>
      <QuoteRow
        v-for="r in data?.rows || []" :key="r.name"
        :code="''" :name="r.name" :unit="EXCH_SHORT[r.exchange] || r.exchange"
        :price="r.spot" :pct="dailyPct(histOf(r.name))"
        spark :spark-data="sparkOf(histOf(r.name))"
      />
      <div v-if="!data && !chems" class="sp-loading">现货数据加载中…</div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import { usePolling } from '../composables/usePolling'
import { useSharedPolling } from '../composables/useSharedPolling'
import { api, type ChemSpot, type SpotTable } from '../lib/api'
import { CHEM_SPOTS, EXCH_SHORT } from '../lib/goods'
import { POLL } from '../lib/intervals'

// 与 BasisPanel 共享同 key 轮询（服务端 8h 缓存，前端每小时）
const { data } = useSharedPolling<SpotTable>('spot:table', () => api.spotTable(), POLL.SPOT)

// 化工现货（生意社报价中心）
const { data: chems } = usePolling<ChemSpot[]>(async () => {
  const rs = await Promise.allSettled(CHEM_SPOTS.map((c) => api.chemSpot(c.id, c.name)))
  return rs.filter((r): r is PromiseFulfilledResult<ChemSpot> => r.status === 'fulfilled').map((r) => r.value)
}, POLL.SPOT)

const chemMap = computed<Record<string, ChemSpot>>(() => {
  const m: Record<string, ChemSpot> = {}
  for (const c of chems.value || []) m[c.id] = c
  return m
})

type Pt = { t: string; c: number }
const histOf = (name: string): Pt[] => (data.value?.history[name] || []).map((h) => ({ t: h.t, c: h.p }))
const chemHist = (id: string): Pt[] => (chemMap.value[id]?.history || []).map((h) => ({ t: h.t, c: h.p }))

const dailyPct = (hist: Pt[]): number | undefined =>
  hist.length > 1 && hist[hist.length - 2].c
    ? ((hist[hist.length - 1].c - hist[hist.length - 2].c) / hist[hist.length - 2].c) * 100
    : undefined

function sparkOf(hist: Pt[]) {
  if (hist.length < 2) return undefined
  return { points: hist.map((h) => ({ t: h.t, p: h.c })), prec: hist[0].c, session: 'daily' as const }
}
</script>

<style scoped>
.sp-src { font-size: 10px; color: #64748b; }
.sp-list { display: flex; flex-direction: column; }
.sp-list > :deep(.qr) { border-bottom: 1px solid rgba(30, 41, 59, 0.4); border-radius: 0; }
.sp-loading { padding: 16px; text-align: center; font-size: 10px; color: #475569; }
</style>
