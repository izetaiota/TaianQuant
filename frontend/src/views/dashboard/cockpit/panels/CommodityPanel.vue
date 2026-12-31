<template>
  <CockpitPanel title="大宗商品" icon="ri-copper-diamond-line" accent="#f5c542" body-class="cp-scroll">
    <template #right><span class="cp-hint">实时 · 30s</span></template>
    <div class="com-list">
      <div v-for="c in items" :key="c.code" class="com-row">
        <div class="com-name-col">
          <span class="com-name">{{ c.name }}</span>
          <span class="com-unit">{{ c.unit }}</span>
        </div>
        <div class="com-spark">
          <Sparkline :points="c.series.points" :base="c.series.base" :width="80" :height="24" fluid />
        </div>
        <div class="com-price-col">
          <span class="com-price" :class="cls(c.pct)">{{ fmtNum(c.price) }}</span>
          <span class="com-pct" :class="pill(c.pct)">{{ fmtPct(c.pct) }}</span>
        </div>
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import request from '@/utils/http'
import CockpitPanel from '../components/CockpitPanel.vue'
import Sparkline from '../../console/modules/Sparkline.vue'
import { COMMODITIES } from '../mock'

// 以 mock 为基底（保留迷你走势形状），实时价格/涨跌幅由后端覆盖
const items = ref(COMMODITIES.map((c) => ({ ...c })))

async function load() {
  try {
    const res = (await request.get({ url: '/api/v1/market/commodities', showErrorMessage: false })) as unknown as any[]
    if (Array.isArray(res) && res.length) {
      const map = new Map(res.map((r) => [r.code, r]))
      items.value = COMMODITIES.map((c) => {
        const r = map.get(c.code)
        return r && r.price != null ? { ...c, price: r.price, pct: r.pct ?? c.pct } : { ...c }
      })
    }
  } catch { /* keep demo */ }
}

const cls = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : '')
const pill = (v: number) => (v > 0 ? 'pill-up' : v < 0 ? 'pill-down' : '')
const fmtNum = (v: number) => v.toLocaleString('en-US', { maximumFractionDigits: v > 1000 ? 0 : 2 })
const fmtPct = (v: number) => (v >= 0 ? '+' : '') + v.toFixed(2) + '%'

onMounted(load)
</script>

<style scoped>
.cp-hint { font-size: 10px; color: #64748b; }
.com-list { display: flex; flex-direction: column; }
.com-row {
  display: grid; grid-template-columns: 1fr minmax(60px, 90px) auto;
  align-items: center; gap: 8px; padding: 7px 8px;
  border-bottom: 1px solid rgba(30, 41, 59, 0.5);
}
.com-name-col { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.com-name { font-size: 12px; font-weight: 600; color: #e2e8f0; }
.com-unit { font-size: 9px; color: #64748b; }
.com-spark { height: 24px; display: flex; align-items: center; color: #64748b; min-width: 0; }
.com-price-col { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; }
.com-price { font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; }
.com-pct { font-size: 10px; font-weight: 600; border-radius: 3px; padding: 0 4px; font-variant-numeric: tabular-nums; }
.up { color: #f87171; } .down { color: #4ade80; }
.pill-up { background: rgba(239, 68, 68, 0.15); color: #f87171; }
.pill-down { background: rgba(34, 197, 94, 0.15); color: #4ade80; }
</style>
