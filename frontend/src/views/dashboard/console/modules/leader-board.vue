<template>
  <div class="art-card leader-board">
    <!-- Panel header: accent bar + title + pill tabs + actions -->
    <div class="lb-panel-header">
      <div class="lb-header-left">
        <span class="lb-accent-bar"></span>
        <i class="ri-fire-line lb-icon"></i>
        <span class="lb-title-text">龙头选股</span>
        <span v-if="tradeDate" class="lb-date">{{ fmtDate(tradeDate) }}</span>
      </div>
      <div class="lb-header-right">
        <el-tooltip :content="syncTip" placement="top">
          <el-button
            :icon="RefreshRight"
            circle size="small"
            :loading="syncing || loading"
            @click="syncAndReload"
          />
        </el-tooltip>
        <span v-if="syncing" class="lb-sync-msg">{{ syncCountdown > 0 ? `同步中... ${syncCountdown}s` : '送出任务中' }}</span>
        <el-button
          size="small" type="primary" link
          @click="$router.push('/analysis/stock')"
        >AI分析 →</el-button>
      </div>
    </div>

    <!-- Pill tab bar -->
    <div class="lb-pill-bar">
      <button
        v-for="tab in TABS" :key="tab.type"
        class="lb-pill"
        :class="{ 'is-active': activeTab === tab.type }"
        @click="switchTab(tab.type)"
      >
        <i :class="tab.icon"></i>
        <span>{{ tab.label }}</span>
      </button>
    </div>

    <!-- 表格 -->
    <div class="lb-content">
    <div v-if="loading" class="lb-loading">
      <el-skeleton :rows="6" animated />
    </div>

    <!-- 市场行情类标签：QuoteRow 行式布局（对齐图二 RankPanel） -->
    <div v-else-if="isMarketTab" class="lb-quote-list">
      <div class="lb-quote-head">
        <span class="qh-rank">#</span>
        <span class="qh-name">名称 / 代码</span>
        <span class="qh-spark">20日走势</span>
        <span class="qh-mid">成交额 · 换手</span>
        <span class="qh-price">现价 · 涨跌</span>
        <span class="qh-act"></span>
      </div>
      <QuoteRow
        v-for="(row, i) in items"
        :key="row.ts_code"
        :rank="i + 1"
        :name="row.name"
        :code="row.ts_code"
        :industry="row.industry"
        :price="row.close"
        :pct="row.pct_chg"
        :amount="row.amount"
        :turnover="row.turnover_rate"
        :series="seriesMap[row.ts_code] || null"
        @click="goAnalysis(row)"
        @analysis="goAnalysis(row)"
      />
    </div>

    <!-- 机构重仓表格 -->
    <el-table
      v-else-if="activeTab === 'institution'"
      :data="items" size="small" style="width:100%"
      row-class-name="lb-row" @row-click="onRowClick"
    >
      <el-table-column type="index" width="32" align="center" />
      <el-table-column label="名称/代码" min-width="108">
        <template #default="{ row }">
          <div class="lb-stock">
            <span class="lb-name">{{ row.name }}</span>
            <span class="lb-code">{{ row.ts_code }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="行业" min-width="68">
        <template #default="{ row }">
          <el-tag size="small" type="info" effect="plain" style="font-size:10px;padding:0 4px">
            {{ row.industry || '—' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="20日走势" width="104" align="center">
        <template #default="{ row }">
          <div class="lb-spark">
            <Sparkline
              v-if="seriesMap[row.ts_code]?.points?.length > 1"
              :points="seriesMap[row.ts_code].points"
              :base="seriesMap[row.ts_code].base"
              :width="90" :height="22" fluid
            />
            <span v-else class="lb-spark-empty">——</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="机构家" width="64" align="right">
        <template #default="{ row }">
          <el-popover
            v-if="row.holders && row.holders.length"
            placement="right"
            :width="260"
            trigger="hover"
          >
            <template #reference>
              <span class="lb-inst lb-inst-link">{{ row.inst_count ?? '—' }}</span>
            </template>
            <div class="lb-holders-pop">
              <div class="lb-pop-title">{{ row.name }} 机构持仓明细</div>
              <div
                v-for="(h, i) in row.holders"
                :key="i"
                class="lb-holder-row"
              >
                <el-tag
                  size="small"
                  :type="holderTagType(h.type)"
                  effect="plain"
                  class="lb-holder-tag"
                >{{ holderTypeLabel(h.type) }}</el-tag>
                <span class="lb-holder-name">{{ h.name }}</span>
                <span class="lb-holder-ratio">{{ h.ratio != null ? h.ratio + '%' : '' }}</span>
              </div>
            </div>
          </el-popover>
          <span v-else class="lb-inst">{{ row.inst_count ?? '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="基金" width="46" align="right">
        <template #default="{ row }">
          <span>{{ row.fund_count ?? '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="社保" width="46" align="right">
        <template #default="{ row }">
          <span>{{ row.social_count ?? '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="机构持%" width="72" align="right">
        <template #default="{ row }">
          <span class="lb-num">{{ row.inst_hold_ratio != null ? row.inst_hold_ratio + '%' : '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="涨跌幅" width="78" align="right">
        <template #default="{ row }">
          <span class="lb-pct" :class="colorCls(row.pct_chg)">{{ fmtPct(row.pct_chg) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="报告期" width="82" align="center">
        <template #default="{ row }">
          <span class="lb-num">{{ row.period ?? '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="64" align="center" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link size="small" @click.stop="goAnalysis(row)">分析</el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 北向资金表格 -->
    <el-table
      v-else-if="activeTab === 'northbound'"
      :data="items" size="small" style="width:100%"
      row-class-name="lb-row" @row-click="onRowClick"
    >
      <el-table-column type="index" width="32" align="center" />
      <el-table-column label="名称/代码" min-width="108">
        <template #default="{ row }">
          <div class="lb-stock">
            <span class="lb-name">{{ row.name }}</span>
            <span class="lb-code">{{ row.ts_code }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="市场" width="52" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="row.market === 'SH' ? 'danger' : 'warning'" effect="plain"
            style="font-size:10px;padding:0 4px">{{ row.market }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="20日走势" width="104" align="center">
        <template #default="{ row }">
          <div class="lb-spark">
            <Sparkline
              v-if="seriesMap[row.ts_code]?.points?.length > 1"
              :points="seriesMap[row.ts_code].points"
              :base="seriesMap[row.ts_code].base"
              :width="90" :height="22" fluid
            />
            <span v-else class="lb-spark-empty">——</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="持股(万股)" width="90" align="right">
        <template #default="{ row }">
          <span class="lb-num">{{ row.hold_amount != null ? fmtBig(row.hold_amount) : '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="今日变化" width="82" align="right">
        <template #default="{ row }">
          <span :class="colorCls(row.hold_change)">
            {{ row.hold_change != null ? (row.hold_change >= 0 ? '+' : '') + fmtBig(row.hold_change) : '—' }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="5日变化" width="76" align="right">
        <template #default="{ row }">
          <span :class="colorCls(row.hold_change_5d)">
            {{ row.hold_change_5d != null ? (row.hold_change_5d >= 0 ? '+' : '') + fmtBig(row.hold_change_5d) : '—' }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="持股占比" width="72" align="right">
        <template #default="{ row }">
          <span class="lb-num">{{ row.hold_ratio != null ? row.hold_ratio + '%' : '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="涨跌幅" width="78" align="right">
        <template #default="{ row }">
          <span class="lb-pct" :class="colorCls(row.pct_chg)">{{ fmtPct(row.pct_chg) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="64" align="center" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link size="small" @click.stop="goAnalysis(row)">分析</el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 空态 -->
    <div v-if="!loading && items.length === 0" class="lb-empty">
      <template v-if="activeTab === 'institution'">
        <el-empty description="暂无机构持股数据" :image-size="60">
          <p class="lb-empty-hint">需先从 Tushare 同步前十大流通股东季报数据</p>
          <el-button type="primary" :loading="instSyncing" @click="syncInstitution">
            {{ instSyncing ? `同步中... ${instCountdown}s` : '立即同步（约 1~2 分钟）' }}
          </el-button>
        </el-empty>
      </template>
      <template v-else-if="activeTab === 'northbound'">
        <el-empty description="暂无北向资金数据" :image-size="60">
          <p class="lb-empty-hint">需先从 AKShare 东方财富同步北向持仓数据</p>
          <el-button type="primary" :loading="nbSyncing" @click="syncNorthbound">
            {{ nbSyncing ? `同步中... ${nbCountdown}s` : '立即同步（约 30 秒）' }}
          </el-button>
        </el-empty>
      </template>
      <template v-else>
        <el-empty description="暂无数据" :image-size="60" />
      </template>
    </div>

    <!-- 当前标签说明 -->
    <div class="lb-hint">{{ currentTab?.hint }}</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, type Ref } from 'vue'
import { useRouter } from 'vue-router'
import { RefreshRight } from '@element-plus/icons-vue'
import {
  fetchInstitutionHeavyStocks,
  fetchMarketLeaders,
  fetchNorthboundHoldings,
  fetchStockSeries,
  triggerSyncInstitutionHoldings,
  triggerSyncLatestMarket,
  triggerSyncNorthbound,
  type StockSeriesEntry,
} from '@/api/market'
import Sparkline from './Sparkline.vue'
import QuoteRow from './QuoteRow.vue'

const router = useRouter()

const seriesMap = ref<Record<string, StockSeriesEntry>>({})

async function fetchSeries(codes: string[]) {
  const missing = codes.filter((c) => c && !seriesMap.value[c])
  if (!missing.length) return
  try {
    const res = await fetchStockSeries(missing, 20)
    if (res && typeof res === 'object') {
      seriesMap.value = { ...seriesMap.value, ...res }
    }
  } catch {
    // sparklines optional
  }
}

interface LeaderItem {
  ts_code: string
  name: string
  industry: string | null
  close: number | null
  pct_chg: number | null
  amount: number | null
  turnover_rate: number | null
  volume_ratio: number | null
  total_mv: number | null
  pe_ttm: number | null
  trade_date: string | null
}

const TABS = [
  {
    type: 'gainers',
    label: '涨幅榜',
    icon: 'ri-arrow-up-line',
    hint: '涨幅从大到小，已排除ST及跌停股',
  },
  {
    type: 'volume',
    label: '量价龙头',
    icon: 'ri-bar-chart-fill',
    hint: '涨幅>2% + 量比>1.5 + 换手>2%，按成交额排序（主力资金集中度高）',
  },
  {
    type: 'turnover',
    label: '换手异动',
    icon: 'ri-exchange-2-line',
    hint: '换手率最高的股票，排除涨跌停（异常换手往往预示主力行为）',
  },
  {
    type: 'industry',
    label: '行业龙头',
    icon: 'ri-building-4-line',
    hint: '每个行业中当日涨幅最高的标的（板块龙头代表行业强弱）',
  },
  {
    type: 'institution',
    label: '机构重仓',
    icon: 'ri-bank-line',
    hint: '前十大流通股东中机构数量最多的股票（来源：Tushare 季报，需手动同步）',
  },
  {
    type: 'northbound',
    label: '北向持仓',
    icon: 'ri-funds-line',
    hint: '陆股通持股数量最大的个股（来源：AKShare 东方财富，每日 18:00 自动同步）',
  },
]

const activeTab = ref('gainers')
const loading = ref(false)
const syncing = ref(false)
const syncCountdown = ref(0)
const instSyncing = ref(false)
const instCountdown = ref(0)
const nbSyncing = ref(false)
const nbCountdown = ref(0)
const items = ref<any[]>([])
const cache = ref<Record<string, any[]>>({})
const tradeDate = ref('')

const syncTip = computed(() =>
  syncing.value ? '同步中...' : '刷新：若数据不是最新交易日，将自动从 Tushare 同步当日数据'
)

const currentTab = computed(() => TABS.find(t => t.type === activeTab.value))
const isMarketTab = computed(() => ['gainers', 'volume', 'turnover', 'industry'].includes(activeTab.value))

const activeTimers = new Set<ReturnType<typeof setInterval>>()

onUnmounted(() => {
  activeTimers.forEach((t) => clearInterval(t))
  activeTimers.clear()
})

async function syncAndReload() {
  if (syncing.value) return
  syncing.value = true
  syncCountdown.value = 0
  try {
    await triggerSyncLatestMarket()
    syncCountdown.value = 45
    const tick = setInterval(() => {
      syncCountdown.value--
      if (syncCountdown.value <= 0) {
        clearInterval(tick)
        activeTimers.delete(tick)
        syncing.value = false
        Object.keys(cache.value).forEach(k => delete cache.value[k])
        load(true)
      }
    }, 1000)
    activeTimers.add(tick)
  } catch {
    syncing.value = false
  }
}

async function load(force = false) {
  const type = activeTab.value
  if (!force && cache.value[type]) {
    items.value = cache.value[type]
    const first = items.value[0] as any
    if (first?.trade_date) tradeDate.value = first.trade_date
    fetchSeries(items.value.map((r: any) => r.ts_code).filter(Boolean))
    return
  }
  loading.value = true
  try {
    let res: any[]
    if (type === 'institution') {
      res = await fetchInstitutionHeavyStocks(20)
    } else if (type === 'northbound') {
      res = await fetchNorthboundHoldings(20)
    } else {
      res = await fetchMarketLeaders({ type, limit: 20 })
    }
    const list = Array.isArray(res) ? res : []
    cache.value[type] = list
    items.value = list
    const first = list[0] as any
    if (first?.trade_date) tradeDate.value = first.trade_date
    else if (first?.period) tradeDate.value = first.period.replace(/-/g, '')
    fetchSeries(list.map((r: any) => r.ts_code).filter(Boolean))
  } catch {
    items.value = []
  } finally {
    loading.value = false
  }
}

function switchTab(type: string) {
  if (activeTab.value === type) return
  activeTab.value = type
  load()
}

function onRowClick(row: LeaderItem) {
  goAnalysis(row)
}

function goAnalysis(row: LeaderItem) {
  router.push({
    path: '/analysis/stock',
    query: { ts_code: row.ts_code, stock_name: row.name },
  })
}

const _HOLDER_KW: Record<string, string> = {
  '基金': 'fund', '社会保障': 'social', '社保': 'social',
  'QFII': 'qfii', '境外': 'qfii', '香港中央': 'qfii',
  '证券公司': 'broker', '银行': 'broker', '信托': 'broker', '保险': 'broker',
}
function holderTypeLabel(type: string): string {
  if (!type) return '机构'
  for (const [kw, label] of Object.entries({ '基金': '基金', '社会保障': '社保', '社保': '社保', 'QFII': 'QFII', '境外': 'QFII', '香港中央': 'QFII', '证券公司': '券商', '银行': '银行', '信托': '信托', '保险': '险资' })) {
    if (type.includes(kw)) return label
  }
  return '机构'
}
function holderTagType(type: string): 'info' | 'primary' | 'success' | 'warning' | 'danger' {
  if (!type) return 'info'
  if (type.includes('基金')) return 'primary'
  if (type.includes('社保') || type.includes('社会保障')) return 'success'
  if (type.includes('QFII') || type.includes('境外') || type.includes('香港中央')) return 'warning'
  return 'info'
}

const fmtBig = (v: number) => {
  if (Math.abs(v) >= 10000) return (v / 10000).toFixed(1) + 'w'
  return v.toFixed(0)
}

const colorCls = (v?: number | null) =>
  v == null ? '' : v > 0 ? 'is-up' : v < 0 ? 'is-down' : ''

const fmt = (v?: number | null) =>
  v == null ? '--' : v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const fmtPct = (v?: number | null) =>
  v == null ? '--' : (v >= 0 ? '+' : '') + v.toFixed(2) + '%'

const fmtDate = (d?: string) =>
  d && d.length === 8
    ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`
    : (d ?? '')

function startCountdown(countRef: Ref<number>, seconds: number, onDone: () => void) {
  countRef.value = seconds
  const tick = setInterval(() => {
    countRef.value--
    if (countRef.value <= 0) {
      clearInterval(tick)
      activeTimers.delete(tick)
      onDone()
    }
  }, 1000)
  activeTimers.add(tick)
}

async function syncInstitution() {
  if (instSyncing.value) return
  instSyncing.value = true
  try {
    await triggerSyncInstitutionHoldings()
    startCountdown(instCountdown, 90, () => {
      instSyncing.value = false
      delete cache.value['institution']
      load(true)
    })
  } catch {
    instSyncing.value = false
  }
}

async function syncNorthbound() {
  if (nbSyncing.value) return
  nbSyncing.value = true
  try {
    await triggerSyncNorthbound()
    startCountdown(nbCountdown, 40, () => {
      nbSyncing.value = false
      delete cache.value['northbound']
      load(true)
    })
  } catch {
    nbSyncing.value = false
  }
}

onMounted(() => load())
</script>

<style scoped>
.leader-board {
  padding: 0;
  overflow: hidden;
}

/* ── Panel header ──────────────────────────────────── */
.lb-panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid var(--art-border-color, #f0f0f0);
}

.lb-header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.lb-accent-bar {
  width: 3px;
  height: 16px;
  border-radius: 2px;
  background: #f97316;
  flex-shrink: 0;
}

.lb-title-text {
  font-size: 14px;
  font-weight: 600;
  color: var(--art-text-gray-800);
}

.lb-header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* ── Pill tab bar ──────────────────────────────────── */
.lb-pill-bar {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--art-border-color, #f0f0f0);
  overflow-x: auto;
  scrollbar-width: none;
}

.lb-pill-bar::-webkit-scrollbar {
  display: none;
}

.lb-pill {
  display: flex;
  align-items: center;
  gap: 4px;
  border: none;
  background: transparent;
  cursor: pointer;
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 4px;
  color: var(--art-text-gray-500, #8c8c8c);
  transition: all 0.15s;
  white-space: nowrap;
  flex-shrink: 0;
}

.lb-pill i {
  font-size: 13px;
}

.lb-pill:hover {
  background: var(--el-fill-color-light, #f5f7fa);
  color: var(--art-text-gray-800, #262626);
}

.lb-pill.is-active {
  background: rgba(249, 115, 22, 0.12);
  color: #f97316;
  font-weight: 600;
}

.lb-content {
  padding: 12px 16px 16px;
}

.lb-loading {
  padding: 0;
}

.lb-icon {
  font-size: 16px;
  color: #f97316;
}

.lb-date {
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

/* ── QuoteRow list (market tabs) ─────────────────────── */
.lb-quote-list {
  display: flex;
  flex-direction: column;
}

.lb-quote-head {
  display: grid;
  grid-template-columns: 28px minmax(120px, 1.4fr) minmax(90px, 1fr) 132px 110px 56px;
  align-items: center;
  gap: 10px;
  padding: 4px 10px 8px;
  font-size: 10px;
  color: var(--el-text-color-placeholder, #a8abb2);
  border-bottom: 1px solid var(--art-border-color, #f0f0f0);
  margin-bottom: 2px;
}

.qh-spark { text-align: center; }
.qh-mid { text-align: right; }
.qh-price { text-align: right; }

.lb-spark {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 22px;
}

.lb-spark-empty {
  font-size: 10px;
  color: var(--art-text-gray-300, #d9d9d9);
}

.lb-stock {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.lb-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--art-text-gray-800);
  line-height: 1.3;
}

.lb-code {
  font-size: 11px;
  color: var(--el-text-color-secondary);
  line-height: 1.3;
}

.lb-pct {
  font-weight: 600;
  font-size: 13px;
}

.lb-num {
  font-size: 12px;
  color: var(--el-text-color-regular);
}

.lb-empty {
  padding: 20px 0;
  text-align: center;
}

.lb-sync-msg {
  font-size: 11px;
  color: var(--el-color-primary);
  white-space: nowrap;
}

.lb-inst {
  font-weight: 700;
  color: #7c3aed;
  font-size: 13px;
}

.lb-inst-link {
  cursor: pointer;
  text-decoration: underline dotted #7c3aed;
}

.lb-holders-pop {
  max-height: 320px;
  overflow-y: auto;
}

.lb-pop-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--art-text-gray-800);
  margin-bottom: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--el-border-color-light);
}

.lb-holder-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 3px 0;
  border-bottom: 1px solid var(--el-fill-color-lighter);
}

.lb-holder-tag {
  flex-shrink: 0;
  font-size: 10px;
  padding: 0 4px;
}

.lb-holder-name {
  flex: 1;
  font-size: 12px;
  color: var(--art-text-gray-800);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lb-holder-ratio {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  min-width: 44px;
  text-align: right;
}

.lb-empty-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 10px;
  line-height: 1.6;
}

.lb-hint {
  margin-top: 8px;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  line-height: 1.5;
}

.lb-row {
  cursor: pointer;
}

.lb-row:hover td {
  background: var(--el-fill-color-light) !important;
}

/* 涨跌颜色 */
:deep(.is-up) {
  color: #ef4444;
}
:deep(.is-down) {
  color: #22c55e;
}
</style>
