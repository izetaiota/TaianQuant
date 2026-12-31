<template>
  <div class="data-page">
    <el-card shadow="never" class="toolbar-card">
      <div class="toolbar">
        <div class="toolbar-left">
          <span class="page-title">技术数据工作台</span>
          <el-select
            v-model="tsCode"
            filterable
            remote
            reserve-keyword
            placeholder="输入代码或简称搜索，如 600519"
            :remote-method="handleSearch"
            :loading="searchLoading"
            style="width: 260px"
            @change="loadAll"
          >
            <el-option
              v-for="item in stockOptions"
              :key="item.ts_code"
              :label="`${item.ts_code} ${item.name}`"
              :value="item.ts_code"
            >
              <div class="option-row">
                <span>{{ item.ts_code }} {{ item.name }}</span>
                <span class="option-sub">{{ item.industry || item.market || '' }}</span>
              </div>
            </el-option>
          </el-select>

          <el-select v-model="limit" style="width: 115px" @change="loadAll">
            <el-option :value="60" label="近 60 日" />
            <el-option :value="120" label="近 120 日" />
            <el-option :value="250" label="近 250 日" />
          </el-select>
        </div>

        <div class="toolbar-actions">
          <el-button :loading="loading" @click="loadAll">刷新查询</el-button>
          <el-button type="primary" :loading="computing" @click="handleCompute">
            重算技术指标
          </el-button>
          <el-button :loading="syncingDaily" @click="handleSyncDaily">同步该股日线</el-button>
          <el-button type="warning" plain :loading="triggeringBatch" @click="handleTriggerBatch">
            全市场指标任务
          </el-button>
        </div>
      </div>
    </el-card>

    <el-row :gutter="12" class="kpi-row">
      <el-col :xs="12" :sm="8" :md="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">最新收盘 ({{ latestRow?.trade_date || '--' }})</div>
          <div class="kpi-val" :class="pctClass(latestRow?.pct_chg)">
            {{ fmtNum(latestRow?.close, 2) }}
          </div>
          <div class="kpi-sub" :class="pctClass(latestRow?.pct_chg)">
            {{ fmtPct(latestRow?.pct_chg) }}
          </div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">均线系统 (MA5 / MA20)</div>
          <div class="kpi-val">{{ fmtNum(latestRow?.ma5, 2) }}</div>
          <div class="kpi-sub">MA20: {{ fmtNum(latestRow?.ma20, 2) }} / MA60: {{ fmtNum(latestRow?.ma60, 2) }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">MACD (DIF / DEA / 柱)</div>
          <div class="kpi-val" :class="pctClass(latestRow?.macd_bar)">
            {{ fmtNum(latestRow?.macd_bar, 3) }}
          </div>
          <div class="kpi-sub">DIF {{ fmtNum(latestRow?.macd_dif, 3) }} · DEA {{ fmtNum(latestRow?.macd_dea, 3) }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">RSI (6 / 14)</div>
          <div class="kpi-val">{{ fmtNum(latestRow?.rsi6, 2) }}</div>
          <div class="kpi-sub">RSI14: {{ fmtNum(latestRow?.rsi14, 2) }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">KDJ (K / D / J)</div>
          <div class="kpi-val">{{ fmtNum(latestRow?.kdj_k, 1) }} / {{ fmtNum(latestRow?.kdj_d, 1) }}</div>
          <div class="kpi-sub">J: {{ fmtNum(latestRow?.kdj_j, 2) }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">BOLL / ATR14</div>
          <div class="kpi-val">{{ fmtNum(latestRow?.boll_mid, 2) }}</div>
          <div class="kpi-sub">
            [{{ fmtNum(latestRow?.boll_lower, 2) }}, {{ fmtNum(latestRow?.boll_upper, 2) }}] · ATR {{ fmtNum(latestRow?.atr14, 2) }}
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="12" class="info-row">
      <el-col :xs="24" :md="14">
        <el-card shadow="never" class="section-card">
          <template #header>
            <div class="card-header">
              <span class="card-title">因果结构位置与支撑阻力</span>
              <el-tag v-if="structure?.structure_state_label" size="small" type="primary">
                {{ structure.structure_state_label }}
              </el-tag>
            </div>
          </template>
          <div v-if="structure && structure.available !== false" class="struct-grid">
            <div class="struct-item">
              <span class="struct-key">支撑区间</span>
              <span class="struct-val">
                {{
                  structure.support_zone
                    ? `${fmtNum(structure.support_zone.lower, 2)} ~ ${fmtNum(structure.support_zone.upper, 2)}`
                    : '--'
                }}
              </span>
            </div>
            <div class="struct-item">
              <span class="struct-key">阻力区间</span>
              <span class="struct-val">
                {{
                  structure.resistance_zone
                    ? `${fmtNum(structure.resistance_zone.lower, 2)} ~ ${fmtNum(structure.resistance_zone.upper, 2)}`
                    : '--'
                }}
              </span>
            </div>
            <div class="struct-item">
              <span class="struct-key">关键 Pivot</span>
              <span class="struct-val">{{ fmtNum(structure.pivot_100, 2) }}</span>
            </div>
            <div class="struct-item">
              <span class="struct-key">失效参考价 / 1%风控股数</span>
              <span class="struct-val">
                {{ fmtNum(structure.invalidation_ref, 2) }}
                <template v-if="structure.max_shares_100"> / {{ structure.max_shares_100 }} 股</template>
              </span>
            </div>
          </div>
          <el-empty v-else description="暂无结构分析数据，请确认日线行情已同步" :image-size="48" />
        </el-card>
      </el-col>

      <el-col :xs="24" :md="10">
        <el-card shadow="never" class="section-card">
          <template #header>
            <div class="card-header">
              <span class="card-title">日线数据质量体检 (DataCleaner)</span>
              <el-tag v-if="cleanSummary" size="small" :type="cleanSummary.vol_anomalies > 0 ? 'warning' : 'success'">
                总行数 {{ cleanSummary.total_rows }}
              </el-tag>
            </div>
          </template>
          <div v-if="cleanSummary" class="clean-body">
            <div class="clean-metrics">
              <span>成交量异常: <strong>{{ cleanSummary.vol_anomalies }}</strong> 条</span>
              <span>涨跌停标记: <strong>{{ cleanSummary.price_limit_flags }}</strong> 条</span>
            </div>
            <div class="clean-nulls">
              <span class="clean-label">字段缺失统计:</span>
              <el-tag
                v-for="(cnt, col) in cleanSummary.null_counts"
                :key="String(col)"
                size="small"
                :type="Number(cnt) > 0 ? 'danger' : 'info'"
              >
                {{ col }}: {{ cnt }}
              </el-tag>
              <span v-if="Object.keys(cleanSummary.null_counts || {}).length === 0" class="muted">无缺失字段</span>
            </div>
          </div>
          <el-empty v-else description="暂无体检结果，需先同步日线行情" :image-size="48" />
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="table-card">
      <template #header>
        <div class="card-header">
          <span class="card-title">{{ tsCode }} 技术指标明细（共 {{ mergedRows.length }} 条）</span>
          <span class="muted">若技术指标为空，可点击上方「重算技术指标」立即基于日线计算</span>
        </div>
      </template>

      <el-table :data="mergedRows" v-loading="loading" border stripe max-height="520" size="small">
        <el-table-column prop="trade_date" label="交易日" width="105" fixed />
        <el-table-column label="收盘价" width="84" align="right">
          <template #default="{ row }">
            <span :class="pctClass(row.pct_chg)">{{ fmtNum(row.close, 2) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="涨跌幅" width="84" align="right">
          <template #default="{ row }">
            <span :class="pctClass(row.pct_chg)">{{ fmtPct(row.pct_chg) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="MA5" width="76" align="right">
          <template #default="{ row }">{{ fmtNum(row.ma5, 2) }}</template>
        </el-table-column>
        <el-table-column label="MA10" width="76" align="right">
          <template #default="{ row }">{{ fmtNum(row.ma10, 2) }}</template>
        </el-table-column>
        <el-table-column label="MA20" width="76" align="right">
          <template #default="{ row }">{{ fmtNum(row.ma20, 2) }}</template>
        </el-table-column>
        <el-table-column label="MA60" width="76" align="right">
          <template #default="{ row }">{{ fmtNum(row.ma60, 2) }}</template>
        </el-table-column>
        <el-table-column label="DIF" width="76" align="right">
          <template #default="{ row }">{{ fmtNum(row.macd_dif, 3) }}</template>
        </el-table-column>
        <el-table-column label="DEA" width="76" align="right">
          <template #default="{ row }">{{ fmtNum(row.macd_dea, 3) }}</template>
        </el-table-column>
        <el-table-column label="MACD柱" width="82" align="right">
          <template #default="{ row }">
            <span :class="pctClass(row.macd_bar)">{{ fmtNum(row.macd_bar, 3) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="RSI6" width="70" align="right">
          <template #default="{ row }">{{ fmtNum(row.rsi6, 2) }}</template>
        </el-table-column>
        <el-table-column label="RSI14" width="72" align="right">
          <template #default="{ row }">{{ fmtNum(row.rsi14, 2) }}</template>
        </el-table-column>
        <el-table-column label="KDJ-K" width="70" align="right">
          <template #default="{ row }">{{ fmtNum(row.kdj_k, 2) }}</template>
        </el-table-column>
        <el-table-column label="KDJ-D" width="70" align="right">
          <template #default="{ row }">{{ fmtNum(row.kdj_d, 2) }}</template>
        </el-table-column>
        <el-table-column label="KDJ-J" width="70" align="right">
          <template #default="{ row }">{{ fmtNum(row.kdj_j, 2) }}</template>
        </el-table-column>
        <el-table-column label="BOLL上" width="78" align="right">
          <template #default="{ row }">{{ fmtNum(row.boll_upper, 2) }}</template>
        </el-table-column>
        <el-table-column label="BOLL中" width="78" align="right">
          <template #default="{ row }">{{ fmtNum(row.boll_mid, 2) }}</template>
        </el-table-column>
        <el-table-column label="BOLL下" width="78" align="right">
          <template #default="{ row }">{{ fmtNum(row.boll_lower, 2) }}</template>
        </el-table-column>
        <el-table-column label="ATR14" width="74" align="right">
          <template #default="{ row }">{{ fmtNum(row.atr14, 3) }}</template>
        </el-table-column>
        <el-table-column label="CCI14" width="76" align="right">
          <template #default="{ row }">{{ fmtNum(row.cci14, 2) }}</template>
        </el-table-column>
        <el-table-column label="WR14" width="70" align="right">
          <template #default="{ row }">{{ fmtNum(row.wr14, 2) }}</template>
        </el-table-column>
        <el-table-column label="+DI/-DI/ADX" width="128" align="right">
          <template #default="{ row }">{{ fmtNum(row.dmi_pdi, 1) }}/{{ fmtNum(row.dmi_mdi, 1) }}/{{ fmtNum(row.adx14, 1) }}</template>
        </el-table-column>
        <el-table-column label="BIAS12" width="76" align="right">
          <template #default="{ row }">
            <span :class="pctClass(row.bias12)">{{ fmtNum(row.bias12, 2) }}%</span>
          </template>
        </el-table-column>
        <el-table-column label="PSY12" width="70" align="right">
          <template #default="{ row }">{{ fmtNum(row.psy12, 1) }}</template>
        </el-table-column>
        <el-table-column label="SuperTrend" width="104" align="right">
          <template #default="{ row }">
            <span v-if="row.supertrend != null" :class="Number(row.supertrend_dir || 0) >= 0 ? 'text-red-500' : 'text-emerald-600'">
              {{ Number(row.supertrend_dir || 0) >= 0 ? '多' : '空' }} {{ fmtNum(row.supertrend, 2) }}
            </span>
            <span v-else>--</span>
          </template>
        </el-table-column>
        <el-table-column label="OBV" min-width="100" align="right">
          <template #default="{ row }">{{ row.obv != null ? Math.round(Number(row.obv)).toLocaleString() : '--' }}</template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- A 股 10 大因子 Rank IC 与离线数据集导出 -->
    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="card-header" style="flex-wrap:wrap">
          <span class="card-title">A 股多因子横截面 Rank IC 检验（基础/财报 + 纯本地 Alpha101/开源风格）</span>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <el-radio-group v-if="icResult?.factors?.length" v-model="icSourceFilter" size="small">
              <el-radio-button value="all">全部({{ icResult.factors.length }})</el-radio-button>
              <el-radio-button value="Alpha101">Alpha101</el-radio-button>
              <el-radio-button value="开源风格">开源风格</el-radio-button>
              <el-radio-button value="基础/财报">基础/财报</el-radio-button>
            </el-radio-group>
            <el-select v-model="icHorizon" size="small" style="width:120px">
              <el-option :value="5" label="未来 5 日收益" />
              <el-option :value="10" label="未来 10 日收益" />
              <el-option :value="20" label="未来 20 日收益" />
            </el-select>
            <el-select v-model="icPeriods" size="small" style="width:110px">
              <el-option :value="1" label="最新单期" />
              <el-option :value="5" label="近 5 期滚动" />
              <el-option :value="8" label="近 8 期滚动" />
            </el-select>
            <el-button size="small" type="primary" plain :loading="icLoading" @click="loadFactorIc">计算全市场 IC</el-button>
            <el-divider direction="vertical" />
            <el-date-picker
              v-model="exportRange"
              type="daterange"
              value-format="YYYY-MM-DD"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              size="small"
              style="width:220px"
            />
            <el-checkbox v-model="exportOnlyCurrent" size="small">仅导当前股</el-checkbox>
            <el-button size="small" type="success" plain :loading="exporting" @click="handleExportDataset">导出离线数据集</el-button>
          </div>
        </div>
      </template>

      <div v-if="exportResult?.path" class="muted mb-2">
        最近导出：<code>{{ exportResult.path }}</code>（{{ exportResult.format }} · {{ exportResult.rows }} 行 · {{ exportResult.stocks ?? 1 }} 只 · {{ Math.round((exportResult.size_bytes ?? 0) / 1024) }} KB）
      </div>
      <div v-if="icResult" class="space-y-2">
        <div class="muted" style="margin-bottom:8px">
          <template v-if="(icResult.periods_used || 1) > 1">
            滚动区间 {{ icResult.start_eval_date }} ~ {{ icResult.eval_date || '—' }}（{{ icResult.periods_used }} 期无重叠 × {{ icResult.horizon_days }} 交易日 · 末期样本 {{ icResult.sample_count }} 只 A 股）
          </template>
          <template v-else>
            基准日 {{ icResult.eval_date || '—' }} → {{ icResult.fwd_date || '—' }}（{{ icResult.horizon_days }} 交易日 · 交叉样本 {{ icResult.sample_count }} 只 A 股）
          </template>
          <span v-if="icResult.note"> · {{ icResult.note }}</span>
        </div>
        <el-table :data="filteredIcFactors" size="small" border stripe max-height="420">
          <el-table-column label="来源" width="90">
            <template #default="{ row }">
              <el-tag
                size="small"
                :type="row.source === 'Alpha101' ? 'primary' : row.source === '开源风格' ? 'success' : 'info'"
                effect="plain"
              >
                {{ row.source || '基础/财报' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="category" label="大类" width="85" />
          <el-table-column prop="label" label="因子名称" min-width="150" />
          <el-table-column prop="key" label="字段名" width="120" />
          <el-table-column prop="sample_count" label="有效样本" width="88" align="right" />
          <el-table-column label="Rank IC均值" width="110" align="right">
            <template #default="{ row }">
              <span v-if="row.rank_ic != null" :class="row.rank_ic >= 0 ? 'num-up' : 'num-down'">
                {{ row.rank_ic >= 0 ? '+' : '' }}{{ row.rank_ic.toFixed(4) }}
              </span>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="ICIR" width="85" align="right">
            <template #default="{ row }">
              <span v-if="row.icir != null" :class="Math.abs(row.icir) >= 0.5 ? 'num-up' : ''">{{ row.icir.toFixed(2) }}</span>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="同向胜率" width="88" align="right">
            <template #default="{ row }">
              {{ row.win_rate_pct != null ? `${row.win_rate_pct.toFixed(0)}%` : '—' }}
            </template>
          </el-table-column>
          <el-table-column label="Q5-Q1多空差" width="110" align="right">
            <template #default="{ row }">
              <span v-if="row.q5_minus_q1_pct != null" :class="row.q5_minus_q1_pct >= 0 ? 'num-up' : 'num-down'">
                {{ row.q5_minus_q1_pct >= 0 ? '+' : '' }}{{ row.q5_minus_q1_pct.toFixed(2) }}%
              </span>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column prop="direction" label="方向" width="68" align="center" />
        </el-table>
      </div>
      <div v-else class="muted">点击「计算全市场 IC」检验估值/规模/动量/质量/成长/杠杆/股息/流动性 10 大因子的横截面预测效力，或一键导出带复权因子数据集。</div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  computeIndicators,
  fetchCleanSummary,
  fetchStockDaily,
  fetchStockIndicators,
  fetchStockStructure,
  searchStocks,
  syncStock,
  triggerDataTask,
  type CleanSummary,
  type StockDaily,
  type StockIndicator,
  type StockStructureSnapshot,
} from '@/api/quant'
import {
  exportAShareDataset,
  fetchFactorIc,
  type ExportDatasetResult,
  type FactorIcResult,
} from '@/api/data'

defineOptions({ name: 'DataTechnical' })

interface MergedTechRow extends Partial<StockIndicator> {
  trade_date: string
  close?: number | null
  pct_chg?: number | null
}

const tsCode = ref('000001.SZ')
const limit = ref(60)
const loading = ref(false)
const searchLoading = ref(false)
const computing = ref(false)
const syncingDaily = ref(false)
const triggeringBatch = ref(false)

const stockOptions = ref<{ ts_code: string; name: string; industry: string | null; market: string | null }[]>([
  { ts_code: '000001.SZ', name: '平安银行', industry: '银行', market: '主板' },
  { ts_code: '600519.SH', name: '贵州茅台', industry: '白酒', market: '主板' },
  { ts_code: '300750.SZ', name: '宁德时代', industry: '电气设备', market: '创业板' },
])

const dailyRows = ref<StockDaily[]>([])
const indicatorRows = ref<StockIndicator[]>([])
const cleanSummary = ref<CleanSummary | null>(null)
const structure = ref<(StockStructureSnapshot & { available?: boolean }) | null>(null)
const icHorizon = ref(5)
const icPeriods = ref(5)
const icLoading = ref(false)
const icResult = ref<FactorIcResult | null>(null)
const icSourceFilter = ref<'all' | 'Alpha101' | '开源风格' | '基础/财报'>('all')
const filteredIcFactors = computed(() => {
  const list = icResult.value?.factors ?? []
  if (icSourceFilter.value === 'all') return list
  return list.filter((f) => (f.source || '基础/财报') === icSourceFilter.value)
})
const exportRange = ref<[string, string]>(['2026-01-01', '2026-12-31'])
const exportOnlyCurrent = ref(true)
const exporting = ref(false)
const exportResult = ref<ExportDatasetResult | null>(null)

async function loadFactorIc() {
  icLoading.value = true
  try {
    icResult.value = await fetchFactorIc(icHorizon.value, undefined, icPeriods.value)
  } finally {
    icLoading.value = false
  }
}

async function handleExportDataset() {
  const [start, end] = exportRange.value || []
  if (!start || !end) {
    ElMessage.warning('请选择导出日期区间')
    return
  }
  exporting.value = true
  try {
    exportResult.value = await exportAShareDataset({
      start_date: start,
      end_date: end,
      ts_codes: exportOnlyCurrent.value ? [tsCode.value] : null,
      adjust_mode: 'qfq',
    })
    if (exportResult.value?.path) {
      ElMessage.success(`导出成功：${exportResult.value.rows} 行 (${exportResult.value.format})`)
    } else {
      ElMessage.info(exportResult.value?.note || '区间内无数据')
    }
  } finally {
    exporting.value = false
  }
}

const mergedRows = computed<MergedTechRow[]>(() => {
  const dailyMap = new Map<string, StockDaily>()
  for (const d of dailyRows.value) {
    dailyMap.set(d.trade_date, d)
  }
  if (indicatorRows.value.length > 0) {
    return indicatorRows.value.map((ind) => {
      const d = dailyMap.get(ind.trade_date)
      return {
        ...ind,
        close: d?.close ?? null,
        pct_chg: d?.pct_chg ?? null,
      }
    })
  }
  return dailyRows.value.map((d) => ({
    trade_date: d.trade_date,
    close: d.close,
    pct_chg: d.pct_chg,
  }))
})

const latestRow = computed<MergedTechRow | null>(() => mergedRows.value[0] || null)

async function handleSearch(q: string) {
  const keyword = q.trim()
  if (!keyword) return
  searchLoading.value = true
  try {
    const res = await searchStocks(keyword)
    if (Array.isArray(res) && res.length > 0) {
      stockOptions.value = res
    }
  } catch {
    // keep current options on transient search failure
  } finally {
    searchLoading.value = false
  }
}

async function loadAll() {
  if (!tsCode.value) return
  loading.value = true
  try {
    const [dailyRes, indRes, cleanRes, structRes] = await Promise.allSettled([
      fetchStockDaily(tsCode.value, { limit: limit.value }),
      fetchStockIndicators(tsCode.value, { limit: limit.value }),
      fetchCleanSummary(tsCode.value, { limit: Math.max(limit.value, 120) }),
      fetchStockStructure(tsCode.value, { limit: 250 }),
    ])
    dailyRows.value = dailyRes.status === 'fulfilled' ? dailyRes.value.items || [] : []
    indicatorRows.value = indRes.status === 'fulfilled' ? indRes.value.items || [] : []
    cleanSummary.value = cleanRes.status === 'fulfilled' ? cleanRes.value : null
    structure.value = structRes.status === 'fulfilled' ? structRes.value : null
  } finally {
    loading.value = false
  }
}

async function handleCompute() {
  if (!tsCode.value) return
  computing.value = true
  try {
    const res = await computeIndicators(tsCode.value)
    ElMessage.success(`${res.ts_code} 技术指标重算完成（共 ${res.computed} 条）`)
    await loadAll()
  } catch (e: any) {
    ElMessage.error(e?.message || '计算失败，请确认日线行情已同步')
  } finally {
    computing.value = false
  }
}

async function handleSyncDaily() {
  if (!tsCode.value) return
  syncingDaily.value = true
  try {
    const res = await syncStock(tsCode.value)
    ElMessage.success(`${res.ts_code} 同步完成，日线 ${res.daily_synced} 条`)
    await loadAll()
  } catch (e: any) {
    ElMessage.error(e?.message || '同步失败')
  } finally {
    syncingDaily.value = false
  }
}

async function handleTriggerBatch() {
  triggeringBatch.value = true
  try {
    const res = await triggerDataTask('indicators')
    ElMessage.success(`已投递全市场技术指标计算任务 (task_id: ${res.task_id})`)
  } catch (e: any) {
    ElMessage.error(e?.message || '触发任务失败')
  } finally {
    triggeringBatch.value = false
  }
}

function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v == null || Number.isNaN(Number(v))) return '--'
  return Number(v).toFixed(digits)
}

function fmtPct(v: number | null | undefined): string {
  if (v == null || Number.isNaN(Number(v))) return '--'
  const n = Number(v)
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`
}

function pctClass(v: number | null | undefined): string {
  if (v == null) return ''
  const n = Number(v)
  if (n > 0) return 'num-up'
  if (n < 0) return 'num-down'
  return ''
}

onMounted(loadAll)
</script>

<style scoped lang="scss">
.data-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.toolbar-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.page-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.option-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
}

.option-sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.kpi-row,
.info-row {
  margin: 0 !important;
}

.kpi-card {
  height: 100%;
}

.kpi-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 6px;
}

.kpi-val {
  font-size: 20px;
  font-weight: 700;
  line-height: 1.25;
  color: var(--el-text-color-primary);
}

.kpi-sub {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-title {
  font-size: 14px;
  font-weight: 600;
}

.section-card {
  height: 100%;
}

.struct-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
}

.struct-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
}

.struct-key {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.struct-val {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.clean-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.clean-metrics {
  display: flex;
  gap: 20px;
  font-size: 13px;
}

.clean-nulls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.clean-label,
.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.num-up {
  color: #ef4444;
  font-weight: 600;
}

.num-down {
  color: #10b981;
  font-weight: 600;
}
</style>
