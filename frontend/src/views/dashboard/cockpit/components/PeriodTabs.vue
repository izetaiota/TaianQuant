<template>
  <div class="pt">
    <button
      v-for="p in PERIOD_OPTIONS" :key="p.value"
      class="pt-btn" :class="{ on: finState.period === p.value }"
      @click="setPeriod(p.value)"
    >{{ p.label }}</button>
  </div>
</template>

<script setup lang="ts">
// 宏观面板共用报告期切换（当期·披露中 / 上一期），状态在 finContext 同步
import { finState, setPeriod, PERIOD_OPTIONS } from '../store/finContext'
</script>

<style scoped>
.pt { display: flex; align-items: center; gap: 4px; font-size: 10px; }
.pt-btn {
  height: 22px; display: flex; align-items: center; padding: 0 8px; border-radius: 4px;
  border: none; background: transparent; color: #94a3b8; cursor: pointer; transition: all 0.15s;
}
.pt-btn:hover { color: #e2e8f0; }
.pt-btn.on { background: rgba(6, 182, 212, 0.2); color: #67e8f9; }
</style>
