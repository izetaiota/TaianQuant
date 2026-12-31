<template>
  <span class="chip" :style="style">
    <span v-if="dot" class="chip-dot" />
    <slot />
  </span>
</template>

<script setup lang="ts">
// 彩色边框徽标
import { computed } from 'vue'

type Tone = 'rose' | 'emerald' | 'cyan' | 'amber' | 'slate'

const props = withDefaults(defineProps<{ tone: Tone; dot?: boolean }>(), { dot: false })

const TONE: Record<Tone, { border: string; bg: string; color: string }> = {
  rose: { border: 'rgba(251,113,133,0.6)', bg: 'rgba(251,113,133,0.1)', color: '#fda4af' },
  emerald: { border: 'rgba(52,211,153,0.6)', bg: 'rgba(52,211,153,0.1)', color: '#6ee7b7' },
  cyan: { border: 'rgba(34,211,238,0.6)', bg: 'rgba(34,211,238,0.1)', color: '#67e8f9' },
  amber: { border: 'rgba(251,191,36,0.6)', bg: 'rgba(251,191,36,0.1)', color: '#fcd34d' },
  slate: { border: 'rgba(100,116,139,0.6)', bg: 'rgba(100,116,139,0.1)', color: '#94a3b8' },
}

const style = computed(() => {
  const t = TONE[props.tone]
  return { border: `1px solid ${t.border}`, background: t.bg, color: t.color }
})
</script>

<style scoped>
.chip {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 2px;
  border-radius: 4px;
  padding: 0 2px;
  font-size: 9px;
  line-height: 12px;
}
.chip-dot {
  display: inline-block;
  height: 3px;
  width: 3px;
  border-radius: 50%;
  background: #fbbf24;
}
</style>
