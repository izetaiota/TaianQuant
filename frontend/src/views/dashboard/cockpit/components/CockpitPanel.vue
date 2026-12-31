<template>
  <section class="cp-panel" :class="{ 'cp-panel--zoomed': isZoomed }">
    <header class="cp-panel-head">
      <span class="cp-accent" :style="{ background: accent }"></span>
      <i v-if="icon" :class="icon" class="cp-panel-icon" :style="{ color: accent }"></i>
      <h2 class="cp-panel-title">{{ title }}</h2>
      <div class="cp-panel-right">
        <slot name="right" />
        <button
          v-if="zoomable"
          type="button"
          class="cp-zoom-btn"
          :class="{ on: isZoomed }"
          :title="isZoomed ? '缩小' : '放大'"
          @click="toggleZoom"
        >
          <svg v-if="!isZoomed" class="cp-zoom-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="11" cy="11" r="8" />
            <line x1="21" y1="21" x2="16.65" y2="16.65" />
            <line x1="11" y1="8" x2="11" y2="14" />
            <line x1="8" y1="11" x2="14" y2="11" />
          </svg>
          <svg v-else class="cp-zoom-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="11" cy="11" r="8" />
            <line x1="21" y1="21" x2="16.65" y2="16.65" />
            <line x1="8" y1="11" x2="14" y2="11" />
          </svg>
        </button>
      </div>
    </header>
    <div class="cp-panel-body" :class="bodyClass">
      <slot />
    </div>
    <Teleport to="body">
      <div v-if="isZoomed" class="cp-zoom-backdrop" @click="toggleZoom"></div>
    </Teleport>
  </section>
</template>

<script setup lang="ts">
import { ref, onBeforeUnmount, watch } from 'vue'

withDefaults(defineProps<{
  title: string
  icon?: string
  accent?: string
  bodyClass?: string
  zoomable?: boolean
}>(), {
  accent: '#38bdf8',
  bodyClass: '',
  zoomable: true,
})

const isZoomed = ref(false)
function toggleZoom() { isZoomed.value = !isZoomed.value }

function onKey(e: KeyboardEvent) { if (e.key === 'Escape') isZoomed.value = false }
watch(isZoomed, (on) => {
  if (on) window.addEventListener('keydown', onKey)
  else window.removeEventListener('keydown', onKey)
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<style scoped>
.cp-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  border-radius: 6px;
  border: 1px solid rgba(51, 65, 85, 0.4);
  background: rgba(5, 27, 50, 0.9);
  box-shadow: 0 0 24px rgba(0, 0, 0, 0.35);
  backdrop-filter: blur(4px);
  overflow: hidden;
}

.cp-panel-head {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 32px;
  flex-shrink: 0;
  padding: 0 10px;
  border-bottom: 1px solid rgba(51, 65, 85, 0.4);
}

.cp-accent {
  display: inline-block;
  width: 4px;
  height: 14px;
  border-radius: 2px;
  flex-shrink: 0;
}

.cp-panel-icon {
  font-size: 14px;
  flex-shrink: 0;
}

.cp-panel-title {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cp-panel-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.cp-zoom-btn {
  display: inline-flex; align-items: center; justify-content: center;
  width: 22px; height: 22px; flex-shrink: 0;
  border: 1px solid rgba(51, 65, 85, 0.6);
  background: rgba(30, 41, 59, 0.4);
  color: #94a3b8; border-radius: 4px; cursor: pointer;
  transition: all 0.15s;
}
.cp-zoom-btn:hover { border-color: rgba(34, 211, 238, 0.6); color: #67e8f9; }
.cp-zoom-btn.on { border-color: rgba(34, 211, 238, 0.6); background: rgba(34, 211, 238, 0.1); color: #67e8f9; }
.cp-zoom-icon { width: 12px; height: 12px; display: block; }

/* 放大态：铺满驾驶舱视口的浮层 */
.cp-panel--zoomed {
  position: fixed;
  inset: 24px;
  height: auto;
  z-index: 1001;
  border-color: rgba(34, 211, 238, 0.5);
  box-shadow: 0 0 32px rgba(34, 211, 238, 0.18);
}
.cp-zoom-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(3, 21, 40, 0.72);
  backdrop-filter: blur(2px);
}

.cp-panel-body {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.cp-panel-body.cp-scroll {
  overflow-y: auto;
  padding: 4px;
}
.cp-panel-body.cp-scroll::-webkit-scrollbar {
  width: 6px;
}
.cp-panel-body.cp-scroll::-webkit-scrollbar-thumb {
  background: rgba(51, 65, 85, 0.6);
  border-radius: 3px;
}
</style>
