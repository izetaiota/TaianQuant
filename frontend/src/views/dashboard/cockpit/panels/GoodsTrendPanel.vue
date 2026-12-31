<template>
  <CockpitPanel :title="title" icon="ri-line-chart-line" :accent="accent" body-class="cp-scroll">
    <template #right>
      <div class="gt-ranges">
        <button
          v-for="r in RANGES" :key="r"
          class="gt-range" :class="{ on: range === r }"
          @click="range = r"
        >{{ r }}d</button>
      </div>
    </template>
    <div class="gt-list">
      <QuoteRow
        v-for="g in defs" :key="g.code"
        :code="g.sina" :name="g.name" :unit="g.unit"
        :price="quotes[g.sina]?.price" :pct="quotes[g.sina]?.pct"
        spark
        :spark-data="sparkOf(g.code)"
      />
      <div v-if="!dailies && loadingDailies" class="gt-loading">日线数据加载中…</div>
      <div v-else-if="!dailies || !Object.keys(dailies).length" class="gt-loading">暂无日线数据</div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import { useQuotes } from '../store/quoteHub'
import { usePolling } from '../composables/usePolling'
import { api } from '../lib/api'
import { ALL_GOODS_SINA, GOODS, type GoodsGroupId } from '../lib/goods'

const props = defineProps<{ group: GoodsGroupId; title: string; accent: string }>()

const RANGES = [30, 90, 180, 365] as const
const range = ref<number>(90)
const defs = computed(() => GOODS.filter((g) => g.group === props.group))

// 全部品种实时报价：统一报价中心（与其它商品面板同帧）
const quotes = useQuotes(() => ALL_GOODS_SINA)

// 本组品种日线（批量请求 + 全历史切片），30 分钟刷新
const { data: dailies, loading: loadingDailies } = usePolling(async () => {
  const sinaCodes = defs.value.map((g) => g.sina).filter((c) => /^(nf_|hf_)/.test(c))
  if (!sinaCodes.length) return {}
  const res = await api.batchFutureDaily(sinaCodes)
  const map: Record<string, { t: string; c: number }[]> = {}
  for (const g of defs.value) {
    const pts = res?.[g.sina]?.points || []
    if (pts.length) map[g.code] = pts.map((p) => ({ t: p.t, c: p.c }))
  }
  return map
}, 30 * 60 * 1000)

function sparkOf(code: string) {
  const daily = (dailies.value?.[code] || []).slice(-range.value)
  if (daily.length < 2) return undefined
  return { points: daily.map((d) => ({ t: d.t, p: d.c })), prec: daily[0].c, session: 'daily' as const }
}
</script>

<style scoped>
.gt-ranges { display: flex; align-items: center; gap: 2px; }
.gt-range {
  border: none; background: transparent; color: #64748b;
  font-size: 11px; padding: 2px 6px; border-radius: 3px; cursor: pointer; transition: all 0.12s;
}
.gt-range:hover { color: #cbd5e1; }
.gt-range.on { color: #67e8f9; background: rgba(34, 211, 238, 0.15); }
.gt-list { display: flex; flex-direction: column; }
.gt-list > :deep(.qr) { border-bottom: 1px solid rgba(30, 41, 59, 0.4); border-radius: 0; }
.gt-loading { padding: 16px; text-align: center; font-size: 10px; color: #475569; }
</style>
