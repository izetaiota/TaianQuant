<!-- 板块热力图 / 大盘云图独立页面 -->
<template>
  <div class="market-heatmap-page">
    <CloudMapPanel />
  </div>
</template>

<script setup lang="ts">
  import CloudMapPanel from '@/views/dashboard/cockpit/panels/CloudMapPanel.vue'
  defineOptions({ name: 'MarketHeatmap' })
</script>

<style lang="scss" scoped>
  .market-heatmap-page {
    display: flex;
    flex-direction: column;
    width: 100%;
    height: var(--art-full-height, calc(100vh - 120px));
  }
</style>
