<template>
  <CockpitPanel title="公司财报" icon="ri-file-text-line" accent="#22d3ee" body-class="fin-body">
    <template #right><span class="fco-name">{{ displayName }}</span></template>
    <div class="fco">
      <!-- 搜索框 -->
      <div ref="boxRef" class="fco-search">
        <input
          :value="input" placeholder="输入代码/名称" class="fco-input"
          @input="onInput" @keydown="(e) => onKeyDown(e, pick)"
          @focus="suggestions.length > 0 && (showSuggest = true)"
        />
        <div v-if="showSuggest && suggestions.length > 0" class="fco-sug">
          <button v-for="(s, i) in suggestions" :key="s.code" class="fco-sug-item" :class="{ on: i === highlightIdx }" @click="pick(s)">
            <span class="fco-sug-code">{{ s.code }}</span>
            <span class="fco-sug-name">{{ s.name }}</span>
          </button>
        </div>
      </div>
      <!-- 最近查看 -->
      <div v-if="finState.recent.length" class="fco-recent">
        <button
          v-for="c in finState.recent" :key="c.code"
          class="fco-chip" :class="{ on: c.code === finState.company.code }"
          @click="selectCompany(c.code, c.name)"
        >{{ c.name }}</button>
      </div>
      <!-- 指标卡 + 主营构成 -->
      <AsyncContent :loading="loading" :error="error" :empty="!r0" empty-message="暂无财报数据" :skeleton-rows="6" @retry="retry">
        <div v-if="main && r0" class="fco-body">
          <div class="fco-period">
            <span>报告期 <b>{{ quarterLabel(r0.date) || r0.label }}</b></span>
          </div>
          <div class="fco-scroll">
            <div class="fco-cards">
              <FinCard label="营收" :value="fmtYi(r0.revenue)" :sub="pct(r0.revenueYoY)" :sub-cls="cls(r0.revenueYoY)" />
              <FinCard label="净利" :value="fmtYi(r0.netProfit)" :sub="pct(r0.profitYoY)" :sub-cls="cls(r0.profitYoY)" />
              <FinCard label="ROE" :value="`${r0.roe.toFixed(1)}%`" />
              <FinCard label="EPS" :value="r0.eps.toFixed(2)" />
              <FinCard label="毛利率" :value="`${r0.grossMargin.toFixed(0)}%`" />
              <FinCard label="净利率" :value="`${r0.netMargin.toFixed(0)}%`" />
              <FinCard label="资产负债率" :value="`${r0.debtRatio.toFixed(1)}%`" />
              <FinCard label="ROIC" :value="`${r0.roic.toFixed(1)}%`" />
              <FinCard label="每股OCF" :value="r0.ocfPerShare.toFixed(2)" />
              <FinCard label="经营现金流" :value="fmtYi(main.cash.operate)" />
              <FinCard label="自由现金流" :value="fmtYi(main.cash.free)" />
              <FinCard label="应收账款" :value="fmtYi(main.balance.accountsReceivable)" />
            </div>
            <template v-if="main.mainop.length">
              <div class="fco-mtitle">
                主营构成
                <span class="fco-legend">
                  <i class="cyan" />收入
                  <template v-if="hasMainopProfit"><i class="amber" />利润</template>
                </span>
              </div>
              <div class="fco-ops">
                <div v-for="m in main.mainop.slice(0, 5)" :key="m.name" class="fco-op">
                  <span class="fco-op-name" :title="m.name">{{ m.name }}</span>
                  <span class="fco-op-bars">
                    <span class="fco-op-inc" :style="{ width: `${Math.min(100, m.incomeRatio * 100)}%` }" />
                    <span v-if="m.profitRatio != null" class="fco-op-pft" :style="{ width: `${Math.min(100, m.profitRatio * 100)}%` }" />
                  </span>
                  <span class="fco-op-v">{{ fmtYi(m.income) }}</span>
                  <span v-if="m.profitRatio != null" class="fco-op-pr">{{ (m.profitRatio * 100).toFixed(0) }}%</span>
                  <span v-else class="fco-op-pr">占 {{ (m.incomeRatio * 100).toFixed(0) }}%</span>
                  <span class="fco-op-mg">{{ m.margin != null ? `毛利 ${(m.margin * 100).toFixed(0)}%` : '三季不披露' }}</span>
                </div>
              </div>
            </template>
          </div>
        </div>
      </AsyncContent>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import AsyncContent from '../components/AsyncContent.vue'
import FinCard from '../components/FinCard.vue'
import { useStockSearch } from '../composables/useStockSearch'
import { useFinMain, finState, selectCompany } from '../store/finContext'
import { fmtYi } from '../lib/format'
import { prefixCode, quarterLabel } from '../lib/fin'
import type { StockSearchResult } from '../lib/api'

const { main, error, loading, retry } = useFinMain()
const { input, suggestions, showSuggest, highlightIdx, triggerSearch, onKeyDown } = useStockSearch()
const boxRef = ref<HTMLElement | null>(null)

const r0 = computed(() => main.value?.reports?.[0])
const hasMainopProfit = computed(() => Boolean(main.value?.mainop?.some((m: any) => m.profitRatio != null)))
const displayName = computed(() => main.value?.name || finState.company.name)

const onInput = (e: Event) => triggerSearch((e.target as HTMLInputElement).value)
const pick = (s: StockSearchResult) => {
  selectCompany(prefixCode(s.code), s.name)
  showSuggest.value = false
}

const cls = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : 'mut')
const pct = (v: number) => `${v > 0 ? '+' : ''}${v.toFixed(1)}%`

const onClickOutside = (e: MouseEvent) => {
  if (boxRef.value && !boxRef.value.contains(e.target as Node)) showSuggest.value = false
}
onMounted(() => document.addEventListener('mousedown', onClickOutside))
onBeforeUnmount(() => document.removeEventListener('mousedown', onClickOutside))
</script>

<style scoped>
:deep(.fin-body) { padding: 0; }
.fco-name { max-width: 110px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 10px; color: #67e8f9; }
.fco { display: flex; height: 100%; min-height: 0; flex-direction: column; gap: 4px; padding: 6px; }
.fco-search { position: relative; flex-shrink: 0; }
.fco-input { height: 24px; width: 100%; border: none; border-radius: 4px; background: rgba(30, 41, 59, 0.6); padding: 0 8px; font-size: 11px; color: #e2e8f0; }
.fco-input:focus { outline: none; box-shadow: inset 0 0 0 1px rgba(6, 182, 212, 0.5); }
.fco-input::placeholder { font-size: 9px; color: #64748b; }
.fco-sug { position: absolute; left: 0; right: 0; top: 26px; z-index: 20; overflow: hidden; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; background: #051b32; box-shadow: 0 6px 16px rgba(0, 0, 0, 0.4); }
.fco-sug-item { display: flex; height: 22px; width: 100%; align-items: center; gap: 8px; border: none; background: transparent; padding: 0 8px; text-align: left; cursor: pointer; }
.fco-sug-item:hover, .fco-sug-item.on { background: rgba(30, 41, 59, 0.6); }
.fco-sug-code { width: 62px; flex-shrink: 0; font-size: 9px; color: #64748b; font-variant-numeric: tabular-nums; }
.fco-sug-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px; color: #e2e8f0; }
.fco-recent { display: flex; height: 18px; flex-shrink: 0; align-items: center; gap: 4px; overflow: hidden; }
.fco-chip { flex-shrink: 0; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px; background: transparent; padding: 0 6px; font-size: 9px; line-height: 14px; color: #94a3b8; cursor: pointer; }
.fco-chip.on { border-color: rgba(6, 182, 212, 0.6); background: rgba(6, 182, 212, 0.1); color: #67e8f9; }
.fco-body { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.fco-period { display: flex; flex-shrink: 0; justify-content: space-between; padding: 0 2px 2px; font-size: 9px; color: #64748b; }
.fco-period b { color: #94a3b8; font-weight: 500; }
.fco-scroll { min-height: 0; flex: 1; overflow-y: auto; }
.fco-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px; }
.fco-mtitle { display: flex; align-items: center; gap: 8px; padding: 6px 2px 2px; font-size: 9px; font-weight: 500; text-transform: uppercase; letter-spacing: 0.15em; color: #64748b; }
.fco-legend { display: flex; align-items: center; gap: 4px; font-size: 8px; text-transform: none; letter-spacing: normal; color: #64748b; }
.fco-legend i { display: inline-block; height: 3px; width: 8px; border-radius: 1px; }
.fco-legend i.cyan { background: rgba(34, 211, 238, 0.6); } .fco-legend i.amber { background: rgba(245, 158, 11, 0.6); }
.fco-ops { display: flex; flex-direction: column; }
.fco-op { display: flex; height: 18px; align-items: center; gap: 6px; padding: 0 2px; font-size: 10px; font-variant-numeric: tabular-nums; }
.fco-op-name { width: 72px; flex-shrink: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #cbd5e1; }
.fco-op-bars { display: flex; height: 8px; min-width: 0; flex: 1; align-items: center; gap: 2px; }
.fco-op-inc { height: 6px; border-radius: 2px; background: rgba(34, 211, 238, 0.5); }
.fco-op-pft { height: 6px; border-radius: 2px; background: rgba(245, 158, 11, 0.5); }
.fco-op-v { width: 52px; flex-shrink: 0; text-align: right; color: #94a3b8; }
.fco-op-pr { width: 40px; flex-shrink: 0; text-align: right; font-size: 9px; color: rgba(251, 191, 36, 0.8); }
.fco-op-mg { width: 56px; flex-shrink: 0; text-align: right; font-size: 9px; color: #64748b; }
.up { color: #f87171; } .down { color: #4ade80; } .mut { color: #64748b; }
</style>
