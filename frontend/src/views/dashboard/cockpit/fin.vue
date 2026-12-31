<template>
  <div class="fd" :class="{ 'fd--embedded': embedded }">
    <header class="fd-header">
      <div class="fd-brand">
        <span class="fd-logo">TQ</span>
        <h1 class="fd-h1">财报窗口<span class="fd-sub">EARNINGS WINDOW</span></h1>
      </div>
      <div class="fd-divider"></div>
      <div class="fd-tagline">财报日历 · 业绩预告 · 盈利榜 · 公司深度 · 同业对比</div>
      <nav class="fd-nav">
        <RouterLink v-if="!embedded" class="fd-link" to="/dashboard/console">← 返回工作台</RouterLink>
        <RouterLink class="fd-link" to="/cockpit">市场驾驶舱</RouterLink>
        <RouterLink class="fd-link" to="/cockpit/goods">商品价格</RouterLink>
        <span class="fd-link on">财报窗口</span>
      </nav>
    </header>

    <main class="fd-main">
      <div class="fd-row" style="flex: 1">
        <FinCalendarPanel class="fd-w22" />
        <FinForecastPanel class="fd-w28" />
        <FinIndustryPanel class="fd-w25" />
        <FinStockRankPanel class="fd-w25" />
      </div>
      <div class="fd-row" style="flex: 1.4">
        <FinCompanyPanel class="fd-w28" />
        <FinTrendPanel class="fd-w40" />
        <FinPeerPanel class="fd-w32" />
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
import FinCalendarPanel from './panels/FinCalendarPanel.vue'
import FinForecastPanel from './panels/FinForecastPanel.vue'
import FinIndustryPanel from './panels/FinIndustryPanel.vue'
import FinStockRankPanel from './panels/FinStockRankPanel.vue'
import FinCompanyPanel from './panels/FinCompanyPanel.vue'
import FinTrendPanel from './panels/FinTrendPanel.vue'
import FinPeerPanel from './panels/FinPeerPanel.vue'

const { embedded = false } = defineProps<{ embedded?: boolean }>()
</script>

<style scoped>
.fd { display: flex; flex-direction: column; height: 100vh; overflow: hidden; background: #031528; color: #e2e8f0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
.fd.fd--embedded { height: var(--art-full-height, calc(100vh - 120px)); border-radius: 8px; border: 1px solid rgba(51, 65, 85, 0.5); }
.fd-header { display: flex; align-items: center; gap: 12px; height: 40px; flex-shrink: 0; padding: 0 12px; border-bottom: 1px solid rgba(51, 65, 85, 0.5); background: linear-gradient(90deg, #031528, #061c36, #031528); }
.fd-brand { display: flex; align-items: center; gap: 10px; }
.fd-logo { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 6px; font-size: 11px; font-weight: 800; color: #061018; background: linear-gradient(135deg, #22d3ee, #38bdf8); box-shadow: 0 0 12px rgba(34, 211, 238, 0.45); }
.fd-h1 { margin: 0; font-size: 14px; font-weight: 700; letter-spacing: 0.08em; color: #f1f5f9; }
.fd-sub { margin-left: 8px; font-size: 8px; font-weight: 500; letter-spacing: 0.2em; color: rgba(56, 189, 248, 0.8); }
.fd-divider { width: 1px; height: 16px; background: #334155; }
.fd-tagline { font-size: 10px; color: #64748b; }
.fd-nav { margin-left: auto; display: flex; align-items: center; gap: 6px; }
.fd-link { font-size: 10px; color: #94a3b8; text-decoration: none; border: 1px solid rgba(51, 65, 85, 0.6); background: rgba(30, 41, 59, 0.4); padding: 3px 8px; border-radius: 4px; transition: all 0.15s; }
.fd-link:hover { border-color: rgba(34, 211, 238, 0.6); color: #67e8f9; }
.fd-link.on { border-color: rgba(34, 211, 238, 0.6); background: rgba(34, 211, 238, 0.1); color: #67e8f9; cursor: default; }
.fd-main { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 4px; padding: 4px; }
.fd-row { display: flex; gap: 4px; min-height: 0; }
.fd-row > * { min-width: 0; }
.fd-w22 { width: 22%; } .fd-w25 { width: 25%; } .fd-w28 { width: 28%; } .fd-w32 { width: 32%; } .fd-w40 { width: 40%; }
@media (max-width: 1024px) {
  .fd { height: auto; overflow: auto; }
  .fd-row { flex-direction: column; }
  .fd-row > * { width: 100%; height: 340px; }
}
</style>
