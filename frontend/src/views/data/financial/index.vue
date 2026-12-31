<template>
  <div class="data-page">
    <el-card shadow="never" class="toolbar-card">
      <div class="toolbar">
        <div class="toolbar-left">
          <span class="page-title">财务数据工作台</span>
          <el-select
            v-model="tsCode"
            filterable
            remote
            reserve-keyword
            placeholder="输入代码或简称搜索，如 600519"
            :remote-method="handleSearch"
            :loading="searchLoading"
            style="width: 260px"
            @change="loadFinancial"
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

          <el-select v-model="limit" style="width: 115px" @change="loadFinancial">
            <el-option :value="8" label="近 8 期" />
            <el-option :value="12" label="近 12 期" />
            <el-option :value="20" label="近 20 期" />
          </el-select>
        </div>

        <div class="toolbar-actions">
          <el-button :loading="loading" @click="loadFinancial">刷新查询</el-button>
          <el-button type="primary" :loading="syncingSingle" @click="handleSyncSingle">
            同步单股财报与估值
          </el-button>
          <el-button type="warning" plain :loading="triggeringBatch" @click="handleTriggerBatch">
            全市场财报任务
          </el-button>
        </div>
      </div>
    </el-card>

    <el-card shadow="never" class="snapshot-card">
      <template #header>
        <div class="card-header">
          <div class="stock-meta">
            <span class="card-title">
              {{ payload?.basic ? `${payload.basic.name} (${payload.basic.ts_code})` : tsCode }}
            </span>
            <el-tag v-if="payload?.basic?.industry" size="small" type="info">{{ payload.basic.industry }}</el-tag>
            <el-tag v-if="payload?.basic?.market" size="small">{{ payload.basic.market }}</el-tag>
            <span v-if="payload?.daily_basic?.trade_date" class="muted">
              估值截面: {{ payload.daily_basic.trade_date }}
            </span>
          </div>
          <span class="muted">利润表 / 资产负债表 / 现金流表金额单位：亿元</span>
        </div>
      </template>

      <div class="valuation-grid">
        <div class="val-cell">
          <span class="val-label">收盘价</span>
          <span class="val-num">{{ fmtNum(payload?.daily_basic?.close, 2) }} 元</span>
        </div>
        <div class="val-cell">
          <span class="val-label">PE (TTM / 静)</span>
          <span class="val-num">{{ fmtNum(payload?.daily_basic?.pe_ttm, 2) }} / {{ fmtNum(payload?.daily_basic?.pe, 2) }}</span>
        </div>
        <div class="val-cell">
          <span class="val-label">市净率 PB</span>
          <span class="val-num">{{ fmtNum(payload?.daily_basic?.pb, 2) }}</span>
        </div>
        <div class="val-cell">
          <span class="val-label">市销率 PS (TTM)</span>
          <span class="val-num">{{ fmtNum(payload?.daily_basic?.ps_ttm, 2) }}</span>
        </div>
        <div class="val-cell">
          <span class="val-label">股息率 (TTM)</span>
          <span class="val-num">{{ fmtPct(payload?.daily_basic?.dv_ttm) }}</span>
        </div>
        <div class="val-cell">
          <span class="val-label">换手率 / 量比</span>
          <span class="val-num">{{ fmtPct(payload?.daily_basic?.turnover_rate) }} / {{ fmtNum(payload?.daily_basic?.volume_ratio, 2) }}</span>
        </div>
        <div class="val-cell">
          <span class="val-label">总市值</span>
          <span class="val-num">{{ fmtYiFromWan(payload?.daily_basic?.total_mv) }}</span>
        </div>
        <div class="val-cell">
          <span class="val-label">流通市值</span>
          <span class="val-num">{{ fmtYiFromWan(payload?.daily_basic?.circ_mv) }}</span>
        </div>
      </div>
    </el-card>

    <el-card shadow="never" class="tabs-card">
      <el-tabs v-model="activeTab" v-loading="loading">
        <el-tab-pane :label="`财务指标 (${finaRows.length})`" name="fina">
          <el-table :data="finaRows" border stripe max-height="500" size="small" style="width: 100%">
            <el-table-column prop="end_date" label="报告期" width="105" fixed />
            <el-table-column prop="ann_date" label="公告日" width="105" />
            <el-table-column label="EPS(元)" width="85" align="right">
              <template #default="{ row }">{{ fmtNum(row.eps, 3) }}</template>
            </el-table-column>
            <el-table-column label="BPS(元)" width="85" align="right">
              <template #default="{ row }">{{ fmtNum(row.bps, 2) }}</template>
            </el-table-column>
            <el-table-column label="ROE(%)" width="85" align="right">
              <template #default="{ row }">{{ fmtNum(row.roe, 2) }}</template>
            </el-table-column>
            <el-table-column label="扣非ROE(%)" width="98" align="right">
              <template #default="{ row }">{{ fmtNum(row.roe_dt, 2) }}</template>
            </el-table-column>
            <el-table-column label="毛利率(%)" width="92" align="right">
              <template #default="{ row }">{{ fmtNum(row.grossprofit_margin, 2) }}</template>
            </el-table-column>
            <el-table-column label="净利率(%)" width="92" align="right">
              <template #default="{ row }">{{ fmtNum(row.netprofit_margin, 2) }}</template>
            </el-table-column>
            <el-table-column label="资产负债率(%)" width="112" align="right">
              <template #default="{ row }">{{ fmtNum(row.debt_to_assets, 2) }}</template>
            </el-table-column>
            <el-table-column label="流动/速动比率" width="116" align="right">
              <template #default="{ row }">{{ fmtNum(row.current_ratio, 2) }} / {{ fmtNum(row.quick_ratio, 2) }}</template>
            </el-table-column>
            <el-table-column label="营收同比(%)" width="105" align="right">
              <template #default="{ row }">
                <span :class="pctClass(row.or_yoy ?? row.tr_yoy)">{{ fmtNum(row.or_yoy ?? row.tr_yoy, 2) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="净利同比(%)" width="105" align="right">
              <template #default="{ row }">
                <span :class="pctClass(row.netprofit_yoy)">{{ fmtNum(row.netprofit_yoy, 2) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="扣非净利(亿)" width="108" align="right">
              <template #default="{ row }">{{ fmtYi(row.profit_dedt) }}</template>
            </el-table-column>
            <el-table-column label="每股经营现金流" min-width="140" align="right">
              <template #default="{ row }">{{ fmtNum(row.ocfps, 3) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`利润表 (${incomeRows.length})`" name="income">
          <el-table :data="incomeRows" border stripe max-height="500" size="small">
            <el-table-column prop="end_date" label="报告期" width="105" fixed />
            <el-table-column prop="ann_date" label="公告日" width="105" />
            <el-table-column prop="report_type" label="类型" width="70" align="center" />
            <el-table-column label="营业总收入(亿)" min-width="120" align="right">
              <template #default="{ row }">{{ fmtYi(row.total_revenue) }}</template>
            </el-table-column>
            <el-table-column label="营业收入(亿)" min-width="115" align="right">
              <template #default="{ row }">{{ fmtYi(row.revenue) }}</template>
            </el-table-column>
            <el-table-column label="营业总成本(亿)" min-width="120" align="right">
              <template #default="{ row }">{{ fmtYi(row.total_cogs) }}</template>
            </el-table-column>
            <el-table-column label="营业利润(亿)" min-width="115" align="right">
              <template #default="{ row }">{{ fmtYi(row.operate_profit) }}</template>
            </el-table-column>
            <el-table-column label="净利润(亿)" min-width="110" align="right">
              <template #default="{ row }">{{ fmtYi(row.n_income) }}</template>
            </el-table-column>
            <el-table-column label="归母净利润(亿)" min-width="120" align="right">
              <template #default="{ row }">{{ fmtYi(row.n_income_attr_p) }}</template>
            </el-table-column>
            <el-table-column label="基本EPS" width="90" align="right">
              <template #default="{ row }">{{ fmtNum(row.basic_eps, 3) }}</template>
            </el-table-column>
            <el-table-column label="稀释EPS" width="90" align="right">
              <template #default="{ row }">{{ fmtNum(row.diluted_eps, 3) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`资产负债表 (${balanceRows.length})`" name="balance">
          <el-table :data="balanceRows" border stripe max-height="500" size="small">
            <el-table-column prop="end_date" label="报告期" width="105" fixed />
            <el-table-column prop="ann_date" label="公告日" width="105" />
            <el-table-column prop="report_type" label="类型" width="70" align="center" />
            <el-table-column label="资产总计(亿)" min-width="115" align="right">
              <template #default="{ row }">{{ fmtYi(row.total_assets) }}</template>
            </el-table-column>
            <el-table-column label="负债合计(亿)" min-width="115" align="right">
              <template #default="{ row }">{{ fmtYi(row.total_liab) }}</template>
            </el-table-column>
            <el-table-column label="归母股东权益(亿)" min-width="130" align="right">
              <template #default="{ row }">{{ fmtYi(row.total_hldr_eqy_exc_min_int) }}</template>
            </el-table-column>
            <el-table-column label="货币资金(亿)" min-width="110" align="right">
              <template #default="{ row }">{{ fmtYi(row.money_cap) }}</template>
            </el-table-column>
            <el-table-column label="应收账款(亿)" min-width="110" align="right">
              <template #default="{ row }">{{ fmtYi(row.accounts_receiv) }}</template>
            </el-table-column>
            <el-table-column label="存货(亿)" min-width="105" align="right">
              <template #default="{ row }">{{ fmtYi(row.inventories) }}</template>
            </el-table-column>
            <el-table-column label="流动资产(亿)" min-width="110" align="right">
              <template #default="{ row }">{{ fmtYi(row.total_cur_assets) }}</template>
            </el-table-column>
            <el-table-column label="流动负债(亿)" min-width="110" align="right">
              <template #default="{ row }">{{ fmtYi(row.total_cur_liab) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`现金流量表 (${cashflowRows.length})`" name="cashflow">
          <el-table :data="cashflowRows" border stripe max-height="500" size="small">
            <el-table-column prop="end_date" label="报告期" width="105" fixed />
            <el-table-column prop="ann_date" label="公告日" width="105" />
            <el-table-column prop="report_type" label="类型" width="70" align="center" />
            <el-table-column label="经营现金流净额(亿)" min-width="140" align="right">
              <template #default="{ row }">
                <span :class="pctClass(row.n_cashflow_act)">{{ fmtYi(row.n_cashflow_act) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="投资现金流净额(亿)" min-width="140" align="right">
              <template #default="{ row }">{{ fmtYi(row.n_cashflow_inv_act) }}</template>
            </el-table-column>
            <el-table-column label="筹资现金流净额(亿)" min-width="140" align="right">
              <template #default="{ row }">{{ fmtYi(row.n_cash_flows_fnc_act) }}</template>
            </el-table-column>
            <el-table-column label="销售商品收现(亿)" min-width="135" align="right">
              <template #default="{ row }">{{ fmtYi(row.c_fr_sale_sg) }}</template>
            </el-table-column>
            <el-table-column label="期末现金余额(亿)" min-width="135" align="right">
              <template #default="{ row }">{{ fmtYi(row.c_cash_equ_end_period) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchStockFinancial,
  searchStocks,
  syncStockFinancial,
  triggerDataTask,
  type StockFinancialPayload,
} from '@/api/quant'

defineOptions({ name: 'DataFinancial' })

const tsCode = ref('000001.SZ')
const limit = ref(12)
const activeTab = ref('fina')
const loading = ref(false)
const searchLoading = ref(false)
const syncingSingle = ref(false)
const triggeringBatch = ref(false)

const stockOptions = ref<{ ts_code: string; name: string; industry: string | null; market: string | null }[]>([
  { ts_code: '000001.SZ', name: '平安银行', industry: '银行', market: '主板' },
  { ts_code: '600519.SH', name: '贵州茅台', industry: '白酒', market: '主板' },
  { ts_code: '300750.SZ', name: '宁德时代', industry: '电气设备', market: '创业板' },
])

const payload = ref<StockFinancialPayload | null>(null)

const finaRows = computed(() => payload.value?.fina_indicators || [])
const incomeRows = computed(() => payload.value?.income_statements || [])
const balanceRows = computed(() => payload.value?.balance_sheets || [])
const cashflowRows = computed(() => payload.value?.cash_flows || [])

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

async function loadFinancial() {
  if (!tsCode.value) return
  loading.value = true
  try {
    payload.value = await fetchStockFinancial(tsCode.value, { limit: limit.value })
  } catch (e: any) {
    ElMessage.error(e?.message || '读取财务数据失败')
  } finally {
    loading.value = false
  }
}

async function handleSyncSingle() {
  if (!tsCode.value) return
  syncingSingle.value = true
  try {
    const res = await syncStockFinancial(tsCode.value)
    ElMessage.success(
      `${res.ts_code} 同步完成：指标 ${res.fina_indicator} / 利润表 ${res.income} / 资产负债表 ${res.balance_sheet} / 现金流 ${res.cashflow}`,
    )
    await loadFinancial()
  } catch (e: any) {
    ElMessage.error(e?.message || '单股财务同步失败')
  } finally {
    syncingSingle.value = false
  }
}

async function handleTriggerBatch() {
  triggeringBatch.value = true
  try {
    const res = await triggerDataTask('financial')
    ElMessage.success(`已投递全市场财报同步任务 (task_id: ${res.task_id})`)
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
  return `${Number(v).toFixed(2)}%`
}

function fmtYi(v: number | null | undefined): string {
  if (v == null || Number.isNaN(Number(v))) return '--'
  return (Number(v) / 1e8).toFixed(2)
}

function fmtYiFromWan(v: number | null | undefined): string {
  if (v == null || Number.isNaN(Number(v))) return '--'
  return `${(Number(v) / 1e4).toFixed(2)} 亿`
}

function pctClass(v: number | null | undefined): string {
  if (v == null) return ''
  const n = Number(v)
  if (n > 0) return 'num-up'
  if (n < 0) return 'num-down'
  return ''
}

onMounted(loadFinancial)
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

.page-title,
.card-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.option-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
}

.option-sub,
.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.stock-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.valuation-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px 14px;
}

@media (max-width: 960px) {
  .valuation-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.val-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
}

.val-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.val-num {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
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
