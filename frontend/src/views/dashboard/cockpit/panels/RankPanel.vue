<template>
  <CockpitPanel title="个股榜单" icon="ri-list-ordered" accent="#fbbf24" body-class="cp-scroll">
    <template #right>
      <div class="rk-tabs">
        <button v-for="t in TABS" :key="t.type" class="rk-tab" :class="{ on: tab === t.type }" @click="switchTab(t.type)">{{ t.label }}</button>
      </div>
    </template>
    <div class="rk-head"><span># 名称</span><span>成交额 · 换手 · 现价</span></div>
    <div v-if="loading" class="rk-loading">加载中…</div>
    <div v-else class="cp-list">
      <CockpitQuoteRow
        v-for="(row, i) in rows" :key="row.ts_code"
        :rank="i + 1" :name="row.name" :code="row.ts_code" :tag="row.industry"
        :price="row.close" :pct="row.pct_chg" :amount="row.amount" :turnover="row.turnover_rate"
        :series="seriesMap[row.ts_code] || null"
        @click="goAnalysis(row)"
      />
      <div v-if="!rows.length" class="rk-loading">暂无数据</div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { fetchMarketLeaders, fetchStockSeries } from '@/api/market'
import CockpitPanel from '../components/CockpitPanel.vue'
import CockpitQuoteRow from '../components/CockpitQuoteRow.vue'
import type { Series } from '../mock'

const router = useRouter()
const TABS = [
  { type: 'volume', label: '热门股' },
  { type: 'gainers', label: '涨幅榜' },
  { type: 'losers', label: '跌幅榜' },
]
const tab = ref('volume')
const rows = ref<any[]>([])
const seriesMap = ref<Record<string, Series>>({})
const loading = ref(false)

async function fetchSeries(codes: string[]) {
  const missing = codes.filter((c) => c && !seriesMap.value[c])
  if (!missing.length) return
  try {
    const res = await fetchStockSeries(missing, 20)
    if (res && typeof res === 'object') seriesMap.value = { ...seriesMap.value, ...res }
  } catch { /* optional */ }
}

async function load() {
  loading.value = true
  try {
    const res = await fetchMarketLeaders({ type: tab.value, limit: 30 })
    rows.value = Array.isArray(res) ? res : []
    fetchSeries(rows.value.map((r) => r.ts_code).filter(Boolean))
  } catch { rows.value = [] } finally { loading.value = false }
}
function switchTab(t: string) { if (tab.value !== t) { tab.value = t; load() } }
function goAnalysis(row: any) { router.push({ path: '/analysis/stock', query: { ts_code: row.ts_code, stock_name: row.name } }) }

onMounted(load)
</script>

<style scoped>
.rk-tabs { display: flex; gap: 2px; }
.rk-tab { border: none; background: transparent; color: #64748b; font-size: 10px; padding: 2px 7px; border-radius: 3px; cursor: pointer; }
.rk-tab:hover { color: #cbd5e1; background: rgba(30, 41, 59, 0.5); }
.rk-tab.on { color: #fbbf24; background: rgba(245, 158, 11, 0.15); font-weight: 600; }
.rk-head { display: flex; justify-content: space-between; padding: 4px 8px; font-size: 10px; color: #64748b; }
.rk-loading { padding: 16px; text-align: center; font-size: 11px; color: #64748b; }
.cp-list { display: flex; flex-direction: column; }
</style>
