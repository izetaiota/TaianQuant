<template>
  <div class="gd" :class="{ 'gd--embedded': embedded }">
    <!-- Header -->
    <header class="gd-header">
      <div class="gd-brand">
        <span class="gd-logo">TQ</span>
        <h1 class="gd-h1">
          商品价格
          <span class="gd-sub">COMMODITY PRICES</span>
        </h1>
      </div>
      <div class="gd-divider"></div>
      <div class="gd-tagline">期货主力日线趋势 · 现货报价 · 现期基差</div>
      <nav class="gd-nav">
        <RouterLink v-if="!embedded" class="gd-link" to="/dashboard/console">← 返回工作台</RouterLink>
        <RouterLink class="gd-link" to="/cockpit">市场驾驶舱</RouterLink>
        <span class="gd-link on">商品价格</span>
        <RouterLink class="gd-link" to="/cockpit/fin">财报窗口</RouterLink>
      </nav>
    </header>

    <!-- Grid -->
    <main class="gd-main">
      <div class="gd-row" style="flex: 1">
        <GoodsTrendPanel class="gd-w3" group="pm" title="贵金属 · 国际金" accent="#f5c542" />
        <GoodsTrendPanel class="gd-w3" group="bm" title="基本金属" accent="#38bdf8" />
        <GoodsTrendPanel class="gd-w3" group="fer" title="黑色系" accent="#94a3b8" />
      </div>
      <div class="gd-row" style="flex: 1">
        <GoodsTrendPanel class="gd-w3" group="chem" title="能源化工" accent="#fb923c" />
        <GoodsTrendPanel class="gd-w3" group="agri" title="农产品" accent="#4ade80" />
        <GoodsTrendPanel class="gd-w3" group="intl" title="国际能源" accent="#f472b6" />
      </div>
      <div class="gd-row" style="flex: 2.2">
        <SpotPanel class="gd-w2" />
        <BasisPanel class="gd-w2" />
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
import GoodsTrendPanel from './panels/GoodsTrendPanel.vue'
import SpotPanel from './panels/SpotPanel.vue'
import BasisPanel from './panels/BasisPanel.vue'

const { embedded = false } = defineProps<{ embedded?: boolean }>()
</script>

<style scoped>
.gd {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
  background: #031528;
  color: #e2e8f0;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}
.gd.gd--embedded {
  height: var(--art-full-height, calc(100vh - 120px));
  border-radius: 8px;
  border: 1px solid rgba(51, 65, 85, 0.5);
}

.gd-header {
  display: flex; align-items: center; gap: 12px; height: 40px; flex-shrink: 0;
  padding: 0 12px; border-bottom: 1px solid rgba(51, 65, 85, 0.5);
  background: linear-gradient(90deg, #031528, #061c36, #031528);
}
.gd-brand { display: flex; align-items: center; gap: 10px; }
.gd-logo {
  display: inline-flex; align-items: center; justify-content: center;
  width: 24px; height: 24px; border-radius: 6px;
  font-size: 11px; font-weight: 800; color: #061018;
  background: linear-gradient(135deg, #22d3ee, #38bdf8);
  box-shadow: 0 0 12px rgba(34, 211, 238, 0.45);
}
.gd-h1 { margin: 0; font-size: 14px; font-weight: 700; letter-spacing: 0.08em; color: #f1f5f9; }
.gd-sub { margin-left: 8px; font-size: 8px; font-weight: 500; letter-spacing: 0.2em; color: rgba(56, 189, 248, 0.8); }
.gd-divider { width: 1px; height: 16px; background: #334155; }
.gd-tagline { font-size: 10px; color: #64748b; }
.gd-nav { margin-left: auto; display: flex; align-items: center; gap: 6px; }
.gd-link {
  font-size: 10px; color: #94a3b8; text-decoration: none;
  border: 1px solid rgba(51, 65, 85, 0.6); background: rgba(30, 41, 59, 0.4);
  padding: 3px 8px; border-radius: 4px; transition: all 0.15s;
}
.gd-link:hover { border-color: rgba(34, 211, 238, 0.6); color: #67e8f9; }
.gd-link.on { border-color: rgba(34, 211, 238, 0.6); background: rgba(34, 211, 238, 0.1); color: #67e8f9; cursor: default; }

.gd-main { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 4px; padding: 4px; }
.gd-row { display: flex; gap: 4px; min-height: 0; }
.gd-row > * { min-width: 0; }
.gd-w3 { width: 33.33%; }
.gd-w2 { width: 50%; }

@media (max-width: 1024px) {
  .gd { height: auto; overflow: auto; }
  .gd-row { flex-direction: column; }
  .gd-w3, .gd-w2 { width: 100%; height: 340px; }
}
</style>
