<template>
  <div class="tabbar">
    <button
      v-for="t in tabs"
      :key="String(t.key)"
      class="tab"
      :class="[size === 'xs' ? 'tab-xs' : 'tab-sm', active === t.key ? 'is-active' : '']"
      :style="active === t.key ? activeStyle : undefined"
      @click="$emit('change', t.key)"
    >
      {{ t.label }}
    </button>
  </div>
</template>

<script setup lang="ts">
// 统一标签栏/分段控件
import { computed } from 'vue'

type Key = string | number
type Accent = 'cyan' | 'amber' | 'violet' | 'emerald' | 'rose'

const props = withDefaults(
  defineProps<{
    tabs: { key: Key; label: string }[]
    active: Key
    accent?: Accent
    size?: 'xs' | 'sm'
  }>(),
  { accent: 'cyan', size: 'sm' },
)

defineEmits<{ change: [key: Key] }>()

const ACCENT: Record<Accent, { bg: string; color: string }> = {
  cyan: { bg: 'rgba(6,182,212,0.2)', color: '#67e8f9' },
  amber: { bg: 'rgba(245,158,11,0.2)', color: '#fcd34d' },
  violet: { bg: 'rgba(139,92,246,0.2)', color: '#c4b5fd' },
  emerald: { bg: 'rgba(16,185,129,0.2)', color: '#6ee7b7' },
  rose: { bg: 'rgba(244,63,94,0.2)', color: '#fda4af' },
}

const activeStyle = computed(() => ({ background: ACCENT[props.accent].bg, color: ACCENT[props.accent].color }))
</script>

<style scoped>
.tabbar {
  display: flex;
  align-items: center;
  gap: 4px;
}
.tab {
  border: none;
  background: transparent;
  border-radius: 4px;
  color: #94a3b8;
  cursor: pointer;
  transition: color 0.15s, background 0.15s;
}
.tab:hover {
  color: #e2e8f0;
}
.tab-xs {
  font-size: 10px;
  padding: 1px 6px;
}
.tab-sm {
  font-size: 11px;
  padding: 1px 8px;
}
</style>
