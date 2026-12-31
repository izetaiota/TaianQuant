<template>
  <div class="mkt-panel art-card mb-5 max-sm:mb-4">
    <!-- Panel header: accent bar + title + date + refresh -->
    <div class="mkt-panel-header">
      <span class="mkt-accent-bar"></span>
      <i class="ri-line-chart-line mkt-panel-icon"></i>
      <span class="mkt-panel-title">市场行情</span>
      <span v-if="tradeDate" class="mkt-panel-date">{{ fmtDate(tradeDate) }}</span>
      <div class="mkt-panel-actions">
        <el-button
          :icon="RefreshRight"
          circle
          size="small"
          :loading="pending"
          @click="fetchIndices(true)"
        />
      </div>
    </div>

    <!-- Index cards grid -->
    <div class="mkt-grid" :class="{ 'is-loading': pending }">
      <div
        v-for="item in indices"
        :key="item.ts_code"
        class="mkt-card"
        :class="{ 'is-active': activeCode === item.ts_code }"
        @click="openDrawer(item)"
      >
        <div class="mkt-card-top">
          <span class="mkt-card-name">{{ item.name }}</span>
          <span
            v-if="item.pct_chg != null"
            class="mkt-card-badge"
            :class="colorCls(item.change)"
          >{{ fmtPct(item.pct_chg) }}</span>
        </div>
        <div class="mkt-card-mid">
          <span v-if="item.error" class="mkt-card-err">--</span>
          <span v-else class="mkt-card-price" :class="colorCls(item.change)">{{ fmt(item.close) }}</span>
          <span v-if="item.change != null" class="mkt-card-chg" :class="colorCls(item.change)">
            {{ fmtChg(item.change) }}
          </span>
        </div>
        <div class="mkt-card-spark">
          <Sparkline
            v-if="seriesMap[item.ts_code]?.points?.length > 1"
            :points="seriesMap[item.ts_code].points"
            :base="seriesMap[item.ts_code].base"
            :width="160"
            :height="28"
            fluid
          />
          <span v-else class="mkt-card-spark-empty">——</span>
        </div>
      </div>
    </div>
  </div>

  <!-- 成分股 Drawer -->
  <el-drawer
    v-model="drawerVisible"
    :title="activeIndex?.name ?? '成分股'"
    direction="rtl"
    size="520px"
    @closed="activeCode = ''"
  >
    <template #header>
      <div class="drw-header">
        <span class="drw-title">{{ activeIndex?.name }}</span>
        <span class="drw-sub" :class="colorCls(activeIndex?.change)">
          {{ fmt(activeIndex?.close) }}
          &nbsp;{{ fmtChg(activeIndex?.change) }}&nbsp;{{ fmtPct(activeIndex?.pct_chg) }}
        </span>
      </div>
    </template>

    <div v-if="stocksLoading" class="drw-loading">
      <el-skeleton :rows="8" animated />
    </div>

    <template v-else>
      <div class="drw-meta">共 {{ stocks.length }} 只成分股</div>
      <el-table
        :data="stocks"
        stripe
        size="small"
        style="width:100%"
        :default-sort="{ prop: 'weight', order: 'descending' }"
      >
        <el-table-column type="index" width="42" align="center" />
        <el-table-column prop="ts_code" label="代码" width="102" />
        <el-table-column prop="name" label="名称" min-width="80" />
        <el-table-column prop="close" label="最新价" width="78" align="right">
          <template #default="{ row }">
            <span :class="colorCls(row.change)">{{ fmt(row.close) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="pct_chg" label="涨跌幅" width="78" align="right">
          <template #default="{ row }">
            <span :class="colorCls(row.change)">{{ fmtPct(row.pct_chg) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="weight" label="权重%" width="72" align="right">
          <template #default="{ row }">{{ row.weight ?? '--' }}</template>
        </el-table-column>
      </el-table>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
  import { ref, onMounted, computed } from 'vue'
  import { RefreshRight } from '@element-plus/icons-vue'
  import request from '@/utils/http'
  import Sparkline from './Sparkline.vue'

  interface IndexItem {
    ts_code: string
    name: string
    trade_date?: string
    close?: number
    change?: number
    pct_chg?: number
    error?: string
  }

  const PLACEHOLDERS: IndexItem[] = [
    { ts_code: '000001.SH', name: '上证指数' },
    { ts_code: '399001.SZ', name: '深证成指' },
    { ts_code: '399006.SZ', name: '创业板指' },
    { ts_code: '000016.SH', name: '上证50' },
    { ts_code: '000300.SH', name: '沪深300' },
    { ts_code: '000905.SH', name: '中证500' },
    { ts_code: '000688.SH', name: '科创50' },
    { ts_code: '399330.SZ', name: '深证100' },
    { ts_code: '899050.BJ', name: '北证50' },
  ]

  interface StockItem {
    ts_code: string
    name: string
    weight: number | null
    close: number | null
    change: number | null
    pct_chg: number | null
  }

  interface SeriesItem {
    ts_code: string
    name: string
    points: { t: string; p: number }[]
    base: number | null
  }

  const indices = ref<IndexItem[]>(PLACEHOLDERS)
  const pending  = ref(false)
  const seriesMap = ref<Record<string, SeriesItem>>({})

  // ── Drawer ──────────────────────────────────────────────────
  const drawerVisible = ref(false)
  const activeCode    = ref('')
  const activeIndex   = computed(() => indices.value.find((i) => i.ts_code === activeCode.value))
  const stocks        = ref<StockItem[]>([])
  const stocksLoading = ref(false)

  async function openDrawer(item: IndexItem) {
    activeCode.value    = item.ts_code
    drawerVisible.value = true
    stocks.value        = []
    stocksLoading.value = true
    try {
      const res = (await request.get<StockItem[]>({
        url: `/api/v1/market/index-stocks/${item.ts_code}`,
        showErrorMessage: false,
      })) as unknown as StockItem[]
      stocks.value = Array.isArray(res) ? res : []
    } catch {
      stocks.value = []
    } finally {
      stocksLoading.value = false
    }
  }

  const tradeDate = computed(() =>
    indices.value.find((i) => i.trade_date)?.trade_date
  )

  async function fetchIndices(refresh = false) {
    pending.value = true
    try {
      const res = (await request.get<IndexItem[]>({
        url: '/api/v1/market/indices',
        params: refresh ? { refresh: true } : undefined,
        timeout: refresh ? 30000 : undefined,
        showErrorMessage: false,
      })) as unknown as IndexItem[]
      if (Array.isArray(res) && res.length) indices.value = res
    } catch {
      // keep placeholders
    } finally {
      pending.value = false
    }
  }

  async function fetchSeries() {
    try {
      const res = (await request.get<SeriesItem[]>({
        url: '/api/v1/market/index-series',
        params: { days: 30 },
        showErrorMessage: false,
      })) as unknown as SeriesItem[]
      if (Array.isArray(res)) {
        const map: Record<string, SeriesItem> = {}
        for (const s of res) map[s.ts_code] = s
        seriesMap.value = map
      }
    } catch {
      // sparklines optional
    }
  }

  const colorCls = (v?: number) =>
    v == null ? '' : v > 0 ? 'is-up' : v < 0 ? 'is-down' : ''

  const fmt = (v?: number) =>
    v == null ? '--' : v.toLocaleString('zh-CN', { minimumFractionDigits: 2 })

  const fmtChg = (v?: number) =>
    v == null ? '--' : (v >= 0 ? '+' : '') + v.toFixed(2)

  const fmtPct = (v?: number) =>
    v == null ? '--' : (v >= 0 ? '+' : '') + v.toFixed(2) + '%'

  const fmtDate = (d?: string) =>
    d && d.length === 8
      ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`
      : (d ?? '')

  onMounted(() => {
    fetchIndices()
    fetchSeries()
  })
</script>

<style scoped>
/* ── Panel header ──────────────────────────────────── */
.mkt-panel {
  overflow: hidden;
}

.mkt-panel-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--art-border-color, #f0f0f0);
}

.mkt-accent-bar {
  width: 3px;
  height: 16px;
  border-radius: 2px;
  background: #38bdf8;
  flex-shrink: 0;
}

.mkt-panel-icon {
  font-size: 16px;
  color: #38bdf8;
}

.mkt-panel-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--art-text-gray-800, #262626);
}

.mkt-panel-date {
  font-size: 12px;
  color: var(--art-text-gray-400, #bfbfbf);
}

.mkt-panel-actions {
  margin-left: auto;
}

/* ── Index cards grid ──────────────────────────────── */
.mkt-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 1px;
  padding: 0;
  background: var(--art-border-color, #f0f0f0);
  transition: opacity 0.3s;
}

.mkt-grid.is-loading {
  opacity: 0.4;
}

/* ── Single index card ─────────────────────────────── */
.mkt-card {
  background: var(--art-bg-color, #fff);
  padding: 12px 14px 10px;
  cursor: pointer;
  transition: background 0.15s;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.mkt-card:hover {
  background: var(--el-fill-color-light, #f5f7fa);
}

.mkt-card.is-active {
  background: var(--el-color-primary-light-9, #ecf5ff);
}

.mkt-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.mkt-card-name {
  font-size: 12px;
  color: var(--art-text-gray-500, #8c8c8c);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.mkt-card-badge {
  font-size: 11px;
  font-weight: 600;
  border-radius: 3px;
  padding: 1px 5px;
  white-space: nowrap;
  flex-shrink: 0;
}

.mkt-card-badge.is-up {
  background: rgba(239, 68, 68, 0.1);
  color: #ef4444;
}

.mkt-card-badge.is-down {
  background: rgba(34, 197, 94, 0.1);
  color: #22c55e;
}

.mkt-card-mid {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.mkt-card-price {
  font-size: 18px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--art-text-gray-800, #262626);
  white-space: nowrap;
}

.mkt-card-chg {
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
}

.mkt-card-err {
  font-size: 16px;
  color: var(--art-text-gray-300, #d9d9d9);
}

.mkt-card-spark {
  height: 28px;
  margin-top: 2px;
}

.mkt-card-spark-empty {
  font-size: 10px;
  color: var(--art-text-gray-300, #d9d9d9);
  display: flex;
  align-items: center;
  height: 100%;
}

.is-up { color: #ef4444; }
.is-down { color: #22c55e; }

/* ── Drawer header ─────────────────────────────────── */
.drw-header {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.drw-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--art-text-gray-800, #262626);
}

.drw-sub {
  font-size: 13px;
  font-weight: 500;
}

.drw-meta {
  font-size: 12px;
  color: var(--art-text-gray-400, #bfbfbf);
  margin-bottom: 10px;
}

.drw-loading {
  padding: 16px 0;
}
</style>
