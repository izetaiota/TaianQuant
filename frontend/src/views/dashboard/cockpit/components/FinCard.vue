<template>
  <div class="fcard">
    <div class="fcard-l">{{ label }}</div>
    <div class="fcard-b">
      <span class="fcard-v">{{ value }}</span>
      <span v-if="sub" class="fcard-s" :class="subCls">{{ sub }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{ label: string; value: string; sub?: string; subCls?: string }>()
</script>

<style scoped>
.fcard { display: flex; height: 32px; min-width: 0; flex-direction: column; justify-content: space-between; border-radius: 4px; background: rgba(30, 41, 59, 0.4); padding: 4px 6px; }
.fcard-l { font-size: 9px; line-height: 10px; color: #64748b; }
.fcard-b { display: flex; align-items: baseline; justify-content: space-between; gap: 4px; }
.fcard-v { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px; font-weight: 600; color: #e2e8f0; font-variant-numeric: tabular-nums; }
.fcard-s { flex-shrink: 0; font-size: 9px; font-variant-numeric: tabular-nums; }
.up { color: #f87171; } .down { color: #4ade80; } .mut { color: #64748b; }
</style>
