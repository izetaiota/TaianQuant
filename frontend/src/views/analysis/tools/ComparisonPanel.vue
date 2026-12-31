<template>
  <div class="space-y-4">
    <!-- 选股对比栏 -->
    <div class="art-card-sm !px-5 !py-4 space-y-3">
      <div class="flex flex-wrap items-center gap-2">
        <el-autocomplete
          v-model="addInput"
          :fetch-suggestions="searchStock"
          placeholder="搜索并添加对比股票（最多8只）"
          style="width: 260px"
          :trigger-on-focus="false"
          clearable
          @select="onAddStock"
        >
          <template #default="{ item }">
            <div class="flex items-center gap-2 py-0.5">
              <span class="font-semibold text-[12px] min-w-[84px] text-primary">{{ item.ts_code }}</span>
              <span class="flex-1 text-[12px]">{{ item.name }}</span>
            </div>
          </template>
        </el-autocomplete>
        <el-input
          v-model="periodFilter"
          placeholder="报告期 YYYYMMDD（可空）"
          clearable
          style="width: 215px"
        />
        <el-button type="primary" :loading="loading" :disabled="codes.length < 2" @click="runCompare">
          横向对比（{{ codes.length }} 只）
        </el-button>
        <el-button v-if="codes.length >= 1" plain :loading="loadingPeers" @click="fillPeers(codes[0])">
          带入 {{ codes[0] }} 同业龙头
        </el-button>
      </div>

      <div class="flex flex-wrap items-center gap-1.5">
        <span class="text-[12px] text-g-500 mr-1">对比篮子：</span>
        <el-tag
          v-for="c in codes"
          :key="c"
          closable
          size="small"
          effect="plain"
          @close="removeCode(c)"
        >
          {{ c }}
        </el-tag>
        <span v-if="codes.length < 2" class="text-[12px] text-amber-600 ml-2">至少选择 2 只股票即可开始对比</span>
      </div>
    </div>

    <div v-if="!result && !loading" class="art-card-sm !px-5 !py-6">
      <el-empty description="选择至少 2 只股票并点击「横向对比」，或一键带入同业龙头" :image-size="72" />
    </div>

    <div v-else-if="result" class="art-card-sm !px-5 !py-4 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="text-[14px] font-semibold text-g-800">横向估值、盈利与动量矩阵（★ 为组内最优项）</span>
        <span class="text-[11px] text-g-400">
          报告期口径：{{ result.distinct_periods.join(' / ') || '暂无' }}
        </span>
      </div>

      <el-table :data="tableRows" size="small" border stripe>
        <el-table-column prop="ts_code" label="代码" width="102" fixed />
        <el-table-column prop="name" label="名称" width="94" fixed />
        <el-table-column prop="industry" label="行业" width="92" />
        <el-table-column prop="trade_date" label="估值日" width="98" />
        <el-table-column prop="report_period" label="报告期" width="98" />
        <el-table-column label="总市值(亿)" width="96" align="right">
          <template #default="{ row }">{{ mark(row, 'total_mv_yi', fmt(row.total_mv_yi)) }}</template>
        </el-table-column>
        <el-table-column label="PE(TTM)" width="88" align="right">
          <template #default="{ row }">{{ mark(row, 'pe_ttm', fmt(row.pe_ttm)) }}</template>
        </el-table-column>
        <el-table-column label="PB" width="76" align="right">
          <template #default="{ row }">{{ mark(row, 'pb', fmt(row.pb)) }}</template>
        </el-table-column>
        <el-table-column label="股息率%" width="84" align="right">
          <template #default="{ row }">{{ mark(row, 'dv_ratio', fmt(row.dv_ratio)) }}</template>
        </el-table-column>
        <el-table-column label="ROE%" width="84" align="right">
          <template #default="{ row }">{{ mark(row, 'roe_waa', fmt(row.roe_waa)) }}</template>
        </el-table-column>
        <el-table-column label="毛利率%" width="84" align="right">
          <template #default="{ row }">{{ mark(row, 'grossprofit_margin', fmt(row.grossprofit_margin)) }}</template>
        </el-table-column>
        <el-table-column label="营收YoY%" width="92" align="right">
          <template #default="{ row }">{{ mark(row, 'or_yoy', fmtPct(row.or_yoy)) }}</template>
        </el-table-column>
        <el-table-column label="净利YoY%" width="92" align="right">
          <template #default="{ row }">{{ mark(row, 'netprofit_yoy', fmtPct(row.netprofit_yoy)) }}</template>
        </el-table-column>
        <el-table-column label="负债率%" width="84" align="right">
          <template #default="{ row }">{{ fmt(row.debt_to_assets) }}</template>
        </el-table-column>
        <el-table-column label="含金量" width="78" align="right">
          <template #default="{ row }">{{ row.cash_to_profit != null ? `${row.cash_to_profit}x` : '—' }}</template>
        </el-table-column>
        <el-table-column label="20D涨跌" width="90" align="right">
          <template #default="{ row }">{{ mark(row, 'pct_20d', fmtPct(row.pct_20d)) }}</template>
        </el-table-column>
      </el-table>

      <div v-if="result.data_gaps.length" class="text-[12px] text-amber-700 space-y-0.5">
        <div v-for="(g, i) in result.data_gaps" :key="i">• {{ g }}</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import request from '@/utils/http'
import {
  compareStocks,
  fetchStockPeers,
  type StockComparisonResult,
} from '@/api/analysis'

const codes = ref<string[]>(['600519.SH', '000858.SZ'])
const addInput = ref('')
const periodFilter = ref('')
const loading = ref(false)
const loadingPeers = ref(false)
const result = ref<StockComparisonResult | null>(null)

const tableRows = computed(() => {
  if (!result.value) return []
  const stats = result.value.summary_stats || {}
  const meanRow: Record<string, any> = {
    ts_code: '组内均值',
    name: '—',
    industry: '—',
    trade_date: '—',
    report_period: '—',
    isSummary: true,
    ...Object.fromEntries(Object.entries(stats).map(([k, v]) => [k, v.mean])),
  }
  const medianRow: Record<string, any> = {
    ts_code: '组内中位',
    name: '—',
    industry: '—',
    trade_date: '—',
    report_period: '—',
    isSummary: true,
    ...Object.fromEntries(Object.entries(stats).map(([k, v]) => [k, v.median])),
  }
  return [...result.value.rows, meanRow, medianRow]
})

function searchStock(query: string, cb: (items: any[]) => void) {
  if (!query) { cb([]); return }
  request.get<any[]>({ url: '/api/v1/market/stock/search', params: { q: query, limit: 10 }, showErrorMessage: false })
    .then((res) => cb(Array.isArray(res) ? res.map((x) => ({ ...x, value: x.ts_code })) : []))
    .catch(() => cb([]))
}

function onAddStock(item: any) {
  const c = item.ts_code
  if (codes.value.length >= 8) {
    ElMessage.warning('最多同时对比 8 只股票')
    return
  }
  if (!codes.value.includes(c)) codes.value.push(c)
  addInput.value = ''
}

function removeCode(c: string) {
  codes.value = codes.value.filter((x) => x !== c)
}

async function runCompare() {
  if (codes.value.length < 2) return
  loading.value = true
  try {
    result.value = await compareStocks(codes.value, periodFilter.value.trim() || undefined)
  } finally {
    loading.value = false
  }
}

async function fillPeers(seedCode: string) {
  loadingPeers.value = true
  try {
    const res = await fetchStockPeers(seedCode, 5)
    const next = [seedCode]
    for (const p of res.peers || []) {
      if (!next.includes(p.ts_code) && next.length < 6) next.push(p.ts_code)
    }
    codes.value = next
    if (codes.value.length >= 2) await runCompare()
    else ElMessage.info('未找到足够的同行业候选，请手动添加对比标的')
  } finally {
    loadingPeers.value = false
  }
}

defineExpose({
  loadWithPeers(seedCode: string) {
    fillPeers(seedCode)
  },
})

function mark(row: any, field: string, text: string) {
  if (!row.isSummary && result.value?.highlights?.[field] === row.ts_code) {
    return `★ ${text}`
  }
  return text
}

const fmt = (v: number | null | undefined) => (v == null ? '—' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 }))
const fmtPct = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${Number(v).toFixed(2)}%`)
</script>
