<template>
  <div class="space-y-4">
    <!-- 顶部栏 + 股票搜索结果卡片区 -->
    <div class="art-card-sm !px-5 !py-4 flex flex-wrap items-center gap-3">
      <el-autocomplete
        v-model="queryCode"
        :fetch-suggestions="searchStock"
        placeholder="输入代码 / 名称，如 600519 或 平安银行"
        style="width: 280px"
        :trigger-on-focus="false"
        clearable
        @select="onSelect"
        @keyup.enter="load"
      >
        <template #default="{ item }">
          <div class="flex items-center gap-2 py-0.5">
            <span class="font-semibold text-[13px] min-w-[88px] text-primary">{{ item.ts_code }}</span>
            <span class="flex-1 text-[13px]">{{ item.name }}</span>
          </div>
        </template>
      </el-autocomplete>
      <el-input
        v-model="periodFilter"
        placeholder="截止报告期 YYYYMMDD（可空）"
        clearable
        style="width: 245px"
        @keyup.enter="load"
      />
      <el-button type="primary" :loading="loading" @click="load">生成一页纸</el-button>
      <el-button
        v-if="sheet"
        plain
        @click="$emit('compareWithPeers', sheet.profile.ts_code)"
      >
        带入同业横向对比 →
      </el-button>
      <el-button
        v-if="sheet"
        link
        type="primary"
        style="margin-left: auto"
        @click="router.push({ path: '/analysis/stock', query: { ts_code: sheet.profile.ts_code, stock_name: sheet.profile.name } })"
      >
        发起深度 AI 分析 →
      </el-button>
    </div>

    <el-empty v-if="!loading && !sheet" description="选择一只股票查看公司一页纸与财务健康诊断" />

    <template v-else-if="sheet">
      <!-- 档案 & 数据质量摘要 -->
      <div class="art-card-sm !px-5 !py-4 space-y-3">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-[18px] font-bold text-g-900">{{ sheet.profile.name }}</span>
          <el-tag size="small" type="primary" effect="plain">{{ sheet.profile.ts_code }}</el-tag>
          <el-tag v-if="sheet.profile.industry" size="small" effect="plain">{{ sheet.profile.industry }}</el-tag>
          <el-tag size="small" type="info" effect="plain">{{ sheet.profile.board }} ±{{ sheet.profile.limit_pct }}%</el-tag>
          <span v-if="sheet.profile.area" class="text-[12px] text-g-500">地域：{{ sheet.profile.area }}</span>
          <span v-if="sheet.profile.list_date" class="text-[12px] text-g-500">上市：{{ sheet.profile.list_date }}</span>
          <el-tag
            class="ml-auto"
            size="small"
            :type="sheet.quality.overall_status === 'ok' ? 'success' : sheet.quality.overall_status === 'blocked' ? 'danger' : 'warning'"
          >
            数据质量：{{ sheet.quality.overall_status === 'ok' ? '完整就绪' : sheet.quality.overall_status === 'blocked' ? '部分缺失阻断' : '存在滞后/缺口' }}
          </el-tag>
        </div>

        <!-- 行情与估值核心条 -->
        <div class="grid gap-3" style="grid-template-columns: repeat(auto-fit, minmax(145px, 1fr))">
          <div class="kpi-box">
            <div class="kpi-label">最新收盘 ({{ sheet.valuation.trade_date || '—' }})</div>
            <div class="kpi-val">{{ fmt(sheet.valuation.close) }}</div>
            <div class="kpi-sub" :class="pctClass(sheet.valuation.pct_chg)">当日 {{ fmtPct(sheet.valuation.pct_chg) }}</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">总市值 / 流通市值</div>
            <div class="kpi-val">{{ fmtYi(sheet.valuation.total_mv_yi) }}</div>
            <div class="kpi-sub">流通 {{ fmtYi(sheet.valuation.circ_mv_yi) }}</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">PE(TTM) / 3Y分位</div>
            <div class="kpi-val">{{ fmt(sheet.valuation.pe_ttm) }}</div>
            <div class="kpi-sub">分位 {{ sheet.valuation.pe_ttm_percentile != null ? `${sheet.valuation.pe_ttm_percentile}%` : '—' }}</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">PB / 3Y分位</div>
            <div class="kpi-val">{{ fmt(sheet.valuation.pb) }}</div>
            <div class="kpi-sub">分位 {{ sheet.valuation.pb_percentile != null ? `${sheet.valuation.pb_percentile}%` : '—' }}</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">股息率 / 换手率</div>
            <div class="kpi-val">{{ fmtPct(sheet.valuation.dv_ratio, false) }}</div>
            <div class="kpi-sub">换手 {{ fmtPct(sheet.valuation.turnover_rate, false) }}</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">区间动量 (20D / 60D)</div>
            <div class="kpi-val" :class="pctClass(sheet.valuation.pct_20d)">{{ fmtPct(sheet.valuation.pct_20d) }}</div>
            <div class="kpi-sub">60D {{ fmtPct(sheet.valuation.pct_60d) }}</div>
          </div>
        </div>
      </div>

      <!-- 财务健康诊断标签 -->
      <div class="art-card-sm !px-5 !py-4 space-y-2.5">
        <div class="flex items-center justify-between flex-wrap gap-2">
          <span class="text-[14px] font-semibold text-g-800">财务健康诊断</span>
          <span class="text-[11px] text-g-400">
            最新报告期：{{ sheet.financial_latest?.end_date || '—' }}
            （公告日：{{ sheet.financial_latest?.ann_date || '—' }}）｜{{ sheet.financial_source }}
          </span>
        </div>
        <div v-if="sheet.diagnosis.length" class="grid gap-2" style="grid-template-columns: repeat(auto-fit, minmax(240px, 1fr))">
          <div v-for="(d, i) in sheet.diagnosis" :key="i" class="diag-card" :class="'diag-' + d.level">
            <div class="text-[12px] font-semibold">{{ d.title }}</div>
            <div class="text-[12px] text-g-600 mt-0.5 leading-snug">{{ d.detail }}</div>
          </div>
        </div>
        <div v-else class="text-[12px] text-g-400">当前财务快照不足，暂未触发规则化健康结论。</div>
      </div>

      <!-- 多期财务快照表 -->
      <div class="art-card-sm !px-5 !py-4 space-y-2">
        <div class="text-[14px] font-semibold text-g-800">多期核心财务快照（单位：亿元 / %）</div>
        <el-table :data="sheet.financial_periods" size="small" border stripe>
          <el-table-column prop="end_date" label="报告期" width="102" fixed />
          <el-table-column prop="ann_date" label="公告日" width="102" />
          <el-table-column label="营收(亿)" width="90" align="right">
            <template #default="{ row }">{{ fmt(row.revenue_yi) }}</template>
          </el-table-column>
          <el-table-column label="归母净利(亿)" width="102" align="right">
            <template #default="{ row }">{{ fmt(row.n_income_attr_p_yi) }}</template>
          </el-table-column>
          <el-table-column label="ROE%" width="76" align="right">
            <template #default="{ row }">{{ fmt(row.roe_waa) }}</template>
          </el-table-column>
          <el-table-column label="毛利率%" width="80" align="right">
            <template #default="{ row }">{{ fmt(row.grossprofit_margin) }}</template>
          </el-table-column>
          <el-table-column label="净利率%" width="80" align="right">
            <template #default="{ row }">{{ fmt(row.netprofit_margin) }}</template>
          </el-table-column>
          <el-table-column label="营收YoY%" width="86" align="right">
            <template #default="{ row }">{{ fmtPct(row.or_yoy) }}</template>
          </el-table-column>
          <el-table-column label="净利YoY%" width="86" align="right">
            <template #default="{ row }">{{ fmtPct(row.netprofit_yoy) }}</template>
          </el-table-column>
          <el-table-column label="负债率%" width="80" align="right">
            <template #default="{ row }">{{ fmt(row.debt_to_assets) }}</template>
          </el-table-column>
          <el-table-column label="经营现金流(亿)" width="108" align="right">
            <template #default="{ row }">{{ fmt(row.ocf_yi) }}</template>
          </el-table-column>
          <el-table-column label="净利含金量" width="90" align="right">
            <template #default="{ row }">{{ row.cash_to_profit != null ? `${row.cash_to_profit}x` : '—' }}</template>
          </el-table-column>
        </el-table>
      </div>

      <!-- 风险线索 & 机构重仓 & 数据缺口 -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div class="art-card-sm !px-5 !py-4 space-y-2">
          <div class="text-[14px] font-semibold text-g-800">近期风险与催化线索（180日）</div>
          <div class="text-[12px] text-g-600 space-y-1.5">
            <div><b>股东增减持：</b>{{ sheet.events.holder_trades.length ? `${sheet.events.holder_trades.length} 条记录（最近 ${sheet.events.holder_trades[0].ann_date} ${fmtInDe(sheet.events.holder_trades[0].in_de)}）` : '近180日无记录' }}</div>
            <div><b>限售解禁：</b>{{ sheet.events.share_floats.length ? `${sheet.events.share_floats.length} 条（最近 ${sheet.events.share_floats[0].float_date} 占比 ${sheet.events.share_floats[0].float_ratio ?? '—'}%）` : '近180日无记录' }}</div>
            <div><b>最新业绩预告：</b>{{ sheet.events.forecasts.length ? `${sheet.events.forecasts[0].end_date} ${sheet.events.forecasts[0].type || ''} (${sheet.events.forecasts[0].p_change_min ?? '—'}%~${sheet.events.forecasts[0].p_change_max ?? '—'}%)` : '暂无' }}</div>
            <div v-if="sheet.events.top_holders.length">
              <b>前五大流通股东（{{ sheet.events.institution_period }}）：</b>
              <div class="mt-1 space-y-0.5 text-[11px] text-g-500">
                <div v-for="(h, i) in sheet.events.top_holders" :key="i">
                  • {{ h.holder_name }}（{{ h.hold_ratio ?? '—' }}%）
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="art-card-sm !px-5 !py-4 space-y-2">
          <div class="text-[14px] font-semibold text-g-800">数据缺口与严谨性提示</div>
          <div v-if="sheet.data_gaps.length" class="space-y-1 text-[12px] text-amber-700">
            <div v-for="(g, i) in sheet.data_gaps" :key="i">• {{ g }}</div>
          </div>
          <div v-else class="text-[12px] text-emerald-600">✓ 行情、估值、财报及现金流关键快照均齐全。</div>
        </div>
      </div>

      <!-- 巨潮资讯近期公司公告 -->
      <div class="art-card-sm !px-5 !py-4 space-y-2.5">
        <div class="flex items-center justify-between flex-wrap gap-2">
          <span class="text-[14px] font-semibold text-g-800">巨潮资讯公司公告（近 90 日）</span>
          <el-button size="small" plain :loading="noticesLoading" @click="loadNotices(true)">
            加载含 PDF 正文摘要
          </el-button>
        </div>
        <div v-if="noticesLoading && !notices.length" class="text-[12px] text-g-400">正在检索巨潮公告…</div>
        <div v-else-if="notices.length" class="space-y-2">
          <div v-for="(n, idx) in notices" :key="idx" class="rounded-md bg-g-50/70 px-3 py-2 text-[12px]">
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2 min-w-0">
                <span class="text-g-400 shrink-0">{{ n.ann_date }}</span>
                <el-tag v-if="n.category" size="small" effect="plain" type="info">{{ n.category }}</el-tag>
                <span class="font-medium text-g-800 truncate" :title="n.title">{{ n.title }}</span>
              </div>
              <a :href="n.pdf_url" target="_blank" rel="noopener noreferrer" class="text-primary shrink-0 hover:underline">
                PDF 原文 ↗
              </a>
            </div>
            <div v-if="n.excerpt" class="mt-1 text-[11px] text-g-600 leading-relaxed">{{ n.excerpt }}</div>
          </div>
        </div>
        <div v-else class="text-[12px] text-g-400">近 90 日暂无检索到公开公告，或网络暂不可达。</div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import request from '@/utils/http'
import { fetchCninfoNotices, fetchStockTearSheet, type CninfoNoticeItem, type StockTearSheetResult } from '@/api/analysis'

const props = defineProps<{ initialCode?: string }>()
defineEmits<{ (e: 'compareWithPeers', tsCode: string): void }>()

const router = useRouter()
const queryCode = ref(props.initialCode || '600519.SH')
const periodFilter = ref('')
const loading = ref(false)
const sheet = ref<StockTearSheetResult | null>(null)
const notices = ref<CninfoNoticeItem[]>([])
const noticesLoading = ref(false)

function searchStock(query: string, cb: (items: any[]) => void) {
  if (!query) { cb([]); return }
  request.get<any[]>({ url: '/api/v1/market/stock/search', params: { q: query, limit: 10 }, showErrorMessage: false })
    .then((res) => cb(Array.isArray(res) ? res.map((x) => ({ ...x, value: x.ts_code })) : []))
    .catch(() => cb([]))
}

function onSelect(item: any) {
  queryCode.value = item.ts_code
  load()
}

async function loadNotices(withExcerpt = false) {
  const code = sheet.value?.profile.ts_code || queryCode.value.trim()
  if (!code) return
  noticesLoading.value = true
  try {
    const res = await fetchCninfoNotices(code, withExcerpt)
    notices.value = res?.items ?? []
  } catch {
    notices.value = []
  } finally {
    noticesLoading.value = false
  }
}

async function load() {
  const code = queryCode.value.trim()
  if (!code) { ElMessage.warning('请先输入股票代码'); return }
  loading.value = true
  notices.value = []
  try {
    sheet.value = await fetchStockTearSheet(code, periodFilter.value.trim() || undefined)
    loadNotices(false)
  } catch {
    sheet.value = null
  } finally {
    loading.value = false
  }
}

watch(() => props.initialCode, (v) => {
  if (v) {
    queryCode.value = v
    load()
  }
}, { immediate: true })

const fmt = (v: number | null | undefined) => (v == null ? '—' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 }))
const fmtYi = (v: number | null | undefined) => (v == null ? '—' : `${fmt(v)} 亿`)
const fmtPct = (v: number | null | undefined, signed = true) =>
  v == null ? '—' : `${signed && v > 0 ? '+' : ''}${Number(v).toFixed(2)}%`
const fmtInDe = (v: string | null | undefined) => (v === 'IN' ? '增持' : v === 'DE' ? '减持' : v || '—')
const pctClass = (v: number | null | undefined) => (v == null ? '' : v >= 0 ? 'text-red-500' : 'text-emerald-600')
</script>

<style scoped>
.kpi-box {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
}
.kpi-label { font-size: 11px; color: var(--el-text-color-secondary); }
.kpi-val { font-size: 17px; font-weight: 700; margin-top: 2px; }
.kpi-sub { font-size: 11px; color: var(--el-text-color-secondary); margin-top: 2px; }
.diag-card {
  padding: 10px 12px;
  border-radius: 8px;
  border-left: 3px solid var(--el-border-color);
  background: var(--el-fill-color-lighter);
}
.diag-good { border-left-color: var(--el-color-success); }
.diag-warn { border-left-color: var(--el-color-warning); }
.diag-risk { border-left-color: var(--el-color-danger); }
</style>
