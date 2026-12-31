<template>
  <CockpitPanel title="全球关键指数" icon="ri-global-line" accent="#38bdf8" body-class="cp-scroll">
    <template #right><span class="cp-hint">5s</span></template>
    <div class="idx-groups">
      <div v-for="g in groups" :key="g.name" class="idx-group">
        <div class="idx-group-label">{{ g.name }}</div>
        <div
          v-for="d in g.defs" :key="d.code"
          class="idx-row"
        >
          <span class="idx-badge" :class="'r-' + d.region">{{ d.region }}</span>
          <div class="idx-name-col">
            <span class="idx-name">{{ d.label }}</span>
            <span class="idx-code">{{ d.code }}</span>
          </div>
          <div class="idx-spark">
            <Spark
              v-if="minute(d.code)"
              :points="minute(d.code)!.points" :prec="minute(d.code)!.prec"
              :session="d.region === 'CN' ? 'ashare' : 'h24'"
              :height="16" fluid empty-label="——"
            />
            <span v-else class="idx-empty">——</span>
          </div>
          <span class="idx-price" :class="cls(pctOf(d.code))">{{ fmt(priceOf(d.code)) }}</span>
          <span class="idx-amt">{{ fmtAmt(amountOf(d.code), d.region) }}</span>
          <span class="idx-pct" :class="pill(pctOf(d.code))">{{ fmtPct(pctOf(d.code)) }}</span>
        </div>
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import Spark from '../components/Spark.vue'
import { useQuotes, POLL_MS } from '../store/quoteHub'
import { usePolling } from '../composables/usePolling'
import { api, type MinuteData } from '../lib/api'
import { INDICES, FOREX } from '../lib/indices'

const ALL_CODES = [...INDICES.map((i) => i.code), ...FOREX.map((i) => i.code)]

// 报价中心：与全站面板同帧 5s 轮询
const quotes = useQuotes(() => ALL_CODES)
// 分时线：批量一次往返（含 wh 汇率，服务端接东财 USDCNH）
const { data: minutes } = usePolling(() => api.batchMinute(ALL_CODES), POLL_MS)

const groups = computed(() => [
  { name: 'A股', defs: INDICES.filter((d) => d.region === 'CN') },
  { name: '港股 · 美股 · 汇率', defs: [...INDICES.filter((d) => d.region !== 'CN'), ...FOREX] },
])

const priceOf = (code: string) => quotes.value[code]?.price ?? 0
const pctOf = (code: string) => quotes.value[code]?.pct ?? 0
const amountOf = (code: string) => quotes.value[code]?.amount
const minute = (code: string): MinuteData | null => {
  const m = minutes.value?.[code]
  return m && m.points.length > 1 ? m : null
}

const cls = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : '')
const pill = (v: number) => (v > 0 ? 'pill-up' : v < 0 ? 'pill-down' : '')
const fmt = (v: number) => (v ? v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '--')
const fmtPct = (v: number) => (v >= 0 ? '+' : '') + v.toFixed(2) + '%'
const fmtAmt = (v: number | undefined, region: string) => {
  // quoteHub amount 为万元（腾讯 A股口径）；美股/汇率无成交额
  if (region === 'US' || region === 'FX' || v == null || v <= 0) return '—'
  return v >= 1e4 ? (v / 1e4).toFixed(0) + '亿' : v.toFixed(0) + '万'
}
</script>

<style scoped>
.cp-hint { font-size: 10px; color: #64748b; }
.idx-groups { display: flex; flex-direction: column; padding: 4px; }
.idx-group-label { padding: 6px 6px 2px; font-size: 9px; font-weight: 500; text-transform: uppercase; letter-spacing: 0.15em; color: #64748b; }
.idx-row {
  display: grid;
  grid-template-columns: 24px 72px minmax(0, 1fr) 70px;
  grid-template-rows: 16px 14px;
  align-items: center; column-gap: 6px; padding: 3px 6px; border-radius: 4px;
}
.idx-row:hover { background: rgba(30, 41, 59, 0.4); }
.idx-badge {
  grid-row: 1 / span 2; align-self: center; justify-self: center;
  width: 22px; text-align: center; font-size: 8px; line-height: 12px;
  padding: 0 2px; border-radius: 2px;
}
.idx-badge.r-CN { color: #f87171; background: rgba(239, 68, 68, 0.12); }
.idx-badge.r-HK { color: #fbbf24; background: rgba(245, 158, 11, 0.12); }
.idx-badge.r-US { color: #38bdf8; background: rgba(56, 189, 248, 0.12); }
.idx-badge.r-FX { color: #a78bfa; background: rgba(167, 139, 250, 0.12); }
.idx-name-col { grid-row: 1 / span 2; align-self: center; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.idx-name { font-size: 11px; font-weight: 600; color: #e2e8f0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 1; }
.idx-code { font-size: 9px; color: #64748b; line-height: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.idx-spark { grid-column: 3; grid-row: 1; height: 16px; display: block; color: #64748b; min-width: 0; overflow: hidden; }
.idx-empty { font-size: 10px; color: #475569; }
.idx-price { grid-column: 4; grid-row: 1; text-align: right; font-size: 12px; font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; }
.idx-amt { grid-column: 3; grid-row: 2; text-align: right; font-size: 9px; color: #64748b; line-height: 1; font-variant-numeric: tabular-nums; }
.idx-pct { grid-column: 4; grid-row: 2; justify-self: end; font-size: 10px; font-weight: 600; border-radius: 3px; padding: 0 4px; line-height: 14px; font-variant-numeric: tabular-nums; }
.up { color: #f87171; } .down { color: #4ade80; }
.pill-up { background: rgba(239, 68, 68, 0.15); color: #f87171; }
.pill-down { background: rgba(34, 197, 94, 0.15); color: #4ade80; }
</style>
