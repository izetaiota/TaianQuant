<template>
  <div class="cq-row" @click="$emit('click')">
    <span v-if="rank != null" class="cq-rank" :style="rankStyle">{{ rank }}</span>

    <div class="cq-name-col">
      <div class="cq-name-line">
        <span class="cq-name">{{ name }}</span>
        <span v-if="tag" class="cq-tag">{{ tag }}</span>
      </div>
      <span class="cq-code">{{ code }}</span>
    </div>

    <div class="cq-spark">
      <Sparkline
        v-if="series && series.points.length > 1"
        :points="series.points"
        :base="series.base"
        :width="110" :height="24" fluid
      />
      <span v-else class="cq-spark-empty">——</span>
    </div>

    <div class="cq-mid">
      <template v-if="net != null">
        <span class="cq-amount" :class="net >= 0 ? 'up' : 'down'">{{ fmtWan(net) }}</span>
        <div class="cq-bar">
          <span class="cq-bar-track center">
            <span
              class="cq-bar-fill"
              :class="(netRatio ?? 0) >= 0 ? 'up' : 'down'"
              :style="netBarStyle"
            />
          </span>
          <span class="cq-bar-txt">{{ (netRatio ?? 0) >= 0 ? '+' : '' }}{{ (netRatio ?? 0).toFixed(1) }}%</span>
        </div>
      </template>
      <template v-else>
        <span class="cq-amount">{{ amount != null ? fmtYuan(amount) : (extra ?? '—') }}</span>
        <div v-if="turnover != null" class="cq-bar">
          <span class="cq-bar-track">
            <span class="cq-bar-fill" :class="pct != null && pct < 0 ? 'down' : 'up'" :style="{ width: barW + '%' }" />
          </span>
          <span class="cq-bar-txt">{{ turnover.toFixed(1) }}%</span>
        </div>
      </template>
    </div>

    <div class="cq-price-col">
      <span class="cq-price" :class="cls(pct)">{{ price != null ? fmtPrice(price) : '—' }}</span>
      <span v-if="pct != null" class="cq-pct" :class="pillCls(pct)">{{ fmtPct(pct) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import Sparkline from '../../console/modules/Sparkline.vue'

interface SeriesEntry { points: { t: string; p: number }[]; base: number | null }

const props = withDefaults(defineProps<{
  rank?: number | null
  name: string
  code: string
  tag?: string | null
  price?: number | null
  pct?: number | null
  amount?: number | null      // 成交额，单位千元
  turnover?: number | null    // 换手率 %
  net?: number | null         // 主力净额，单位万元
  netRatio?: number | null    // 主力净占比 %
  extra?: string | null       // 无成交额时的替代文本
  series?: SeriesEntry | null
}>(), {})

defineEmits<{ (e: 'click'): void }>()

const rankStyle = computed(() => {
  const r = props.rank
  if (r === 1) return { color: '#f0b90b' }
  if (r === 2) return { color: '#cbd5e1' }
  if (r === 3) return { color: '#cd7f32' }
  return { color: '#64748b' }
})

const barW = computed(() => {
  const t = props.turnover
  if (t == null) return 0
  return Math.min(100, (t / 10) * 100)
})

// 主力净占比条：从中线向左/右延伸，正红负绿（±25% 满格）
const netBarStyle = computed(() => {
  const v = props.netRatio ?? 0
  const w = Math.min(50, (Math.abs(v) / 25) * 50)
  return v >= 0
    ? { left: '50%', width: w + '%' }
    : { right: '50%', width: w + '%' }
})

const fmtWan = (wan: number) => {
  const abs = Math.abs(wan)
  const sign = wan >= 0 ? '+' : '-'
  if (abs >= 10000) return sign + (abs / 10000).toFixed(2) + '亿'
  return sign + abs.toFixed(0) + '万'
}

const cls = (v?: number | null) => (v == null ? '' : v > 0 ? 'up' : v < 0 ? 'down' : '')
const pillCls = (v?: number | null) => (v == null ? '' : v > 0 ? 'pill-up' : v < 0 ? 'pill-down' : '')
const fmtPrice = (v: number) => v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const fmtPct = (v: number) => (v >= 0 ? '+' : '') + v.toFixed(2) + '%'
const fmtYuan = (thousandYuan: number) => {
  const yuan = thousandYuan * 1000
  const abs = Math.abs(yuan)
  if (abs >= 1e8) return (yuan / 1e8).toFixed(2) + '亿'
  if (abs >= 1e4) return (yuan / 1e4).toFixed(1) + '万'
  return yuan.toFixed(0)
}
</script>

<style scoped>
.cq-row {
  display: grid;
  grid-template-columns: 22px minmax(78px, 1.2fr) minmax(70px, 1fr) 78px 66px;
  align-items: center;
  gap: 8px;
  padding: 5px 8px;
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.12s;
}

.cq-row:hover {
  background: rgba(30, 41, 59, 0.4);
}

.cq-rank {
  font-size: 12px;
  font-weight: 700;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.cq-name-col { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.cq-name-line { display: flex; align-items: center; gap: 4px; min-width: 0; }
.cq-name {
  font-size: 12px;
  font-weight: 600;
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cq-tag {
  font-size: 9px;
  padding: 0 3px;
  border-radius: 2px;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.12);
  flex-shrink: 0;
}
.cq-code { font-size: 10px; color: #64748b; font-variant-numeric: tabular-nums; }

.cq-spark { height: 24px; display: flex; align-items: center; min-width: 0; color: #64748b; }
.cq-spark-empty { font-size: 10px; color: #475569; }

.cq-mid { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; min-width: 0; }
.cq-amount { font-size: 11px; color: #94a3b8; font-variant-numeric: tabular-nums; }
.cq-bar { display: flex; align-items: center; gap: 4px; width: 100%; }
.cq-bar-track { position: relative; flex: 1; height: 3px; border-radius: 2px; background: rgba(51, 65, 85, 0.6); overflow: hidden; min-width: 0; }
.cq-bar-track.center::before {
  content: ''; position: absolute; left: 50%; top: 0; bottom: 0; width: 1px;
  background: rgba(148, 163, 184, 0.4);
}
.cq-bar-fill { display: block; height: 100%; border-radius: 2px; }
.cq-bar-track.center .cq-bar-fill { position: absolute; top: 0; }
.cq-bar-fill.up { background: rgba(239, 68, 68, 0.8); }
.cq-bar-fill.down { background: rgba(34, 197, 94, 0.8); }
.cq-bar-txt { font-size: 10px; color: #94a3b8; font-variant-numeric: tabular-nums; flex-shrink: 0; min-width: 34px; text-align: right; }

.cq-price-col { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; }
.cq-price { font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; color: #e2e8f0; }
.cq-pct { font-size: 10px; font-weight: 600; border-radius: 3px; padding: 0 4px; font-variant-numeric: tabular-nums; }
.cq-pct.pill-up { background: rgba(239, 68, 68, 0.15); color: #f87171; }
.cq-pct.pill-down { background: rgba(34, 197, 94, 0.15); color: #4ade80; }

.up { color: #f87171; }
.down { color: #4ade80; }
</style>
