<template>
  <CockpitPanel title="模型降价事件" icon="ri-notification-3-line" :accent="SERIES[3]" body-class="ev-body">
    <template #right>
      <span class="ev-cnt">{{ events.length }} 条</span>
    </template>
    <div class="ev">
      <AsyncContent :loading="loading" :error="error" :empty="false" @retry="refresh">
        <div v-if="events.length === 0" class="ev-empty">暂无价格事件</div>
        <div v-else class="ev-list">
          <div v-for="(e, i) in events" :key="i" class="ev-row">
            <span class="ev-date">{{ e.date }}</span>
            <span class="ev-text">{{ e.text }}</span>
          </div>
        </div>
      </AsyncContent>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import AsyncContent from '../components/AsyncContent.vue'
import { usePolling } from '../composables/usePolling'
import { api } from '../lib/api'
import { POLL } from '../lib/intervals'
import { SERIES } from '../lib/colors'

const { data: si, loading, error, refresh } = usePolling(() => api.spendIndex(), POLL.AA_MODELS)
const events = computed(() => si.value?.events ?? [])
</script>

<style scoped>
:deep(.ev-body) { padding: 8px; padding-top: 4px; display: flex; flex-direction: column; }
.ev { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.ev-cnt { font-size: 9px; color: #64748b; }
.ev-empty { display: flex; height: 100%; align-items: center; justify-content: center; font-size: 10px; color: #475569; }
.ev-list { min-height: 0; flex: 1; overflow-y: auto; }
.ev-row { display: flex; align-items: center; gap: 8px; border-radius: 4px; padding: 4px 6px; font-size: 10px; transition: background 0.15s; }
.ev-row:hover { background: rgba(30, 41, 59, 0.4); }
.ev-date { flex-shrink: 0; border-radius: 3px; background: rgba(51, 65, 85, 0.5); padding: 1px 4px; font-size: 9px; color: #94a3b8; font-variant-numeric: tabular-nums; }
.ev-text { color: #cbd5e1; }
</style>
