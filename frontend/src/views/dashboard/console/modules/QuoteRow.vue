<template>
  <div
    class="qr-row"
    :class="{ 'is-clickable': clickable }"
    @click="$emit('click')"
  >
    <!-- rank -->
    <div v-if="rank != null" class="qr-rank" :style="rankStyle">{{ rank }}</div>

    <!-- name + code -->
    <div class="qr-name-col">
      <div class="qr-name-line">
        <span class="qr-name">{{ name }}</span>
        <el-tag
          v-if="industry"
          size="small" type="info" effect="plain"
          class="qr-ind"
        >{{ industry }}</el-tag>
      </div>
      <span class="qr-code">{{ code }}</span>
    </div>

    <!-- sparkline -->
    <div class="qr-spark">
      <Sparkline
        v-if="series && series.points.length > 1"
        :points="series.points"
        :base="series.base"
        :width="120" :height="26" fluid
      />
      <span v-else class="qr-spark-empty">——</span>
    </div>

    <!-- amount + turnover ratio bar -->
    <div class="qr-mid-col">
      <div class="qr-stat">
        <span class="qr-lbl">额</span>
        <span class="qr-val">{{ amount != null ? fmtYuan(amount) : '—' }}</span>
      </div>
      <div class="qr-bar-line">
        <span class="qr-lbl">换</span>
        <span class="qr-bar-track">
          <span
            class="qr-bar-fill"
            :class="pct != null && pct < 0 ? 'is-down' : 'is-up'"
            :style="{ width: barWidth + '%' }"
          />
        </span>
        <span class="qr-bar-txt">{{ turnover != null ? turnover.toFixed(1) + '%' : '—' }}</span>
      </div>
    </div>

    <!-- price + pct pill -->
    <div class="qr-price-col">
      <span class="qr-price" :class="colorCls(pct)">{{ price != null ? fmtPrice(price) : '—' }}</span>
      <span class="qr-pct-pill" :class="pctBgCls(pct)">{{ pct != null ? fmtPct(pct) : '' }}</span>
    </div>

    <!-- action -->
    <div v-if="clickable" class="qr-action">
      <el-button type="primary" link size="small" @click.stop="$emit('analysis')">分析</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import Sparkline from './Sparkline.vue'

interface SeriesEntry {
  points: { t: string; p: number }[]
  base: number | null
}

const props = withDefaults(defineProps<{
  rank?: number | null
  name: string
  code: string
  industry?: string | null
  price?: number | null
  pct?: number | null
  amount?: number | null      // 成交额，单位：千元
  turnover?: number | null    // 换手率 %
  series?: SeriesEntry | null
  clickable?: boolean
}>(), {
  clickable: true,
})

defineEmits<{ (e: 'click'): void; (e: 'analysis'): void }>()

const RANK_GOLD = '#f0b90b'
const RANK_SILVER = '#c0c4cc'
const RANK_BRONZE = '#cd7f32'

const rankStyle = computed(() => {
  const r = props.rank
  if (r == null) return {}
  if (r === 1) return { color: RANK_GOLD }
  if (r === 2) return { color: RANK_SILVER }
  if (r === 3) return { color: RANK_BRONZE }
  return { color: 'var(--el-text-color-secondary)' }
})

// 换手率占比条：换手 10% 视为满格
const barWidth = computed(() => {
  const t = props.turnover
  if (t == null) return 0
  return Math.min(100, (t / 10) * 100)
})

const colorCls = (v?: number | null) =>
  v == null ? '' : v > 0 ? 'is-up' : v < 0 ? 'is-down' : ''

const pctBgCls = (v?: number | null) =>
  v == null ? '' : v > 0 ? 'pill-up' : v < 0 ? 'pill-down' : ''

const fmtPrice = (v: number) =>
  v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const fmtPct = (v: number) => (v >= 0 ? '+' : '') + v.toFixed(2) + '%'

// amount 单位千元 → 元，转亿/万
const fmtYuan = (thousandYuan: number) => {
  const yuan = thousandYuan * 1000
  const abs = Math.abs(yuan)
  if (abs >= 1e8) return (yuan / 1e8).toFixed(2) + '亿'
  if (abs >= 1e4) return (yuan / 1e4).toFixed(1) + '万'
  return yuan.toFixed(0)
}
</script>

<style scoped>
.qr-row {
  display: grid;
  grid-template-columns: 28px minmax(120px, 1.4fr) minmax(90px, 1fr) 132px 110px 56px;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  transition: background 0.15s;
}

.qr-row.is-clickable {
  cursor: pointer;
}

.qr-row.is-clickable:hover {
  background: var(--el-fill-color-light, #f5f7fa);
}

.qr-rank {
  font-size: 13px;
  font-weight: 700;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.qr-name-col {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.qr-name-line {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.qr-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--art-text-gray-800, #262626);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.qr-ind {
  font-size: 10px;
  padding: 0 4px;
  flex-shrink: 0;
}

.qr-code {
  font-size: 11px;
  color: var(--el-text-color-secondary);
  font-variant-numeric: tabular-nums;
}

.qr-spark {
  height: 26px;
  display: flex;
  align-items: center;
  min-width: 0;
}

.qr-spark-empty {
  font-size: 10px;
  color: var(--art-text-gray-300, #d9d9d9);
}

.qr-mid-col {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.qr-stat {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
}

.qr-lbl {
  font-size: 9px;
  color: var(--el-text-color-placeholder, #a8abb2);
  flex-shrink: 0;
}

.qr-val {
  font-size: 12px;
  color: var(--art-text-gray-700, #595959);
  font-variant-numeric: tabular-nums;
}

.qr-bar-line {
  display: flex;
  align-items: center;
  gap: 4px;
}

.qr-bar-track {
  flex: 1;
  height: 4px;
  border-radius: 2px;
  background: var(--el-fill-color, #f0f2f5);
  overflow: hidden;
  min-width: 0;
}

.qr-bar-fill {
  display: block;
  height: 100%;
  border-radius: 2px;
}

.qr-bar-fill.is-up { background: rgba(239, 68, 68, 0.75); }
.qr-bar-fill.is-down { background: rgba(34, 197, 94, 0.75); }

.qr-bar-txt {
  font-size: 11px;
  color: var(--art-text-gray-700, #595959);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
  min-width: 38px;
  text-align: right;
}

.qr-price-col {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 3px;
}

.qr-price {
  font-size: 14px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.qr-pct-pill {
  font-size: 11px;
  font-weight: 600;
  border-radius: 3px;
  padding: 1px 5px;
  font-variant-numeric: tabular-nums;
}

.qr-pct-pill.pill-up {
  background: rgba(239, 68, 68, 0.1);
  color: #ef4444;
}

.qr-pct-pill.pill-down {
  background: rgba(34, 197, 94, 0.1);
  color: #22c55e;
}

.qr-action {
  text-align: center;
}

.is-up { color: #ef4444; }
.is-down { color: #22c55e; }
</style>
