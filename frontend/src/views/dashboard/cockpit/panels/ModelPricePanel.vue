<template>
  <CockpitPanel title="大模型价格表" icon="ri-table-line" :accent="SERIES[2]" body-class="mp-body">
    <template #right>
      <span class="mp-cnt">{{ aa ? priceable.length : '—' }} 个</span>
    </template>
    <div class="mp">
      <AsyncContent :loading="loading" :error="error" :empty="false" @retry="refresh">
        <div v-if="aa" class="mp-scroll">
          <table class="mp-table">
            <thead>
              <tr>
                <th class="mp-th-name">模型</th>
                <th v-for="c in COLS" :key="c.key" :class="{ on: sortKey === c.key }" @click="setSort(c.key)">
                  {{ c.label }}{{ sortKey === c.key ? (dir === -1 ? ' ↓' : ' ↑') : '' }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in rows" :key="m.slug">
                <td class="mp-name">
                  <div class="mp-n">{{ m.name }}</div>
                  <div class="mp-v">{{ m.vendor }}</div>
                </td>
                <td class="mono dim">{{ m.intel != null ? m.intel.toFixed(1) : '—' }}</td>
                <td class="mono dim2">{{ fmtUsd(m.input) }}</td>
                <td class="mono strong">{{ fmtUsd(m.output) }}</td>
                <td class="mono dim2">{{ fmtUsd(m.taskCost) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="mp-foot">{{ aa?.source ?? '' }}</div>
      </AsyncContent>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import AsyncContent from '../components/AsyncContent.vue'
import { usePolling } from '../composables/usePolling'
import { api } from '../lib/api'
import { POLL } from '../lib/intervals'
import { SERIES } from '../lib/colors'

type SortKey = 'intel' | 'input' | 'output' | 'taskCost'
const COLS: { key: SortKey; label: string }[] = [
  { key: 'intel', label: '智能' },
  { key: 'input', label: '输入$' },
  { key: 'output', label: '输出$' },
  { key: 'taskCost', label: '任务成本' },
]

const fmtUsd = (v: number | null) =>
  v == null ? '—' : v >= 1000 ? `$${(v / 1000).toFixed(1)}k` : v >= 100 ? `$${v.toFixed(0)}` : v >= 10 ? `$${v.toFixed(1)}` : `$${v.toFixed(2)}`

const sortKey = ref<SortKey>('intel')
const dir = ref<1 | -1>(-1)
const { data: aa, loading, error, refresh } = usePolling(() => api.aaModels(), POLL.AA_MODELS)

const priceable = computed(() => (aa.value?.models ?? []).filter((m) => m.output != null || m.input != null))
const rows = computed(() =>
  [...priceable.value].sort((a, b) => {
    const av = a[sortKey.value], bv = b[sortKey.value]
    if (av == null && bv == null) return 0
    if (av == null) return 1
    if (bv == null) return -1
    return (av - bv) * dir.value
  }),
)
function setSort(k: SortKey) {
  if (sortKey.value === k) dir.value = dir.value === -1 ? 1 : -1
  else { sortKey.value = k; dir.value = -1 }
}
</script>

<style scoped>
:deep(.mp-body) { padding: 8px; padding-top: 4px; display: flex; flex-direction: column; }
.mp { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.mp-cnt { font-size: 9px; color: #64748b; }
.mp-scroll { min-height: 0; flex: 1; overflow-y: auto; }
.mp-table { width: 100%; font-size: 10px; border-collapse: collapse; }
.mp-table thead { position: sticky; top: 0; z-index: 10; background: #051b32; }
.mp-table th { padding: 4px; font-size: 9px; font-weight: 500; color: #64748b; }
.mp-th-name { text-align: left; }
.mp-table th:not(.mp-th-name) { text-align: right; cursor: pointer; user-select: none; }
.mp-table th.on { color: #c4b5fd; }
.mp-table th:not(.mp-th-name):hover { color: #cbd5e1; }
.mp-table td { padding: 3px 4px; border-top: 1px solid rgba(30, 41, 59, 0.5); }
.mp-table tbody tr:hover { background: rgba(30, 41, 59, 0.3); }
.mp-name { max-width: 150px; }
.mp-n { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #e2e8f0; }
.mp-v { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 9px; color: #64748b; }
.mono { text-align: right; font-variant-numeric: tabular-nums; }
.dim { color: #cbd5e1; } .dim2 { color: #94a3b8; } .strong { font-weight: 600; color: #e2e8f0; }
.mp-foot { padding-top: 4px; text-align: right; font-size: 9px; color: #475569; }
</style>
