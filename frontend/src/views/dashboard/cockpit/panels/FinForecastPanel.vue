<template>
  <CockpitPanel title="业绩预告" icon="ri-flashlight-line" accent="#fbbf24" body-class="fin-body">
    <template #right>
      <div v-if="stats && hasItems" class="fc-stat">
        <span class="up">预喜 {{ stats.good }}▲</span>
        <span class="down">预悲 {{ stats.bad }}▼</span>
        <span class="mut">未定 {{ stats.neutral }}</span>
      </div>
    </template>
    <AsyncContent :loading="loading" :error="error" :empty="!data || !hasItems" empty-message="当前非业绩预告密集披露期" @retry="reload">
      <div class="fc-wrap">
        <div class="fc-bar">
          <div v-if="stats!.good > 0" class="fc-seg up-bg" :style="{ width: pct(stats!.good) }" />
          <div v-if="stats!.bad > 0" class="fc-seg down-bg" :style="{ width: pct(stats!.bad) }" />
          <div v-if="stats!.neutral > 0" class="fc-seg mut-bg" :style="{ width: pct(stats!.neutral) }" />
        </div>
        <div class="fc-list">
          <QuoteRow
            v-for="it in data!.items" :key="it.date + '-' + it.code"
            variant="plain" spark clickable
            :code="prefixCode(it.code)" :name="it.name" :unit="it.code"
            @click="selectCompany(prefixCode(it.code), it.name)"
          >
            <template #leadTop><span class="fc-date">{{ it.date.slice(5) }}</span></template>
            <template #leadBottom>
              <ToneChip :tone="toneOf(it.type)" :dot="it.type === '首亏'">{{ it.type }}</ToneChip>
            </template>
            <template #sparkExtra>
              <span class="fc-kv"><i>净利</i><b>{{ fmtYi(it.profitLow) }}~{{ fmtYi(it.profitHigh) }}</b></span>
              <span class="fc-kv"><i>同比</i><b :class="cls((it.yoyLow + it.yoyHigh) / 2)">{{ fmtPct(it.yoyLow, 1) }}~{{ fmtPct(it.yoyHigh, 1) }}</b></span>
            </template>
          </QuoteRow>
        </div>
      </div>
    </AsyncContent>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import AsyncContent from '../components/AsyncContent.vue'
import ToneChip from '../components/ToneChip.vue'
import { usePolling } from '../composables/usePolling'
import { api } from '../lib/api'
import { POLL } from '../lib/intervals'
import { fmtYi, fmtPct } from '../lib/format'
import { finState, selectCompany } from '../store/finContext'
import { prefixCode, forecastTone } from '../lib/fin'

const { data, error, loading, refresh } = usePolling(() => api.financeForecast(finState.period), POLL.FIN)
const reload = () => refresh()

const stats = computed(() => data.value?.stats)
const hasItems = computed(() => (data.value?.items.length ?? 0) > 0)
const total = computed(() => (stats.value ? stats.value.good + stats.value.bad + stats.value.neutral : 0))

const pct = (n: number) => `${total.value ? (n / total.value) * 100 : 0}%`
const cls = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : 'mut')
const toneOf = (t: string) => {
  const tone = forecastTone(t)
  return tone === 'good' ? 'rose' : tone === 'bad' ? 'emerald' : 'slate'
}
</script>

<style scoped>
:deep(.fin-body) { padding: 0; display: flex; flex-direction: column; }
.fc-stat { display: flex; align-items: center; gap: 8px; font-size: 10px; font-variant-numeric: tabular-nums; }
.fc-wrap { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.fc-bar { display: flex; height: 3px; width: 100%; flex-shrink: 0; }
.fc-seg { height: 100%; }
.up-bg { background: #fb7185; } .down-bg { background: #34d399; } .mut-bg { background: #475569; }
.fc-list { min-height: 0; flex: 1; overflow-y: auto; padding: 2px 0; }
.fc-date { font-size: 9px; color: #64748b; font-variant-numeric: tabular-nums; }
.fc-kv { display: flex; align-items: center; gap: 4px; min-width: 0; overflow: hidden; white-space: nowrap; }
.fc-kv i { font-style: normal; font-size: 9px; color: #64748b; flex-shrink: 0; white-space: nowrap; }
.fc-kv b { font-size: 11px; font-weight: 400; color: #cbd5e1; font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.up { color: #f87171; } .down { color: #4ade80; } .mut { color: #64748b; }
</style>
