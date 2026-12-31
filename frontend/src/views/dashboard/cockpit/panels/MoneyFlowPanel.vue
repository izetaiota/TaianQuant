<template>
  <CockpitPanel title="主力净流入排行" icon="ri-exchange-funds-line" accent="#fb7185" body-class="cp-scroll">
    <template #right>
      <span v-if="rows.length" class="cp-hint">东财/新浪 · TOP{{ rows.length }} 合计 <span :class="total >= 0 ? 'up' : 'down'">{{ fmtYi(total) }}</span></span>
    </template>
    <div class="mf-head">
      <span>个股 · 主力净额/净占比</span>
      <span>成交额 · 现价</span>
    </div>
    <div class="cp-list">
      <div v-if="!rows.length && loaded" class="mf-empty">暂无主力资金排行数据（盘中或数据源不可用）</div>
      <CockpitQuoteRow
        v-for="(row, i) in rows" :key="row.code"
        :rank="i + 1" :name="row.name" :code="row.code"
        :price="row.price" :pct="row.pct"
        :net="row.net" :net-ratio="row.netRatio"
        :amount="row.amount ?? null"
        :series="row.series ?? null"
      />
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import request from '@/utils/http'
import CockpitPanel from '../components/CockpitPanel.vue'
import CockpitQuoteRow from '../components/CockpitQuoteRow.vue'
import { POLL } from '../lib/intervals'

interface MfRow {
  code: string; name: string; price: number; pct: number
  net: number; netRatio: number; amount?: number
  series?: { points: { t: string; p: number }[]; base: number | null }
}

const rows = ref<MfRow[]>([])
const loaded = ref(false)
const total = computed(() => rows.value.reduce((s, r) => s + (r.net ?? 0), 0))

async function load() {
  if (document.hidden) return
  try {
    const res = (await request.get({ url: '/api/v1/market/moneyflow', params: { n: 15 }, showErrorMessage: false })) as unknown as any[]
    if (Array.isArray(res) && res.length) rows.value = res
  } catch {
    /* 保持现有列表 */
  } finally {
    loaded.value = true
  }
}

const fmtYi = (wan: number) => {
  const sign = wan >= 0 ? '+' : '-'
  return sign + (Math.abs(wan) / 10000).toFixed(2) + '亿'
}

let timer: number | undefined
onMounted(() => {
  load()
  timer = window.setInterval(load, POLL.MONEYFLOW)
})
onBeforeUnmount(() => timer && window.clearInterval(timer))
</script>

<style scoped>
.cp-hint { font-size: 10px; color: #64748b; }
.mf-head { display: flex; justify-content: space-between; padding: 4px 8px; font-size: 10px; color: #64748b; }
.cp-list { display: flex; flex-direction: column; }
.mf-empty { padding: 24px 12px; text-align: center; font-size: 11px; color: #64748b; }
.up { color: #f87171; } .down { color: #4ade80; }
</style>
