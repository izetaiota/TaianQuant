<template>
  <div class="ad" :class="{ 'ad--embedded': embedded }">
    <header class="ad-header">
      <div class="ad-brand">
        <span class="ad-logo">TQ</span>
        <h1 class="ad-h1">AI 行业观察<span class="ad-sub">AI INDUSTRY WATCH</span></h1>
      </div>
      <div class="ad-divider"></div>
      <div class="ad-tagline">Token 消耗 · 模型价格趋势 · 降价事件 · 性价比 · 基础设施 ROI</div>
      <nav class="ad-nav">
        <RouterLink class="ad-link" to="/cockpit">市场驾驶舱</RouterLink>
        <RouterLink class="ad-link" to="/cockpit/goods">商品价格</RouterLink>
        <RouterLink class="ad-link" to="/cockpit/fin">财报窗口</RouterLink>
        <span class="ad-link on">AI 观察</span>
      </nav>
    </header>

    <main class="ad-main">
      <div class="ad-row" style="flex: 1.2">
        <OpenRouterPanel class="ad-w55" />
        <InfraRoiPanel class="ad-w45" />
      </div>
      <div class="ad-row" style="flex: 1">
        <TtsiTrendPanel class="ad-w30" />
        <ValueScatterPanel class="ad-w30" />
        <ModelPricePanel class="ad-w25" />
        <EventPanel class="ad-w15" />
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
import OpenRouterPanel from './panels/OpenRouterPanel.vue'
import InfraRoiPanel from './panels/InfraRoiPanel.vue'
import TtsiTrendPanel from './panels/TtsiTrendPanel.vue'
import ValueScatterPanel from './panels/ValueScatterPanel.vue'
import ModelPricePanel from './panels/ModelPricePanel.vue'
import EventPanel from './panels/EventPanel.vue'

const { embedded = false } = defineProps<{ embedded?: boolean }>()
</script>

<style scoped>
.ad { display: flex; flex-direction: column; height: 100vh; overflow: hidden; background: #031528; color: #e2e8f0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
.ad.ad--embedded { height: var(--art-full-height, calc(100vh - 120px)); border-radius: 8px; border: 1px solid rgba(51, 65, 85, 0.5); }
.ad-header { display: flex; align-items: center; gap: 12px; height: 40px; flex-shrink: 0; padding: 0 12px; border-bottom: 1px solid rgba(51, 65, 85, 0.5); background: linear-gradient(90deg, #031528, #061c36, #031528); }
.ad-brand { display: flex; align-items: center; gap: 10px; }
.ad-logo { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 6px; font-size: 11px; font-weight: 800; color: #061018; background: linear-gradient(135deg, #a78bfa, #8b5cf6); box-shadow: 0 0 12px rgba(139, 92, 246, 0.45); }
.ad-h1 { margin: 0; font-size: 14px; font-weight: 700; letter-spacing: 0.08em; color: #f1f5f9; }
.ad-sub { margin-left: 8px; font-size: 8px; font-weight: 500; letter-spacing: 0.2em; color: rgba(167, 139, 250, 0.8); }
.ad-divider { width: 1px; height: 16px; background: #334155; }
.ad-tagline { font-size: 10px; color: #64748b; }
.ad-nav { margin-left: auto; display: flex; align-items: center; gap: 6px; }
.ad-link { font-size: 10px; color: #94a3b8; text-decoration: none; border: 1px solid rgba(51, 65, 85, 0.6); background: rgba(30, 41, 59, 0.4); padding: 3px 8px; border-radius: 4px; transition: all 0.15s; }
.ad-link:hover { border-color: rgba(167, 139, 250, 0.6); color: #c4b5fd; }
.ad-link.on { border-color: rgba(167, 139, 250, 0.6); background: rgba(139, 92, 246, 0.12); color: #c4b5fd; cursor: default; }
.ad-main { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 4px; padding: 4px; }
.ad-row { display: flex; gap: 4px; min-height: 0; }
.ad-row > * { min-width: 0; }
.ad-w15 { width: 15%; } .ad-w25 { width: 25%; } .ad-w30 { width: 30%; } .ad-w45 { width: 45%; } .ad-w55 { width: 55%; }
@media (max-width: 1024px) {
  .ad { height: auto; overflow: auto; }
  .ad-row { flex-direction: column; }
  .ad-row > * { width: 100%; height: 340px; }
}
</style>
