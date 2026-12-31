<template>
  <CockpitPanel title="个股盈利榜" icon="ri-bar-chart-2-line" accent="#34d399" body-class="fin-body">
    <template #right>
      <div class="fr-tools">
        <PeriodTabs />
        <span class="fr-sep" />
        <TabBar :tabs="TABS" :active="tab" accent="cyan" @change="(k) => (tab = k as Tab)" />
      </div>
    </template>
    <AsyncContent :loading="loading" :error="error" :empty="rows.length === 0" empty-message="当前非财报密集披露期" @retry="retry">
      <div class="fr-list">
        <div v-for="(s, i) in rows" :key="s.code" class="fr-row">
          <span class="fr-bar" :style="{ width: barW(s), background: barColor(s), opacity: 0.05 }" />
          <QuoteRow
            variant="plain" spark clickable
            :code="prefixCode(s.code)" :name="s.name" :unit="s.code" :rank="i + 1"
            @click="selectCompany(prefixCode(s.code), s.name)"
          >
            <template #sparkExtra>
              <template v-if="tab === 'profit'">
                <span class="fr-kv"><i>净利</i><b class="strong">{{ fmtYi(s.netProfit) }}</b></span>
                <span class="fr-kv"><i>增速</i><b :class="s.profitYoY >= 0 ? 'up' : 'down'">{{ fmtPct(s.profitYoY, 1) }}</b></span>
                <span class="fr-kv"><i>ROE</i><b class="dim">{{ s.roe.toFixed(1) }}%</b></span>
              </template>
              <template v-else>
                <span class="fr-kv"><i>增速</i><b :class="s.profitYoY >= 0 ? 'up' : 'down'">{{ fmtPct(s.profitYoY, 1) }}</b></span>
                <span class="fr-kv"><i>净利</i><b class="dim">{{ fmtYi(s.netProfit) }}</b></span>
                <span v-if="s.netProfit <= 0" :class="s.profitYoY > 0 ? 'amber' : 'down'">{{ s.profitYoY > 0 ? '扭亏' : '亏损' }}</span>
                <span v-else class="fr-kv"><i>ROE</i><b class="dim">{{ s.roe.toFixed(1) }}%</b></span>
              </template>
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
import TabBar from '../components/TabBar.vue'
import PeriodTabs from '../components/PeriodTabs.vue'
import { fmtYi, fmtPct } from '../lib/format'
import { useFinBoard, selectCompany } from '../store/finContext'
import { prefixCode } from '../lib/fin'
import type { FinBoardStock } from '../lib/api'

type Tab = 'profit' | 'growth'
const TABS = [
  { key: 'profit', label: '净利额' },
  { key: 'growth', label: '增速' },
]
const tab = ref<Tab>('profit')
const { board, error, loading, retry } = useFinBoard()

const rows = computed<FinBoardStock[]>(() => {
  const stocks = board.value?.stocks ?? []
  if (tab.value === 'profit') return stocks.slice(0, 20)
  const profit = stocks.filter((s) => s.netProfit > 0).sort((a, b) => b.profitYoY - a.profitYoY)
  const loss = stocks.filter((s) => s.netProfit <= 0)
  return [...profit, ...loss].slice(0, 20)
})

const maxV = computed(() => Math.max(...rows.value.map((s) => (tab.value === 'profit' ? s.netProfit : Math.max(s.profitYoY, 0))), 1))
const barW = (s: FinBoardStock) => `${(Math.max(tab.value === 'profit' ? s.netProfit : s.profitYoY, 0) / maxV.value) * 100}%`
const barColor = (s: FinBoardStock) => (tab.value === 'profit' ? '#fb7185' : s.profitYoY >= 0 ? '#fb7185' : '#34d399')
</script>

<style scoped>
:deep(.fin-body) { padding: 0; }
.fr-tools { display: flex; align-items: center; gap: 8px; }
.fr-sep { width: 1px; height: 12px; background: #334155; }
.fr-list { height: 100%; overflow-y: auto; padding: 2px 0; }
.fr-row { position: relative; width: 100%; }
.fr-bar { pointer-events: none; position: absolute; bottom: 0; left: 0; top: 0; }
.fr-kv { display: flex; align-items: center; gap: 4px; min-width: 0; }
.fr-kv i { font-style: normal; font-size: 9px; color: #64748b; }
.fr-kv b { font-size: 11px; font-variant-numeric: tabular-nums; color: #cbd5e1; }
.fr-kv b.strong { font-weight: 600; color: #e2e8f0; }
.fr-kv b.dim { color: #94a3b8; }
.up { color: #f87171; } .down { color: #4ade80; } .amber { color: #fbbf24; }
b.up { color: #f87171; font-weight: 600; } b.down { color: #4ade80; font-weight: 600; }
</style>
