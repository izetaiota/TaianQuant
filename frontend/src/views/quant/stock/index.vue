<template>
  <div class="sp-page">

    <!-- ① 搜索栏 -->
    <div class="sp-search-wrap">
      <el-select
        v-model="selectedCode"
        filterable
        remote
        clearable
        :remote-method="remoteSearch"
        :loading="searching"
        placeholder="输入股票代码或名称搜索..."
        class="sp-search"
        popper-class="sp-search-popper"
        no-data-text="无匹配股票，请先初始化股票列表"
        @change="onCodeChange"
        @clear="onSearchClear"
      >
        <template #prefix><el-icon><Search /></el-icon></template>
        <el-option
          v-for="item in searchResults"
          :key="item.ts_code"
          :value="item.ts_code"
          :label="item.name + '  (' + item.ts_code + ')'"
        >
          <span class="sp-sg-code">{{ item.ts_code }}</span>
          <span class="sp-sg-name">{{ item.name }}</span>
          <span v-if="item.industry" class="sp-sg-tag">{{ item.industry }}</span>
        </el-option>
      </el-select>
      <el-button
        size="small"
        :loading="initingList"
        @click="initStockList"
      >{{ initingList ? '同步中，请等待...' : ((stockTotal ?? 0) > 0 ? '更新股票列表' : '初始化股票列表') }}</el-button>
      <span v-if="stockTotal === 0 || initingList" class="sp-search-hint">
        {{ initingList ? '正在从 Tushare 拉取全量股票，约需 30-60 秒' : '首次使用请先初始化（从 Tushare 同步约5000条）' }}
      </span>
      <span v-else-if="stockTotal != null" class="sp-search-hint">已索引 {{ stockTotal.toLocaleString() }} 只股票</span>
    </div>

    <!-- 未选择股票时的空状态 -->
    <div v-if="!selectedCode" class="sp-empty">
      <el-empty description="搜索股票代码或名称开始分析" :image-size="120" />
    </div>

    <!-- ② 股票详情区域 -->
    <template v-else>

      <!-- 股票标题行 -->
      <div class="sp-title-row">
        <div class="sp-title-left">
          <h2 class="sp-name">{{ stockMeta.name || selectedCode }}</h2>
          <span v-if="stockMeta.name" class="sp-code">({{ selectedCode }})</span>
          <el-tag v-if="basicInfo" size="small"
            :type="Number(basicInfo.pct_chg ?? 0) >= 0 ? 'danger' : 'success'">
            {{ Number(basicInfo.pct_chg ?? 0) >= 0 ? '+' : '' }}{{ Number(basicInfo.pct_chg ?? 0).toFixed(2) }}%
          </el-tag>
        </div>
        <div class="sp-title-actions">
          <el-button size="small" type="primary" plain @click="showPlanDrawer = true">7要素计划 & 复核</el-button>
          <el-button size="small" :loading="syncing" @click="syncStockNow">同步数据</el-button>
          <el-button size="small" :loading="computing" @click="computeIndicatorsNow">计算指标</el-button>
        </div>
      </div>

      <!-- 基础信息表格 -->
      <div class="sp-info-table">
        <div class="sp-info-cell">
          <span class="sp-info-label">行业</span>
          <span class="sp-info-val">{{ stockMeta.industry || '—' }}</span>
        </div>
        <div class="sp-info-cell">
          <span class="sp-info-label">地区</span>
          <span class="sp-info-val">{{ stockMeta.area || '—' }}</span>
        </div>
        <div class="sp-info-cell">
          <span class="sp-info-label">上市日期</span>
          <span class="sp-info-val">{{ fmtListDate(stockMeta.list_date) }}</span>
        </div>
        <div class="sp-info-cell">
          <span class="sp-info-label">市场</span>
          <span class="sp-info-val">{{ stockMeta.market || '—' }}</span>
        </div>
      </div>

      <!-- 行情数字条 -->
      <div v-if="basicInfo" class="sp-pricebar">
        <div v-for="item in infoCards" :key="item.label" class="sp-pi">
          <span class="sp-pi-label">{{ item.label }}</span>
          <span :class="['sp-pi-value', item.cls]">{{ item.value }}</span>
        </div>
      </div>

      <!-- 主体：图表 + 技术指标 -->
      <div class="sp-body">

        <!-- 图表区 -->
        <div class="sp-chart-section" v-loading="loading">
          <div class="sp-chart-header">
            <div class="flex items-center gap-2 flex-wrap">
              <span class="sp-section-title">股价走势</span>
              <el-tag
                v-if="structureData?.available"
                size="small"
                :type="structureStateTagType"
              >
                {{ structureData.structure_state_label }}
              </el-tag>
              <el-tag
                v-if="structureData?.available && structureData.confirm_label"
                size="small"
                :type="structureData.confirm_status === 'confirmed' ? 'primary' : 'warning'"
                effect="plain"
              >
                {{ structureData.confirm_label }}
              </el-tag>
              <el-tooltip
                v-if="structureData?.available && structureData.timeframe_reconciliation"
                :content="structureData.timeframe_reconciliation.reason"
                placement="top"
              >
                <el-tag
                  size="small"
                  :type="reconcileTagType"
                  effect="light"
                >
                  {{ structureData.timeframe_reconciliation.label }} ({{ structureData.timeframe_reconciliation.status }})
                </el-tag>
              </el-tooltip>
            </div>
            <div class="sp-period-group">
              <button
                :class="['sp-period-btn', { active: showStructureOverlay }]"
                @click="toggleStructureOverlay"
              >结构画线</button>
              <span class="sp-period-sep" />
              <button
                v-for="f in freqOptions"
                :key="f.v"
                :class="['sp-period-btn', { active: kFreq === f.v }]"
                @click="setFreq(f.v)"
              >{{ f.l }}</button>
              <template v-if="kFreq !== '5m'">
                <span class="sp-period-sep" />
                <button v-for="p in periods" :key="p.v"
                  :class="['sp-period-btn', { active: klineLimit === p.v }]"
                  @click="setPeriod(p.v)">{{ p.l }}</button>
              </template>
              <el-button
                v-else
                size="small"
                :loading="syncingMinutes"
                @click="syncMinutesNow"
              >同步 5m</el-button>
            </div>
          </div>
          <div v-if="loadError" class="sp-center">
            <el-empty :description="loadError" :image-size="80">
              <template #extra><el-button size="small" @click="reloadData">重试</el-button></template>
            </el-empty>
          </div>
          <div v-else-if="!loading && activeBarCount === 0" class="sp-center">
            <el-empty
              :description="kFreq === '5m' ? '暂无 5m 分钟线，点击同步即可拉取' : '暂无K线数据，请先「同步数据」'"
              :image-size="80"
            >
              <template #extra>
                <el-button v-if="kFreq === '5m'" type="primary" size="small" :loading="syncingMinutes" @click="syncMinutesNow">同步 5m 分钟线</el-button>
                <el-button v-else type="primary" size="small" :loading="syncing" @click="syncStockNow">同步数据</el-button>
              </template>
            </el-empty>
          </div>
          <div v-else ref="kChartRef" class="sp-chart" />
        </div>

        <!-- 技术指标面板 -->
        <el-card class="sp-ind-card">
          <template #header><span class="sp-card-title">技术指标</span></template>
          <el-empty v-if="!latestIndicator" description="暂无数据，点击「计算指标」" :image-size="60" />
          <div v-else class="sp-ind-body">
            <div v-for="group in indicatorGroups" :key="group.title" class="sp-ind-group">
              <div class="sp-ind-group-title">{{ group.title }}</div>
              <div v-for="item in group.items" :key="item.label" class="sp-ind-row">
                <span class="sp-ind-label">{{ item.label }}</span>
                <span :class="['sp-ind-val', item.cls]">{{ item.value }}</span>
              </div>
            </div>
          </div>
        </el-card>

      </div><!-- /sp-body -->

      <!-- ③ 因果价格结构、空间风险预算与同行 100 基准线 -->
      <el-card v-if="structureData?.available" class="sp-struct-card" shadow="never">
        <template #header>
          <div class="flex items-center justify-between flex-wrap gap-2">
            <span class="sp-card-title flex items-center flex-wrap gap-1.5">
              因果价格结构与 Space/Risk 预算
              <el-tag size="small" type="info">
                {{ structureData.adjusted_mode === 'qfq' ? '前复权 QFQ' : '未复权参考' }}
              </el-tag>
              <el-tag
                v-if="structureData.confirm_label"
                size="small"
                :type="structureData.confirm_status === 'confirmed' ? 'primary' : 'warning'"
                effect="plain"
              >
                末段{{ structureData.confirm_label }}
              </el-tag>
              <el-tag
                v-if="structureData.breakpoints && structureData.breakpoints.length > 0"
                size="small"
                type="info"
                effect="plain"
              >
                断点隔离 {{ structureData.breakpoints.length }} 处（现段自 {{ structureData.latest_segment_start_date }}）
              </el-tag>
            </span>
            <span class="text-xs text-gray-500">
              CIR 收盘强度: <b>{{ structureData.close_in_range_pct ?? '—' }}%</b>
              <span v-if="structureData.gap_open_fade" class="ml-2 text-red-500 font-semibold">· 高开假阴线预警</span>
            </span>
          </div>
        </template>
        <el-row :gutter="12">
          <el-col :xs="24" :md="12">
            <div class="sp-struct-grid">
              <div class="sg-item">
                <span class="sg-lbl">阻力窄带</span>
                <span class="sg-val is-up">
                  {{ structureData.resistance_zone ? `${structureData.resistance_zone.lower.toFixed(2)} ~ ${structureData.resistance_zone.upper.toFixed(2)}` : '—' }}
                </span>
              </div>
              <div class="sg-item">
                <span class="sg-lbl">支撑窄带</span>
                <span class="sg-val is-down">
                  {{ structureData.support_zone ? `${structureData.support_zone.lower.toFixed(2)} ~ ${structureData.support_zone.upper.toFixed(2)}` : '—' }}
                </span>
              </div>
              <div class="sg-item">
                <span class="sg-lbl">推动低点 / 失效线</span>
                <span class="sg-val">{{ structureData.invalidation_ref?.toFixed(2) ?? structureData.thrust_low?.toFixed(2) ?? '—' }}</span>
              </div>
              <div class="sg-item">
                <span class="sg-lbl">最近上方阻力</span>
                <span class="sg-val">
                  {{ structureData.next_resistance_lower ? structureData.next_resistance_lower.toFixed(2) : (structureData.headroom_status === 'unknown_ath' ? '历史新高·未知' : '—') }}
                </span>
              </div>
              <div class="sg-item">
                <span class="sg-lbl">Space / Risk 比</span>
                <span class="sg-val">{{ structureData.space_risk_ratio ?? '—' }}</span>
              </div>
              <div class="sg-item">
                <span class="sg-lbl">k=2 追高上限 P_max</span>
                <span class="sg-val">{{ structureData.max_entry_price?.toFixed(2) ?? '—' }}</span>
              </div>
            </div>
            <div v-if="structureData.unfilled_gaps?.length" class="mt-2 text-xs text-gray-500">
              未回补缺口：
              <span v-for="(g, i) in structureData.unfilled_gaps" :key="i" class="mr-2">
                {{ g.date }} {{ g.direction === 'up' ? '上跳' : '下跳' }} [{{ g.lower.toFixed(2) }}~{{ g.upper.toFixed(2) }}]
              </span>
            </div>
            <!-- CYQ 换手衰减筹码分布 -->
            <div v-if="structureData.cyq" class="mt-3 pt-3 border-t border-gray-100">
              <div class="flex items-center justify-between mb-2">
                <span class="text-xs font-semibold text-gray-600">CYQ 换手衰减筹码分布（近 210 日）</span>
                <el-tag size="small" :type="structureData.cyq.used_real_turnover ? 'success' : 'info'" effect="plain">
                  {{ structureData.cyq.used_real_turnover ? '真实换手率衰减' : '量能估算衰减' }}
                </el-tag>
              </div>
              <div class="sp-cyq-grid">
                <div class="sg-item">
                  <span class="sg-lbl">获利盘比例</span>
                  <span :class="['sg-val', structureData.cyq.benefit_part >= 70 ? 'is-up' : structureData.cyq.benefit_part <= 30 ? 'is-down' : '']">
                    {{ structureData.cyq.benefit_part.toFixed(1) }}%
                  </span>
                </div>
                <div class="sg-item">
                  <span class="sg-lbl">平均成本</span>
                  <span class="sg-val">{{ structureData.cyq.avg_cost.toFixed(2) }}</span>
                </div>
                <div class="sg-item">
                  <span class="sg-lbl">70%筹码 (集中度 {{ structureData.cyq.conc_70_pct.toFixed(1) }}%)</span>
                  <span class="sg-val">{{ structureData.cyq.cost_70_low.toFixed(2) }} ~ {{ structureData.cyq.cost_70_high.toFixed(2) }}</span>
                </div>
                <div class="sg-item">
                  <span class="sg-lbl">90%筹码 (集中度 {{ structureData.cyq.conc_90_pct.toFixed(1) }}%)</span>
                  <span class="sg-val">{{ structureData.cyq.cost_90_low.toFixed(2) }} ~ {{ structureData.cyq.cost_90_high.toFixed(2) }}</span>
                </div>
              </div>
              <div v-if="structureData.cyq.profile?.length" ref="cyqChartRef" class="sp-cyq-chart mt-2" />
            </div>
          </el-col>
          <el-col :xs="24" :md="12">
            <div class="text-xs font-semibold text-gray-500 mb-1.5">
              同行与指数「100 基准线」横比（{{ structureData.industry || '同市场' }} · 近 20 日）
            </div>
            <el-table :data="structureData.peer_norm_rows || []" size="small" border>
              <el-table-column prop="name" label="标的" min-width="90" />
              <el-table-column prop="last_close" label="最新价" width="80" />
              <el-table-column label="Rel-100" width="85">
                <template #default="{ row }">
                  <span :class="(row.rel_100 ?? 100) >= 100 ? 'is-up' : 'is-down'">
                    {{ row.rel_100 ?? '—' }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="Pivot-100" width="95">
                <template #default="{ row }">
                  <span v-if="row.pivot_100 != null" :class="row.above_pivot ? 'is-up font-semibold' : ''">
                    {{ row.pivot_100 }}{{ row.above_pivot ? ' ↗' : '' }}
                  </span>
                  <span v-else>—</span>
                </template>
              </el-table-column>
            </el-table>
          </el-col>
        </el-row>
      </el-card>
    </template>

    <TradePlanDrawer
      v-model="showPlanDrawer"
      :default-ts-code="selectedCode"
      :default-stock-name="stockMeta.name"
      :default-price="basicInfo ? Number(basicInfo.close) : null"
      :default-structure="structureData"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { echarts } from '@/plugins/echarts'
import { init as kInit, dispose as kDispose, getOverlayClass, registerOverlay } from 'klinecharts'
import type { Chart as KChart } from 'klinecharts'
import { Search } from '@element-plus/icons-vue'
import TradePlanDrawer from '../components/TradePlanDrawer.vue'
import {
  fetchStockDaily, fetchStockMinute, syncStockMinuteBars, fetchStockIndicators, computeIndicators, fetchStockDetail,
  fetchStockList, fetchStockStructure, syncStock, searchStocks, syncStockList,
  type StockDaily, type StockMinuteBar, type StockIndicator, type StockStructureSnapshot
} from '@/api/quant'
import { ElMessage } from 'element-plus'

defineOptions({ name: 'StockDetail' })

const route = useRoute()
const DEFAULT_STOCK = { ts_code: '000001.SZ', name: '平安银行', industry: '银行' }

// ── 搜索 ───────────────────────────────────────────────────────────
const selectedCode  = ref('')
const searchResults = ref<{ ts_code: string; name: string; industry: string | null }[]>([])
const searching     = ref(false)
const initingList   = ref(false)
const stockTotal    = ref<number | null>(null)

function remoteSearch(q: string) {
  if (!q.trim()) { searchResults.value = []; return }
  searching.value = true
  searchStocks(q.trim())
    .then((res: any) => {
      searchResults.value = Array.isArray(res) ? res : []
    })
    .catch(() => { searchResults.value = [] })
    .finally(() => { searching.value = false })
}

function onCodeChange(code: string) {
  if (!code) { selectedCode.value = ''; return }
  selectedCode.value = code
}
function applyDefaultStock() {
  selectedCode.value = DEFAULT_STOCK.ts_code
  searchResults.value = [{ ...DEFAULT_STOCK }]
}

function onSearchClear() { applyDefaultStock() }

async function initStockList() {
  initingList.value = true
  try {
    const res = await syncStockList() as any
    if (res?.synced != null) stockTotal.value = Number(res.synced)
    ElMessage.success(`股票列表初始化完成，共 ${res.synced} 条`)
  } catch {
    ElMessage.error('初始化失败，请检查 Tushare Token')
  } finally {
    initingList.value = false
  }
}

function fmtListDate(v: string | null | undefined): string {
  if (!v) return '—'
  const s = String(v).trim()
  return /^\d{8}$/.test(s) ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}` : s
}

// ── 股票元数据 ─────────────────────────────────────────────────────
interface StockMeta { name: string; industry: string; area: string; market: string; list_date: string }
const stockMeta = ref<StockMeta>({ name: '', industry: '', area: '', market: '', list_date: '' })

async function loadStockMeta(code: string) {
  try {
    const d = await fetchStockDetail(code) as any
    if (d) {
      stockMeta.value = {
        name:      d.name      ?? '',
        industry:  d.industry  ?? '',
        area:      d.area      ?? '',
        market:    d.market    ?? '',
        list_date: d.list_date ?? '',
      }
      // keep the current option in searchResults with the real name for display
      const existing = searchResults.value.find(r => r.ts_code === code)
      if (existing) existing.name = d.name ?? code
      else searchResults.value = [{ ts_code: code, name: d.name ?? code, industry: d.industry ?? null }]
    }
  } catch { /* ignore */ }
}

// ── 状态 ───────────────────────────────────────────────────────────
const loading   = ref(false)
const computing = ref(false)
const syncing   = ref(false)
const syncingMinutes = ref(false)
const loadError = ref('')
const kFreq = ref<'D' | 'W' | 'M' | '5m'>('D')
const klineLimit = ref(90)
const dailyData  = ref<StockDaily[]>([])
const chartDailyBars = ref<StockDaily[]>([])
const minuteBars = ref<StockMinuteBar[]>([])
const indicators = ref<StockIndicator[]>([])
const showStructureOverlay = ref(true)
const showPlanDrawer = ref(false)
const structureData = ref<StockStructureSnapshot | null>(null)

const structureStateTagType = computed(() => {
  const s = structureData.value?.structure_state
  if (s === 'uptrend_continuation' || s === 'breakout_pending_hold') return 'danger'
  if (s === 'pullback_consolidation') return 'warning'
  if (s === 'downtrend_relay_risk') return 'success'
  return 'info'
})

const reconcileTagType = computed(() => {
  const st = structureData.value?.timeframe_reconciliation?.status
  if (st === 'match') return 'success'
  if (st === 'partial') return 'primary'
  if (st === 'mismatch') return 'danger'
  return 'info'
})

interface StructLevelExt {
  label: string
  color: string
  xOffset: number
  yOffset: number
}

function ensureStructLevelOverlayRegistered() {
  if (getOverlayClass('structLevelLine')) return
  registerOverlay<StructLevelExt>({
    name: 'structLevelLine',
    totalStep: 2,
    needDefaultPointFigure: false,
    needDefaultXAxisFigure: false,
    needDefaultYAxisFigure: false,
    createPointFigures: ({ overlay, coordinates, bounding }) => {
      if (!coordinates.length) return []
      const y = coordinates[0].y
      const ext = overlay.extendData
      const color = ext?.color || '#64748b'
      const xOff = ext?.xOffset ?? 0
      const yOff = ext?.yOffset ?? 0
      return [
        {
          type: 'line',
          attrs: {
            coordinates: [{ x: 0, y }, { x: bounding.width, y }],
          },
          ignoreEvent: true,
        },
        {
          type: 'text',
          attrs: {
            x: Math.max(80, bounding.width - 8 - xOff),
            y: Math.max(14, Math.min(bounding.height - 12, y + yOff)),
            text: ext?.label || '',
            align: 'right',
            baseline: 'middle',
          },
          styles: {
            style: 'fill',
            color: '#111827',
            backgroundColor: 'rgba(248, 250, 252, 0.94)',
            borderStyle: 'solid',
            borderSize: 1,
            borderColor: color,
            borderRadius: 3,
            paddingLeft: 5,
            paddingRight: 5,
            paddingTop: 2,
            paddingBottom: 2,
            size: 11,
            weight: 600,
          },
          ignoreEvent: true,
        },
      ]
    },
  })
}

function syncStructureOverlays() {
  if (!kChart) return
  ensureStructLevelOverlayRegistered()
  kChart.removeOverlay({ groupId: 'structure_levels' })
  if (!showStructureOverlay.value || !structureData.value?.available) return
  const s = structureData.value

  const rawLevels: { name: string; price: number | null | undefined; color: string; style: 'solid' | 'dashed' }[] = [
    { name: '阻力上沿', price: s.resistance_zone?.upper, color: '#ef4444', style: 'solid' },
    { name: '阻力内沿', price: s.resistance_zone?.lower, color: '#f59e0b', style: 'dashed' },
    { name: 'CYQ均成本', price: s.cyq?.avg_cost, color: '#8b5cf6', style: 'dashed' },
    { name: '箱体中线', price: s.box_mid, color: '#64748b', style: 'dashed' },
    { name: '支撑内沿', price: s.support_zone?.upper, color: '#06b6d4', style: 'dashed' },
    { name: '支撑下沿', price: s.support_zone?.lower, color: '#10b981', style: 'solid' },
    { name: '失效基准', price: s.invalidation_ref ?? s.thrust_low, color: '#dc2626', style: 'dashed' },
    { name: '上方目标', price: s.next_resistance_lower, color: '#f97316', style: 'dashed' },
  ]

  const levels = rawLevels
    .filter((lv): lv is { name: string; price: number; color: string; style: 'solid' | 'dashed' } =>
      lv.price != null && Number.isFinite(lv.price),
    )
    .sort((a, b) => b.price - a.price)

  const prices = [
    ...kCurrentData.flatMap((d) => [Number(d.low), Number(d.high)]),
    ...levels.map((lv) => lv.price),
  ].filter((v) => Number.isFinite(v))
  const span = prices.length ? Math.max(Math.max(...prices) - Math.min(...prices), 0.01) : 1.0
  const collideTol = span * 0.08

  // 碰撞避让：相邻价位在 8% 价格跨度(约22px高度)内时，最多错位 12 档避免标签重叠
  const placed: { price: number; slot: number }[] = []
  for (const lv of levels) {
    const usedSlots = new Set<number>()
    for (const prev of placed) {
      if (Math.abs(prev.price - lv.price) <= collideTol) {
        usedSlots.add(prev.slot)
      }
    }
    let slot = 0
    while (usedSlots.has(slot) && slot < 11) {
      slot += 1
    }
    placed.push({ price: lv.price, slot })

    const xOffset = (slot % 4) * 136
    const yOffset = Math.floor(slot / 4) * -18
    kChart?.createOverlay({
      name: 'structLevelLine',
      groupId: 'structure_levels',
      lock: true,
      points: [{ value: lv.price }],
      extendData: {
        label: `${lv.name} ${lv.price.toFixed(2)}`,
        color: lv.color,
        xOffset,
        yOffset,
      },
      styles: {
        line: { color: lv.color, size: lv.style === 'solid' ? 1.5 : 1, style: lv.style },
      },
    })
  }
}

function toggleStructureOverlay() {
  showStructureOverlay.value = !showStructureOverlay.value
  syncStructureOverlays()
}

const freqOptions = [
  { l: '日K', v: 'D' },
  { l: '周K', v: 'W' },
  { l: '月K', v: 'M' },
  { l: '5m',  v: '5m' },
] as const

const periods = [
  { l: '1个月', v: 30  },
  { l: '3个月', v: 90  },
  { l: '6个月', v: 180 },
  { l: '1年',   v: 365 },
  { l: '全部',  v: 1000 },
]

function setFreq(f: 'D' | 'W' | 'M' | '5m') {
  if (kFreq.value === f) return
  kFreq.value = f
  reloadData()
}

function setPeriod(v: number) { klineLimit.value = v; reloadData() }

const activeBarCount = computed(() =>
  kFreq.value === '5m' ? minuteBars.value.length : chartDailyBars.value.length,
)

const basicInfo       = computed(() => dailyData.value[dailyData.value.length - 1] ?? null)
const latestIndicator = computed(() => indicators.value[indicators.value.length - 1] ?? null)

const infoCards = computed(() => {
  const d = basicInfo.value
  if (!d) return []
  const cc  = Number(d.pct_chg ?? 0) >= 0 ? 'is-up' : 'is-down'
  const fmt = (v: number | null, dp = 2) => v != null ? Number(v).toFixed(dp) : '—'
  return [
    { label: '最新价',       value: fmt(d.close),  cls: cc },
    { label: '涨跌额',       value: Number(d.change ?? 0) >= 0 ? `+${fmt(d.change)}` : fmt(d.change), cls: cc },
    { label: '开盘价',       value: fmt(d.open),   cls: '' },
    { label: '最高价',       value: fmt(d.high),   cls: 'is-up' },
    { label: '最低价',       value: fmt(d.low),    cls: 'is-down' },
    { label: '昨收',         value: fmt(d.pre_close), cls: '' },
    { label: '成交量(万手)', value: d.vol    ? (Number(d.vol)    / 10000).toFixed(1) : '—', cls: '' },
    { label: '成交额(亿)',   value: d.amount ? (Number(d.amount) / 100000).toFixed(2) : '—', cls: '' },
  ]
})

const indicatorGroups = computed(() => {
  const ind = latestIndicator.value
  if (!ind) return []
  const f   = (v: number | null, dp = 2) => v != null ? Number(v).toFixed(dp) : '—'
  const sgn = (v: number | null) => v == null ? '' : Number(v) >= 0 ? 'is-up' : 'is-down'
  const rsi = (v: number | null) => v == null ? '' : Number(v) > 70 ? 'is-up' : Number(v) < 30 ? 'is-down' : ''
  const kdj = (v: number | null) => v == null ? '' : Number(v) > 80 ? 'is-up' : Number(v) < 20 ? 'is-down' : ''
  return [
    { title: '均线 (MA)', items: [
      { label: 'MA5',  value: f(ind.ma5),  cls: '' },
      { label: 'MA10', value: f(ind.ma10), cls: '' },
      { label: 'MA20', value: f(ind.ma20), cls: '' },
      { label: 'MA60', value: f(ind.ma60), cls: '' },
    ]},
    { title: 'MACD (12,26,9)', items: [
      { label: 'DIF',  value: f(ind.macd_dif, 4), cls: sgn(ind.macd_dif) },
      { label: 'DEA',  value: f(ind.macd_dea, 4), cls: sgn(ind.macd_dea) },
      { label: 'MACD (2×)', value: ind.macd_bar != null ? f(Number(ind.macd_bar) * 2, 4) : '—', cls: sgn(ind.macd_bar) },
    ]},
    { title: 'RSI', items: [
      { label: 'RSI6',  value: f(ind.rsi6),  cls: rsi(ind.rsi6) },
      { label: 'RSI14', value: f(ind.rsi14), cls: rsi(ind.rsi14) },
    ]},
    { title: 'BOLL (20,2)', items: [
      { label: '上轨', value: f(ind.boll_upper), cls: '' },
      { label: '中轨', value: f(ind.boll_mid),   cls: '' },
      { label: '下轨', value: f(ind.boll_lower), cls: '' },
    ]},
    { title: 'KDJ (9,3,3)', items: [
      { label: 'K', value: f(ind.kdj_k), cls: kdj(ind.kdj_k) },
      { label: 'D', value: f(ind.kdj_d), cls: kdj(ind.kdj_d) },
      { label: 'J', value: f(ind.kdj_j), cls: kdj(ind.kdj_j) },
    ]},
  ]
})

// ── KLineChart ─────────────────────────────────────────────────────
const kChartRef = ref<HTMLElement>()
const cyqChartRef = ref<HTMLElement>()
let kChart: KChart | null = null
let cyqChart: echarts.ECharts | null = null
let kCurrentData: any[] = []

function renderCyqChart() {
  if (!cyqChartRef.value || !structureData.value?.cyq?.profile?.length) {
    if (cyqChart) {
      cyqChart.dispose()
      cyqChart = null
    }
    return
  }
  if (!cyqChart) {
    cyqChart = echarts.init(cyqChartRef.value)
  }
  const prof = structureData.value.cyq.profile
  cyqChart.setOption({
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const p = Array.isArray(params) ? params[0] : params
        const row = prof[p.dataIndex]
        return `${row.price.toFixed(2)} 元：占比 ${row.share_pct.toFixed(2)}%（${row.is_profit ? '获利盘' : '套牢盘'}）`
      },
    },
    grid: { top: 8, bottom: 20, left: 48, right: 14 },
    xAxis: { type: 'value', axisLabel: { fontSize: 10, formatter: '{value}%' }, splitLine: { lineStyle: { opacity: 0.25 } } },
    yAxis: { type: 'category', data: prof.map((r) => r.price.toFixed(2)), axisLabel: { fontSize: 10 } },
    series: [{
      type: 'bar',
      data: prof.map((r) => ({
        value: r.share_pct,
        itemStyle: { color: r.is_profit ? '#ef4444' : '#64748b', borderRadius: [0, 2, 2, 0] },
      })),
    }],
  })
}

function dateToTs(d: string): number {
  const s = d.length === 8 ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : d
  return new Date(s).getTime()
}

function renderKChart() {
  if (!kChartRef.value) return
  try {
    if (kFreq.value === '5m') {
      kCurrentData = minuteBars.value
        .filter(d => d.open != null && d.high != null && d.low != null && d.close != null)
        .map(d => ({
          timestamp: new Date(d.trade_time).getTime(),
          open: Number(d.open), high: Number(d.high),
          low:  Number(d.low),  close: Number(d.close),
          volume: Number(d.vol ?? 0),
        }))
    } else {
      kCurrentData = chartDailyBars.value
        .filter(d => d.open != null && d.high != null && d.low != null && d.close != null)
        .map(d => ({
          timestamp: dateToTs(d.trade_date),
          open: Number(d.open), high: Number(d.high),
          low:  Number(d.low),  close: Number(d.close),
          volume: Number(d.vol ?? 0),
        }))
    }
    if (kCurrentData.length === 0) return
    const targetPeriod = kFreq.value === '5m'
      ? { type: 'minute' as const, span: 5 }
      : kFreq.value === 'W'
        ? { type: 'week' as const, span: 1 }
        : kFreq.value === 'M'
          ? { type: 'month' as const, span: 1 }
          : { type: 'day' as const, span: 1 }
    if (!kChart) {
      kChart = kInit(kChartRef.value)
      if (!kChart) return
      kChart.setDataLoader({ getBars: (p: any) => { p.callback(kCurrentData, false) } })
      kChart.createIndicator({ name: 'MA', calcParams: [5, 10, 20, 60] }, false, { id: 'candle_pane' })
      kChart.createIndicator('VOL')
      kChart.createIndicator('MACD')
      kChart.setSymbol({ ticker: selectedCode.value, pricePrecision: 2, volumePrecision: 0 })
      kChart.setPeriod(targetPeriod)
    } else {
      kChart.setPeriod(targetPeriod)
      kChart.resetData()
    }
    syncStructureOverlays()
  } catch (e) { console.error('[KLineChart]', e) }
}

// ── 数据加载 ────────────────────────────────────────────────────────
async function loadData() {
  const code = selectedCode.value
  if (!code) return
  loadError.value = ''
  loading.value = true
  try {
    const barPromise = kFreq.value === '5m'
      ? fetchStockMinute(code, { limit: 240 })
      : fetchStockDaily(code, { limit: klineLimit.value, freq: kFreq.value })
    const dailySnapshotPromise = kFreq.value === 'D'
      ? barPromise
      : fetchStockDaily(code, { limit: 1, freq: 'D' })

    const [barRes, snapRes, iRes, sRes] = await Promise.allSettled([
      barPromise,
      dailySnapshotPromise,
      fetchStockIndicators(code, { limit: klineLimit.value }),
      fetchStockStructure(code),
    ])

    if (kFreq.value === '5m') {
      minuteBars.value = barRes.status === 'fulfilled' ? ((barRes.value as any).items ?? []).slice().reverse() : []
    } else {
      chartDailyBars.value = barRes.status === 'fulfilled' ? ((barRes.value as any).items ?? []).slice().reverse() : []
    }
    dailyData.value = snapRes.status === 'fulfilled' ? ((snapRes.value as any).items ?? []).slice().reverse() : []
    indicators.value = iRes.status === 'fulfilled' ? ((iRes.value as any).items ?? []).slice().reverse() : []
    structureData.value = sRes.status === 'fulfilled' ? (sRes.value as StockStructureSnapshot) : null
  } catch { loadError.value = '数据加载失败' }
  finally  { loading.value = false }
  await nextTick()
  requestAnimationFrame(() => {
    renderKChart()
    renderCyqChart()
  })
}

async function syncMinutesNow() {
  if (!selectedCode.value) return
  syncingMinutes.value = true
  try {
    const res = await syncStockMinuteBars(selectedCode.value, 240)
    ElMessage.success(`5m 分钟线同步 ${res?.synced ?? 0} 条`)
    await loadData()
  } catch {
    ElMessage.error('5m 分钟线同步失败，请稍后重试')
  } finally {
    syncingMinutes.value = false
  }
}

function reloadData() { loadError.value = ''; loadData() }

async function syncStockNow() {
  if (!selectedCode.value) return
  syncing.value = true
  try {
    const res = await syncStock(selectedCode.value) as any
    ElMessage.success(`同步完成：日线 ${res.daily_synced} 条`)
    await loadData()
    if (dailyData.value.length > 0) await computeIndicatorsNow()
  } catch { ElMessage.error('同步失败，请检查 Tushare Token 或网络') }
  finally  { syncing.value = false }
}

async function computeIndicatorsNow() {
  if (!selectedCode.value) return
  computing.value = true
  try {
    await computeIndicators(selectedCode.value)
    ElMessage.success('指标计算完成')
    await loadData()
  } catch { ElMessage.error('计算失败，请先同步日线数据') }
  finally  { computing.value = false }
}

// ── 生命周期 ────────────────────────────────────────────────────────
let ro: ResizeObserver | null = null

function resetStock() {
  if (kChart) { kDispose(kChart); kChart = null }
  if (cyqChart) { cyqChart.dispose(); cyqChart = null }
  stockMeta.value = { name: '', industry: '', area: '', market: '', list_date: '' }
  dailyData.value  = []
  chartDailyBars.value = []
  minuteBars.value = []
  indicators.value = []
  structureData.value = null
  loadError.value  = ''
}

watch(selectedCode, (code) => {
  if (!code) return
  resetStock()
  Promise.all([loadData(), loadStockMeta(code)])
})

watch(kChartRef, (el) => {
  if (el && !ro) {
    ro = new ResizeObserver(() => { if (kChart) kChart.resize(); else renderKChart() })
    ro.observe(el)
  }
})

onMounted(async () => {
  fetchStockList({ page: 1, page_size: 1 })
    .then((res: any) => {
      if (res && typeof res.total === 'number') stockTotal.value = res.total
    })
    .catch(() => {})
  const urlCode = route.params.ts_code as string
  if (urlCode) {
    selectedCode.value = urlCode
    searchResults.value = [{ ts_code: urlCode, name: urlCode, industry: null }]
  } else {
    applyDefaultStock()
  }
})

onUnmounted(() => {
  ro?.disconnect()
  if (kChart) { kDispose(kChart); kChart = null }
  if (cyqChart) { cyqChart.dispose(); cyqChart = null }
})
</script>

<style scoped lang="scss">
.sp-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 20px;
  min-height: 100%;
  box-sizing: border-box;
}

/* ── 搜索栏 ── */
.sp-search-wrap {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 10px;
}
.sp-search-hint {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}
.sp-search {
  width: 380px;
  :deep(.el-select__wrapper) {
    border-radius: 20px;
    box-shadow: 0 0 0 1px var(--el-border-color) inset;
    &:hover { box-shadow: 0 0 0 1px var(--el-color-primary) inset; }
  }
  :deep(.el-select__selection) { padding-left: 4px; }
}
.sp-empty { flex: 1; display: flex; align-items: center; justify-content: center; }

/* ── 标题行 ── */
.sp-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}
.sp-title-left { display: flex; align-items: center; gap: 8px; }
.sp-name  { margin: 0; font-size: 20px; font-weight: 700; color: var(--el-text-color-primary); }
.sp-code  { font-size: 13px; color: var(--el-text-color-secondary); }
.sp-title-actions { display: flex; gap: 8px; }

/* ── 基础信息表 ── */
.sp-info-table {
  display: flex;
  flex-shrink: 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  overflow: hidden;
  background: var(--el-bg-color);
}
.sp-info-cell {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 10px 14px;
  gap: 4px;
  border-right: 1px solid var(--el-border-color-lighter);
  &:last-child { border-right: none; }
}
.sp-info-label { font-size: 12px; color: var(--el-text-color-secondary); }
.sp-info-val   { font-size: 14px; font-weight: 600; color: var(--el-text-color-primary); }

/* ── 行情条 ── */
.sp-pricebar {
  display: flex;
  flex-shrink: 0;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  overflow: hidden;
}
.sp-pi {
  flex: 1;
  padding: 10px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  border-right: 1px solid var(--el-border-color-lighter);
  &:last-child { border-right: none; }
}
.sp-pi-label { font-size: 12px; color: var(--el-text-color-secondary); }
.sp-pi-value { font-size: 15px; font-weight: 700; }

/* ── 主体 ── */
.sp-body {
  display: flex;
  gap: 12px;
  flex: 1;
  min-height: 0;
  align-items: stretch;
}

/* ── 图表区 ── */
.sp-chart-section {
  flex: 1;
  min-width: 0;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.sp-chart-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px 8px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  flex-shrink: 0;
}
.sp-section-title { font-size: 14px; font-weight: 600; color: var(--el-text-color-primary); }
.sp-period-group  { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.sp-period-sep    { width: 1px; height: 16px; background: var(--el-border-color); margin: 0 3px; }
.sp-period-btn {
  padding: 3px 10px;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  background: transparent;
  color: var(--el-text-color-regular);
  font-size: 12px;
  cursor: pointer;
  transition: all .15s;
  &:hover { border-color: var(--el-color-primary); color: var(--el-color-primary); }
  &.active {
    background: var(--el-color-primary);
    border-color: var(--el-color-primary);
    color: #fff;
  }
}
.sp-chart  { width: 100%; height: 520px; }
.sp-center { display: flex; align-items: center; justify-content: center; height: 520px; }

/* ── 指标面板 ── */
.sp-ind-card {
  width: 260px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  :deep(.el-card__header) { flex-shrink: 0; }
  :deep(.el-card__body) { padding: 10px 14px; flex: 1; min-height: 0; overflow-y: auto; }
}
.sp-card-title    { font-weight: 600; font-size: 14px; }
.sp-ind-body      { display: flex; flex-direction: column; gap: 12px; }
.sp-ind-group     { display: flex; flex-direction: column; gap: 4px; }
.sp-ind-group-title { font-size: 11px; color: var(--el-text-color-secondary); font-weight: 700; text-transform: uppercase; margin-bottom: 3px; }
.sp-ind-row       { display: flex; justify-content: space-between; font-size: 13px; line-height: 1.6; }
.sp-ind-label     { color: var(--el-text-color-secondary); }
.sp-ind-val       { font-weight: 600; }

/* ── 搜索下拉自定义 ── */
:deep(.sp-search-popper) {
  .sp-sg-code    { font-weight: 600; margin-right: 8px; color: var(--el-text-color-primary); }
  .sp-sg-name    { color: var(--el-text-color-regular); margin-right: 8px; }
  .sp-sg-tag     { font-size: 11px; color: var(--el-text-color-secondary); background: var(--el-fill-color); padding: 1px 4px; border-radius: 3px; }
}

/* ── 颜色 ── */
.is-up   { color: #ef4444; }
.is-down { color: #22c55e; }

.sp-struct-card {
  flex-shrink: 0;
  border-radius: 8px;
}

.sp-struct-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.sg-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
}

.sg-lbl {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.sg-val {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.sp-cyq-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.sp-cyq-chart {
  width: 100%;
  height: 185px;
}
</style>
