<template>
  <div class="national-team-page">
    <!-- 顶部工具栏 & 口径提醒 -->
    <el-card shadow="never">
      <div class="toolbar">
        <div class="actions">
          <el-button type="primary" :loading="syncingEtf" @click="handleSyncEtfShare">
            同步 ETF 日份额（Tushare）
          </el-button>
          <el-button :loading="syncingHolders" @click="handleSyncEtfHolders">
            {{ holderStepLabel || '同步 ETF 定期持有人' }}
          </el-button>
          <el-button :loading="syncingStock" @click="handleSyncStockHoldings">
            同步最新十大流通股东季报
          </el-button>
          <el-button :icon="RefreshRight" :loading="loading" @click="loadAll">刷新</el-button>
        </div>
        <div class="disclaimer">
          口径说明：每日 ETF 份额变化仅作为全市场匿名申赎资金流代理指标，不能直接认定为国家队账户实时买入；请结合定期披露持有人底仓交叉印证。
        </div>
      </div>
    </el-card>

    <!-- 概览指标卡 -->
    <el-row :gutter="12" class="mt-3">
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">核心 22 只宽基样本完整度</div>
          <div class="kpi-value">
            {{ etfFlow?.latest_valid_core_count ?? 0 }} / {{ etfFlow?.core_pool_size ?? 22 }}
            <el-tag size="small" :type="etfFlow?.core_complete ? 'success' : 'warning'" class="ml-2">
              {{ etfFlow?.core_complete ? '样本齐全' : '样本未齐' }}
            </el-tag>
          </div>
          <div class="kpi-sub">最新份额日：{{ etfFlow?.latest_date ?? '尚未同步' }}</div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">核心宽基当日估算净申赎</div>
          <div class="kpi-value" :class="numColor(etfFlow?.core_net_inflow_yi)">
            {{ etfFlow?.core_complete ? fmtYi(etfFlow.core_net_inflow_yi) : '缺数暂不合并' }}
          </div>
          <div class="kpi-sub">
            <template v-if="!etfFlow?.core_complete && etfFlow?.partial_inflow_yi != null">
              已到达样本小计：{{ fmtYi(etfFlow.partial_inflow_yi) }}
            </template>
            <template v-else>按 (当日份额 - 上一交易日份额) × 收盘价</template>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">个股「国家队」重仓追踪</div>
          <div class="kpi-value">{{ stockHoldings?.items.length ?? 0 }} 只</div>
          <div class="kpi-sub">
            报告期：{{ stockHoldings?.selected_period ?? '尚无季报' }}
            <span v-if="stockHoldings?.prev_period">（对比 {{ stockHoldings.prev_period }}）</span>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">ETF 定期报告持有人快照</div>
          <div class="kpi-value">{{ etfHolders?.summary.length ?? 0 }} 只</div>
          <div class="kpi-sub">最新披露期：{{ etfHolders?.selected_period ?? '待解析巨潮公告' }}</div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 三大模块 Tab -->
    <el-card shadow="never" class="mt-3" v-loading="loading">
      <el-tabs v-model="activeTab">
        <!-- Tab 1: 宽基/行业 ETF 每日份额净申赎 -->
        <el-tab-pane label="宽基/行业 ETF 每日净申赎（代理）" name="etf-flow">
          <div class="chart-wrap">
            <div ref="flowChartRef" class="flow-chart"></div>
          </div>

          <div class="filter-bar mt-3">
            <el-radio-group v-model="selectedCategory" size="small" @change="loadEtfFlow">
              <el-radio-button value="all">全部 ({{ etfFlow?.etf_rows.length ?? 0 }})</el-radio-button>
              <el-radio-button
                v-for="cat in etfFlow?.category_summary ?? []"
                :key="cat.category"
                :value="cat.category"
              >
                {{ cat.label }} ({{ fmtYi(cat.today_inflow_yi) }})
              </el-radio-button>
            </el-radio-group>
          </div>

          <el-table :data="etfFlow?.etf_rows ?? []" size="small" border stripe class="mt-2" max-height="460">
            <el-table-column prop="ts_code" label="代码" width="105" />
            <el-table-column prop="name" label="ETF 名称" min-width="160">
              <template #default="{ row }">
                <span>{{ row.name }}</span>
                <el-tag v-if="row.is_core_22" size="small" type="info" effect="plain" class="ml-1">核心22</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="category_label" label="指数类别" width="110" />
            <el-table-column prop="trade_date" label="最新日期" width="105" align="center" />
            <el-table-column label="最新份额(万份)" width="130" align="right">
              <template #default="{ row }">{{ fmtNum(row.fd_share, 1) }}</template>
            </el-table-column>
            <el-table-column label="日份额变动(万份)" width="140" align="right">
              <template #default="{ row }">
                <span :class="numColor(row.share_change)">{{ fmtSigned(row.share_change, 1) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="当日净申赎(亿元)" width="135" align="right" sortable prop="net_inflow_amt">
              <template #default="{ row }">
                <b :class="numColor(row.net_inflow_amt)">{{ fmtYi(row.net_inflow_amt) }}</b>
              </template>
            </el-table-column>
            <el-table-column label="近5日累计(亿元)" width="130" align="right">
              <template #default="{ row }">
                <span :class="numColor(row.sum_5d_amt)">{{ fmtYi(row.sum_5d_amt) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="近20日累计(亿元)" width="135" align="right">
              <template #default="{ row }">
                <span :class="numColor(row.sum_20d_amt)">{{ fmtYi(row.sum_20d_amt) }}</span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- Tab 2: 个股十大流通股东里的汇金/证金 -->
        <el-tab-pane label="个股「国家队」十大流通股东（汇金/证金）" name="stocks">
          <div class="filter-bar">
            <span class="label">选择报告期：</span>
            <el-select
              v-model="selectedStockPeriod"
              placeholder="最新报告期"
              size="small"
              style="width: 150px"
              @change="loadStocks"
            >
              <el-option v-for="p in stockHoldings?.periods ?? []" :key="p" :label="p" :value="p" />
            </el-select>
            <span class="hint ml-3">基于 Tushare top10_floatholders 识别中央汇金、中证金融、国新、梧桐树等持仓及跨期变动。</span>
          </div>

          <el-empty
            v-if="!stockHoldings?.items.length"
            description="暂无个股国家队持股记录，可点击上方「同步最新十大流通股东季报」拉取数据"
            :image-size="70"
          />
          <el-table v-else :data="stockHoldings.items" size="small" border stripe class="mt-2" max-height="540">
            <el-table-column label="股票" min-width="150">
              <template #default="{ row }">
                <el-link type="primary" @click="goStock(row.ts_code)">
                  {{ row.name }}（{{ row.ts_code }}）
                </el-link>
              </template>
            </el-table-column>
            <el-table-column prop="industry" label="行业" width="100" />
            <el-table-column label="跨期变动" width="90" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="actionTagType(row.action)" effect="dark">{{ row.action }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="本期占比%" width="100" align="right">
              <template #default="{ row }">{{ fmtNum(row.national_hold_ratio, 2) }}%</template>
            </el-table-column>
            <el-table-column label="上期占比%" width="100" align="right">
              <template #default="{ row }">
                {{ row.prev_hold_ratio != null ? `${row.prev_hold_ratio.toFixed(2)}%` : '--' }}
              </template>
            </el-table-column>
            <el-table-column label="比例变化" width="95" align="right">
              <template #default="{ row }">
                <span :class="numColor(row.ratio_change)">
                  {{ row.ratio_change != null ? `${fmtSigned(row.ratio_change, 2)}%` : '--' }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="国家队持仓主体" min-width="260">
              <template #default="{ row }">
                <el-tag
                  v-for="(h, idx) in row.holders"
                  :key="idx"
                  size="small"
                  effect="plain"
                  class="mr-1 mb-1"
                >
                  {{ h.name }} ({{ h.ratio ?? '--' }}%)
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="最新价 / 涨跌" width="130" align="right">
              <template #default="{ row }">
                <span>{{ fmtNum(row.close, 2) }}</span>
                <span v-if="row.pct_chg != null" :class="numColor(row.pct_chg)" class="ml-1">
                  {{ fmtSigned(row.pct_chg, 2) }}%
                </span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- Tab 3: 巨潮资讯 ETF 定期报告持有人占比 -->
        <el-tab-pane label="ETF 定期持有人占比（巨潮资讯底仓）" name="etf-holders">
          <div class="filter-bar">
            <span class="label">披露报告期：</span>
            <el-select
              v-model="selectedHolderPeriod"
              placeholder="最新报告期"
              size="small"
              style="width: 150px"
              @change="loadEtfHolders"
            >
              <el-option v-for="p in etfHolders?.periods ?? []" :key="p" :label="p" :value="p" />
            </el-select>
            <span class="hint ml-3">来源：东方财富/巨潮资讯 ETF 年度与中期报告前十名持有人（2025/2024年报等定期披露底仓）。</span>
          </div>

          <el-empty
            v-if="!etfHolders?.summary.length"
            description="尚无已解析的 ETF 定期报告持有人数据，可点击「同步巨潮定期持有人」尝试抓取"
            :image-size="70"
          />
          <template v-else>
            <el-table :data="etfHolders.summary" size="small" border stripe class="mt-2">
              <el-table-column prop="ts_code" label="ETF 代码" width="105" />
              <el-table-column prop="name" label="名称" width="170" />
              <el-table-column prop="category_label" label="指数类别" width="110" />
              <el-table-column label="国家队合计占比" width="130" align="right">
                <template #default="{ row }">
                  <b class="up">{{ row.national_ratio.toFixed(2) }}%</b>
                </template>
              </el-table-column>
              <el-table-column label="持有份额(万份)" width="135" align="right">
                <template #default="{ row }">{{ fmtNum(row.national_share, 1) }}</template>
              </el-table-column>
              <el-table-column label="较上期变动(万份)" width="145" align="right">
                <template #default="{ row }">
                  <span :class="numColor(row.national_share_change)">{{ fmtSigned(row.national_share_change, 1) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="持有人主体" min-width="240">
                <template #default="{ row }">
                  <el-tag v-for="(n, idx) in row.national_holders" :key="idx" size="small" type="danger" effect="plain" class="mr-1">
                    {{ n }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="出处" width="90" align="center">
                <template #default="{ row }">
                  <a v-if="row.source_url" :href="row.source_url" target="_blank" rel="noopener" class="ext-link">查看公告</a>
                  <span v-else>--</span>
                </template>
              </el-table-column>
            </el-table>

            <div class="section-sub mt-3">前十名持有人完整明细（高亮显示国家队主体）</div>
            <el-table :data="etfHolders.holders" size="small" border max-height="360" class="mt-1">
              <el-table-column prop="etf_name" label="ETF" width="160" />
              <el-table-column prop="rank" label="排名" width="60" align="center" />
              <el-table-column label="持有人名称" min-width="240">
                <template #default="{ row }">
                  <span>{{ row.holder_name }}</span>
                  <el-tag v-if="row.is_national" size="small" type="danger" effect="dark" class="ml-2">国家队</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="持有份额(万份)" width="130" align="right">
                <template #default="{ row }">{{ fmtNum(row.hold_share, 1) }}</template>
              </el-table-column>
              <el-table-column label="占比%" width="95" align="right">
                <template #default="{ row }">{{ row.hold_ratio.toFixed(2) }}%</template>
              </el-table-column>
              <el-table-column label="较上期(万份)" width="125" align="right">
                <template #default="{ row }">
                  <span :class="numColor(row.share_change)">{{ fmtSigned(row.share_change, 1) }}</span>
                </template>
              </el-table-column>
            </el-table>
          </template>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { RefreshRight } from '@element-plus/icons-vue'
import { echarts } from '@/plugins/echarts'
import {
  fetchNationalEtfFlow,
  fetchNationalEtfHolders,
  fetchNationalTeamStocks,
  fetchSyncEtfHoldersStatus,
  fetchSyncEtfShareStatus,
  triggerSyncEtfHolders,
  triggerSyncEtfShare,
  triggerSyncInstitutionHoldings,
  type EtfFlowOverviewResp,
  type EtfHoldersOverviewResp,
  type NationalTeamStocksResp,
} from '@/api/market'

const router = useRouter()
const activeTab = ref('etf-flow')
const loading = ref(false)
const syncingEtf = ref(false)
const syncingHolders = ref(false)
const holderStepLabel = ref('')
const syncingStock = ref(false)

const selectedCategory = ref('all')
const selectedStockPeriod = ref('')
const selectedHolderPeriod = ref('')

const etfFlow = ref<EtfFlowOverviewResp | null>(null)
const stockHoldings = ref<NationalTeamStocksResp | null>(null)
const etfHolders = ref<EtfHoldersOverviewResp | null>(null)

const flowChartRef = ref<HTMLElement | null>(null)
let chartInst: echarts.ECharts | null = null
let etfPollTimer: ReturnType<typeof setInterval> | null = null
let holderPollTimer: ReturnType<typeof setInterval> | null = null

function fmtNum(v: number | null | undefined, digits = 2) {
  return v == null ? '--' : v.toFixed(digits)
}

function fmtSigned(v: number | null | undefined, digits = 2) {
  if (v == null) return '--'
  return `${v > 0 ? '+' : ''}${v.toFixed(digits)}`
}

function fmtYi(v: number | null | undefined) {
  if (v == null) return '--'
  return `${v > 0 ? '+' : ''}${v.toFixed(2)} 亿`
}

function numColor(v: number | null | undefined) {
  if (v == null || v === 0) return 'flat'
  return v > 0 ? 'up' : 'down'
}

function actionTagType(act: string): 'danger' | 'warning' | 'success' | 'info' {
  if (act === '新进' || act === '增持') return 'danger'
  if (act === '减持') return 'success'
  return 'info'
}

function goStock(code: string) {
  router.push(`/quant/stock/${encodeURIComponent(code)}`)
}

function renderChart() {
  if (!flowChartRef.value) return
  if (!chartInst) {
    chartInst = echarts.init(flowChartRef.value)
  }
  const seriesData = etfFlow.value?.daily_series ?? []
  const dates = seriesData.map((d) => d.trade_date)
  const coreVals = seriesData.map((d) => d.core_net_inflow_yi)

  chartInst.setOption({
    tooltip: {
      trigger: 'axis',
      formatter: (params: any[]) => {
        const idx = params?.[0]?.dataIndex ?? 0
        const row = seriesData[idx]
        if (!row) return ''
        const coreStr = row.core_complete
          ? `${fmtYi(row.core_net_inflow_yi)}（22只齐全）`
          : `样本未齐(${row.core_valid_count}/${etfFlow.value?.core_pool_size ?? 22})，小计 ${fmtYi(row.partial_inflow_yi)}`
        return `${row.trade_date}<br/>核心宽基池：<b>${coreStr}</b>`
      },
    },
    grid: { left: 56, right: 24, top: 32, bottom: 28 },
    xAxis: { type: 'category', data: dates, axisLabel: { fontSize: 11 } },
    yAxis: {
      type: 'value',
      name: '净申赎(亿元)',
      splitLine: { lineStyle: { type: 'dashed' } },
    },
    series: [
      {
        name: '核心22宽基净申赎(亿元)',
        type: 'bar',
        data: coreVals.map((v) => ({
          value: v,
          itemStyle: { color: (v ?? 0) >= 0 ? '#ef4444' : '#22c55e' },
        })),
        barMaxWidth: 26,
      },
    ],
  })
}

async function loadEtfFlow() {
  try {
    etfFlow.value = await fetchNationalEtfFlow(30, selectedCategory.value)
    await nextTick()
    renderChart()
  } catch {
    etfFlow.value = null
  }
}

async function loadStocks() {
  try {
    stockHoldings.value = await fetchNationalTeamStocks(selectedStockPeriod.value || undefined, 100)
    if (!selectedStockPeriod.value && stockHoldings.value.selected_period) {
      selectedStockPeriod.value = stockHoldings.value.selected_period
    }
  } catch {
    stockHoldings.value = null
  }
}

async function loadEtfHolders() {
  try {
    etfHolders.value = await fetchNationalEtfHolders(undefined, selectedHolderPeriod.value || undefined)
    if (!selectedHolderPeriod.value && etfHolders.value.selected_period) {
      selectedHolderPeriod.value = etfHolders.value.selected_period
    }
  } catch {
    etfHolders.value = null
  }
}

async function loadAll() {
  loading.value = true
  try {
    await Promise.all([loadEtfFlow(), loadStocks(), loadEtfHolders()])
  } finally {
    loading.value = false
  }
}

function stopPoll() {
  if (etfPollTimer) {
    clearInterval(etfPollTimer)
    etfPollTimer = null
  }
}

async function pollEtfSync() {
  try {
    const st = await fetchSyncEtfShareStatus()
    if (st?.running) return
    stopPoll()
    syncingEtf.value = false
    await loadEtfFlow()
    if (st?.last_error && (st.records ?? 0) === 0) {
      ElMessage.error(`ETF 份额同步失败：${st.last_error}`)
    } else if ((st?.records ?? 0) === 0) {
      ElMessage.warning('同步完成但上游未返回新份额数据，请检查 Tushare fund_share 权限')
    } else {
      ElMessage.success(`ETF 份额同步完成：${st.synced_etfs} 只 ETF / ${st.records} 条记录`)
    }
  } catch {
    // ignore single transient error
  }
}

async function handleSyncEtfShare() {
  if (syncingEtf.value) return
  syncingEtf.value = true
  try {
    const res = await triggerSyncEtfShare(35)
    ElMessage.info(res?.message || '已启动 ETF 份额后台同步')
    stopPoll()
    etfPollTimer = setInterval(pollEtfSync, 2000)
    await pollEtfSync()
  } catch {
    syncingEtf.value = false
    ElMessage.warning('触发 ETF 份额同步失败')
  }
}

function stopHolderPoll() {
  if (holderPollTimer) {
    clearInterval(holderPollTimer)
    holderPollTimer = null
  }
}

async function pollHoldersSync() {
  try {
    const st = await fetchSyncEtfHoldersStatus()
    if (st?.running) {
      holderStepLabel.value = st.total ? `抓取持有人 ${st.current ?? 0}/${st.total}` : '抓取持有人…'
      return
    }
    stopHolderPoll()
    syncingHolders.value = false
    holderStepLabel.value = ''
    await loadEtfHolders()
    if (st?.last_error && (st.holder_rows ?? 0) === 0) {
      ElMessage.error(`定期持有人同步失败：${st.last_error}`)
    } else if ((st?.holder_rows ?? 0) === 0) {
      ElMessage.warning('同步完成但未解析到前十名持有人，请检查网络或 PDF 解析日志')
    } else {
      ElMessage.success(`ETF 定期持有人同步完成：${st.matched_etfs} 只 ETF / ${st.holder_rows} 条记录`)
    }
  } catch {
    // ignore single transient error
  }
}

async function handleSyncEtfHolders() {
  if (syncingHolders.value) return
  syncingHolders.value = true
  holderStepLabel.value = '启动中…'
  try {
    const res = await triggerSyncEtfHolders(12)
    ElMessage.info(res?.message || '已启动 ETF 定期持有人抓取')
    stopHolderPoll()
    holderPollTimer = setInterval(pollHoldersSync, 2000)
    await pollHoldersSync()
  } catch {
    syncingHolders.value = false
    holderStepLabel.value = ''
    ElMessage.warning('触发定期持有人同步失败')
  }
}

async function handleSyncStockHoldings() {
  syncingStock.value = true
  try {
    const res: any = await triggerSyncInstitutionHoldings()
    ElMessage.success(res?.message || '正在同步最新十大流通股东季报，约 1~2 分钟后刷新')
  } catch {
    ElMessage.warning('触发机构持股季报同步失败')
  } finally {
    syncingStock.value = false
  }
}

watch(activeTab, () => {
  if (activeTab.value === 'etf-flow') {
    nextTick(() => {
      renderChart()
      chartInst?.resize()
    })
  }
})

function onResize() {
  chartInst?.resize()
}

onMounted(() => {
  window.addEventListener('resize', onResize)
  loadAll()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  stopPoll()
  stopHolderPoll()
  chartInst?.dispose()
  chartInst = null
})
</script>

<style scoped>
.national-team-page { padding: 4px 0 18px; }
.toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
.disclaimer { font-size: 12px; color: var(--el-text-color-secondary); }
.kpi-card { min-height: 102px; }
.kpi-label { font-size: 12px; color: var(--el-text-color-secondary); }
.kpi-value { font-size: 20px; font-weight: 700; margin: 6px 0 4px; display: flex; align-items: center; }
.kpi-sub { font-size: 12px; color: var(--el-text-color-placeholder); }
.chart-wrap { width: 100%; }
.flow-chart { width: 100%; height: 280px; }
.filter-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.label { font-size: 13px; color: var(--el-text-color-regular); }
.hint { font-size: 12px; color: var(--el-text-color-secondary); }
.section-sub { font-size: 13px; font-weight: 600; color: var(--el-text-color-primary); }
.ext-link { color: var(--el-color-primary); text-decoration: none; }
.ext-link:hover { text-decoration: underline; }
.up { color: #ef4444; }
.down { color: #16a34a; }
.flat { color: var(--el-text-color-secondary); }
</style>
