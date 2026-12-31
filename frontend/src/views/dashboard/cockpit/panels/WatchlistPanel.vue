<template>
  <CockpitPanel title="自选股" icon="ri-star-line" accent="#fbbf24" body-class="wl-body">
    <template #right><span class="cp-hint">{{ layoutStore.watchlist.length }}只 · 实时</span></template>
    <div class="wl-wrap">
      <div class="wl-add">
        <div class="wl-search">
          <input
            :value="input"
            placeholder="代码/名称，如 600519 / 茅台"
            class="wl-input"
            @input="onInput"
            @keydown="onKey"
            @focus="showSuggest = suggestions.length > 0"
          />
          <div v-if="showSuggest && suggestions.length" class="wl-suggest">
            <button
              v-for="(s, i) in suggestions" :key="s.code"
              class="wl-sug" :class="{ 'is-hi': i === highlightIdx }"
              @mousedown.prevent="pick(s)"
            >
              <span class="wl-sug-name">{{ s.name }}</span>
              <span class="wl-sug-code">{{ s.code }}</span>
            </button>
          </div>
        </div>
        <button class="wl-btn" @click="addManual">加</button>
      </div>
      <div class="wl-list">
        <QuoteRow
          v-for="s in layoutStore.watchlist" :key="s.code"
          :code="s.code" :name="s.name" spark flow removable
          @remove="remove(s.code)"
        />
        <div v-if="!layoutStore.watchlist.length" class="wl-empty">列表为空，搜索代码/名称添加自选股</div>
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import { useStockSearch } from '../composables/useStockSearch'
import { toMarketCode } from '../lib/code'
import { useCockpitLayoutStore } from '../store/layoutStore'
import type { StockSearchResult } from '../lib/api'

const layoutStore = useCockpitLayoutStore()
const { input, suggestions, showSuggest, highlightIdx, triggerSearch, clear, onKeyDown } = useStockSearch()

function onInput(e: Event) {
  triggerSearch((e.target as HTMLInputElement).value)
}
function onKey(e: KeyboardEvent) {
  onKeyDown(e, pick)
}
function addRow(code: string, name: string) {
  layoutStore.addWatchlistRow(code, name)
}
function pick(s: StockSearchResult) {
  addRow(s.code, s.name)
  clear()
}
function addManual() {
  const v = input.value.trim()
  if (!v) return
  if (/^\d{6}$/.test(v) || /^(sh|sz|bj)\d{6}$/i.test(v)) {
    addRow(toMarketCode(v), v)
    clear()
  } else if (suggestions.value.length) {
    pick(suggestions.value[0])
  }
}
function remove(code: string) {
  layoutStore.removeWatchlistRow(code)
}
</script>

<style scoped>
.cp-hint { font-size: 10px; color: #64748b; }
:deep(.wl-body) { padding: 0; }
.wl-wrap { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.wl-add { display: flex; gap: 4px; padding: 6px; border-bottom: 1px solid rgba(51, 65, 85, 0.3); flex-shrink: 0; }
.wl-search { position: relative; flex: 1; min-width: 0; }
.wl-input {
  width: 100%; box-sizing: border-box; border: 1px solid rgba(51, 65, 85, 0.5); background: rgba(30, 41, 59, 0.4);
  border-radius: 3px; padding: 2px 6px; font-size: 11px; color: #e2e8f0; outline: none;
}
.wl-input::placeholder { color: #475569; }
.wl-suggest {
  position: absolute; left: 0; right: 0; top: calc(100% + 2px); z-index: 20;
  background: #0f172a; border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 4px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5); overflow: hidden; max-height: 240px; overflow-y: auto;
}
.wl-sug {
  display: flex; width: 100%; align-items: center; justify-content: space-between; gap: 8px;
  border: none; background: transparent; padding: 4px 8px; cursor: pointer; text-align: left;
}
.wl-sug:hover, .wl-sug.is-hi { background: rgba(6, 182, 212, 0.15); }
.wl-sug-name { font-size: 11px; color: #e2e8f0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wl-sug-code { flex-shrink: 0; font-size: 10px; color: #64748b; font-variant-numeric: tabular-nums; }
.wl-btn { flex-shrink: 0; border: none; border-radius: 3px; background: rgba(245, 158, 11, 0.2); color: #fbbf24; font-size: 11px; padding: 0 10px; cursor: pointer; }
.wl-list { flex: 1; min-height: 0; overflow-y: auto; padding: 4px; }
.wl-empty { padding: 16px; text-align: center; font-size: 10px; color: #475569; }
</style>
