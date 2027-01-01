<template>
  <div class="sc-page">

    <!-- ── 顶部筛选工作台 ─────────────────────────────────────── -->
    <div class="sc-filter-card art-card">
      <!-- 第一行：核心过滤条 + 操作按钮 -->
      <div class="sc-toolbar">
        <div class="sc-toolbar-inputs">
          <el-input
            v-model="fs.keyword"
            placeholder="股票代码 / 名称"
            clearable
            class="sc-w-kw"
            @keyup.enter="runScreener(true)"
          >
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>

          <el-date-picker
            v-model="fs.trade_date"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="交易日期（最新）"
            class="sc-w-date"
          />

          <el-select v-model="fs.market" placeholder="全部板块" clearable class="sc-w-mkt">
            <el-option label="主板"   value="主板" />
            <el-option label="创业板" value="创业板" />
            <el-option label="科创板" value="科创板" />
            <el-option label="北交所" value="北交所" />
          </el-select>

          <el-select
            v-model="fs.industry"
            placeholder="全部行业"
            clearable
            filterable
            class="sc-w-ind"
          >
            <el-option v-for="ind in industryList" :key="ind" :label="ind" :value="ind" />
          </el-select>

          <el-select v-model="fs.mv_range" placeholder="市值范围" clearable class="sc-w-mv">
            <el-option label="小盘股（<50亿）"    value="small" />
            <el-option label="中小盘（50-200亿）"  value="mid_small" />
            <el-option label="中盘股（200-500亿）" value="mid" />
            <el-option label="大盘股（>500亿）"    value="large" />
          </el-select>
        </div>

        <div class="sc-toolbar-actions">
          <el-button
            plain
            :type="advancedOpen || activeConditions.length ? 'primary' : 'default'"
            @click="advancedOpen = !advancedOpen"
          >
            指标条件
            <span v-if="activeConditions.length" class="sc-badge-cnt">{{ activeConditions.length }}</span>
            <el-icon class="ml-1"><ArrowUp v-if="advancedOpen" /><ArrowDown v-else /></el-icon>
          </el-button>
          <el-button plain @click="resetFilters">重置</el-button>
          <el-button type="primary" :loading="loading" :icon="Search" @click="runScreener(true)">
            开始筛选
          </el-button>
        </div>
      </div>

      <!-- 第二行：快速预设 & 自定义信号（横向胶囊条） -->
      <div class="sc-chips-strip">
        <div class="sc-chips-group">
          <span class="sc-chips-label">快速预设</span>
          <div class="sc-preset-tags">
            <el-check-tag
              v-for="p in PRESETS"
              :key="p.value"
              :checked="fs.presets.includes(p.value)"
              @change="togglePreset(p.value)"
            >{{ p.label }}</el-check-tag>
          </div>
        </div>

        <div v-if="customSignals.length" class="sc-chips-group">
          <span class="sc-chips-label">自定义信号</span>
          <div class="sc-preset-tags">
            <el-check-tag
              v-for="cs in customSignals"
              :key="cs.id"
              :checked="fs.custom_signal_ids.includes(cs.id)"
              @change="toggleCustomSignal(cs.id)"
            >{{ cs.name }}</el-check-tag>
          </div>
        </div>
      </div>

      <!-- 已选高级条件摘要（折叠时也能清晰看到并可单独删除） -->
      <div v-if="activeConditions.length" class="sc-active-strip">
        <span class="sc-chips-label">已设条件</span>
        <div class="sc-active-tags">
          <el-tag
            v-for="item in activeConditions"
            :key="item.key"
            size="small"
            closable
            type="primary"
            effect="light"
            @close="clearCondition(item.metric, item.index)"
          >
            {{ item.text }}
          </el-tag>
        </div>
      </div>

      <!-- 第三行（可折叠）：三栏宽排自定义指标条件 -->
      <div v-if="advancedOpen" class="sc-adv-panel">
        <div v-for="(group, gi) in filterGroups" :key="gi" class="sc-adv-col">
          <div class="sc-adv-col-hd">
            <span>{{ group.emoji }}</span>
            <span>{{ group.title }}</span>
          </div>
          <div class="sc-adv-col-bd">
            <div v-for="(metric, mi) in group.metrics" :key="mi" class="sc-adv-metric">
              <div
                v-for="(cond, ci) in metric.conditions"
                :key="ci"
                class="sc-adv-row"
              >
                <span class="sc-adv-label" :title="metric.label">
                  {{ ci === 0 ? metric.label : '' }}
                </span>
                <el-select v-model="cond.op" placeholder="符号" class="sc-op-select" clearable>
                  <el-option v-for="op in OP_OPTIONS" :key="op.value" :label="op.label" :value="op.value" />
                </el-select>
                <el-input-number
                  v-model="cond.value"
                  :controls="false"
                  placeholder="数值"
                  class="sc-val-input"
                  @keyup.enter="runScreener(true)"
                />
                <el-button
                  v-if="ci === metric.conditions.length - 1"
                  class="sc-cond-btn"
                  title="追加同指标条件"
                  @click="addCondition(metric)"
                >+</el-button>
                <el-button
                  v-else
                  class="sc-cond-btn sc-cond-btn--rem"
                  title="删除该条件"
                  @click="removeCondition(metric, ci)"
                >×</el-button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- ── 全宽结果表格区 ─────────────────────────────────────── -->
    <div ref="resultCardRef" class="sc-result-card art-card">
      <div class="sc-result-header">
        <div style="display:flex;align-items:center;gap:10px">
          <span class="sc-result-title">筛选结果</span>
          <el-button
            v-if="tableData.length"
            size="small"
            plain
            :loading="minuteLoading"
            @click="checkIntradayVwap"
          >分时均线校验</el-button>
        </div>
        <span class="sc-result-meta">
          共 <b>{{ total }}</b> 只股票，查询耗时 {{ elapsed }}ms
        </span>
      </div>

      <el-alert
        v-if="fs.presets.includes('tail_breakout')"
        type="warning"
        :closable="false"
        show-icon
        style="margin: 10px 16px 0"
        title="尾盘一夜持股执行纪律（14:30 后筛选）：涨幅 3%–5% · 量比 >1 · 换手 5%–10% · 流通市值 50–200 亿；请结合「分时均线校验」确认股价站稳均线上方且台阶式放量，次日开盘 30 分钟内无论盈亏纪律离场。"
      />
      <el-alert
        v-else-if="fs.presets.includes('canslim_momentum')"
        type="info"
        :closable="false"
        show-icon
        style="margin: 10px 16px 0"
        title="CAN SLIM 动量预设：筛选最新报告期扣非/净利同比 ≥25%、当日涨幅 ≥2%、量比 ≥1.2 且市盈率为正的 A 股强势成长标的。"
      />

      <el-table
        :data="tableData"
        v-loading="loading"
        style="width:100%"
        row-class-name="sc-row"
        highlight-current-row
        @row-click="openDetail"
        @sort-change="handleSortChange"
      >
        <el-table-column prop="ts_code" label="股票代码" width="114">
          <template #default="{ row }">
            <el-link
              type="primary"
              :underline="false"
              @click.stop="router.push({ name: 'StockDetail', params: { ts_code: row.ts_code } })"
            >{{ row.ts_code }}</el-link>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="股票名称" min-width="102" show-overflow-tooltip />
        <el-table-column v-if="Object.keys(minuteStatusMap).length" label="分时均线" width="104" align="center">
          <template #default="{ row }">
            <el-tag
              v-if="minuteStatusMap[row.ts_code]"
              size="small"
              :type="minuteStatusMap[row.ts_code].above ? 'danger' : 'info'"
              effect="plain"
              :title="`最新 ${minuteStatusMap[row.ts_code].last.toFixed(2)} / 分时均 ${minuteStatusMap[row.ts_code].avg.toFixed(2)}`"
            >{{ minuteStatusMap[row.ts_code].above ? '站稳分时均' : '弱于分时均' }}</el-tag>
            <span v-else class="text-g-400">—</span>
          </template>
        </el-table-column>
        <el-table-column prop="industry" label="行业" min-width="84" show-overflow-tooltip />
        <el-table-column prop="market" label="板块" min-width="70" show-overflow-tooltip />
        <el-table-column prop="close" label="收盘价" min-width="84" align="right" sortable="custom">
          <template #default="{ row }">{{ fmtN(row.close) }}</template>
        </el-table-column>
        <el-table-column prop="pe_ttm" label="PE(TTM)" min-width="94" align="right" sortable="custom">
          <template #default="{ row }">{{ fmtN(row.pe_ttm) }}</template>
        </el-table-column>
        <el-table-column prop="pb" label="PB" min-width="70" align="right" sortable="custom">
          <template #default="{ row }">{{ fmtN(row.pb) }}</template>
        </el-table-column>
        <el-table-column prop="vol" label="成交量(手)" min-width="106" align="right" sortable="custom">
          <template #default="{ row }">{{ row.vol != null ? Math.round(row.vol).toLocaleString() : '—' }}</template>
        </el-table-column>
        <el-table-column prop="volume_ratio" label="量比" min-width="74" align="right" sortable="custom">
          <template #default="{ row }">{{ fmtN(row.volume_ratio) }}</template>
        </el-table-column>
        <el-table-column prop="turnover_rate" label="换手率(%)" min-width="104" align="right" sortable="custom">
          <template #default="{ row }">{{ fmtN(row.turnover_rate) }}</template>
        </el-table-column>
        <el-table-column prop="pct_chg" label="涨跌幅(%)" min-width="104" align="right" sortable="custom">
          <template #default="{ row }">
            <span class="pct-badge" :class="pctCls(row.pct_chg)">
              {{ fmtPct(row.pct_chg) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="total_mv" label="总市值(亿)" min-width="108" align="right" sortable="custom">
          <template #default="{ row }">{{ fmtMv(row.total_mv) }}</template>
        </el-table-column>
        <el-table-column prop="circ_mv" label="流通市值(亿)" min-width="114" align="right" sortable="custom">
          <template #default="{ row }">{{ fmtMv(row.circ_mv) }}</template>
        </el-table-column>
      </el-table>

      <div class="sc-pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @size-change="runScreener()"
          @current-change="runScreener()"
        />
      </div>
    </div>

    <!-- ── 详情抽屉 ─────────────────────────────────────────── -->
    <el-drawer
      v-model="drawerOpen"
      direction="rtl"
      size="480px"
      :with-header="false"
      class="sc-detail-drawer"
    >
      <div v-if="detailLoading" class="sc-detail-loading">
        <el-skeleton :rows="12" animated />
      </div>

      <template v-else-if="detail">
        <div class="scd-head">
          <div>
            <div class="scd-name">{{ detail.name }}</div>
            <div class="scd-meta">{{ detail.ts_code }}  ·  {{ detail.industry }}  ·  {{ detail.area }}</div>
          </div>
          <div style="display:flex;flex-direction:column;align-items:flex-end;gap:8px">
            <el-button size="small" type="primary" plain
              @click="router.push(`/quant/stock/${detail.ts_code}`)">查看K线图</el-button>
            <div class="scd-price-block">
              <div class="scd-price" :class="pctCls(detail.pct_chg)">{{ fmtN(detail.close) }}</div>
              <div class="scd-chg" :class="pctCls(detail.pct_chg)">
                {{ detail.change != null ? (detail.change >= 0 ? '+' : '') + detail.change.toFixed(2) : '—' }}
                &nbsp;
                {{ detail.pct_chg != null ? (detail.pct_chg >= 0 ? '+' : '') + detail.pct_chg.toFixed(2) + '%' : '—' }}
              </div>
            </div>
          </div>
        </div>
        <div class="scd-grid">
          <div v-for="item in detailRows" :key="item.label" class="scd-cell">
            <span class="scd-cell-label">{{ item.label }}</span>
            <span class="scd-cell-value" :class="item.cls">{{ item.value }}</span>
          </div>
        </div>
      </template>
    </el-drawer>

  </div>
</template>

<script setup lang="ts">
  import { ref, reactive, computed, onMounted } from 'vue'
  import { useRouter } from 'vue-router'
  import { Search, ArrowUp, ArrowDown } from '@element-plus/icons-vue'
  import {
    fetchCustomSignals,
    fetchScreenerResult,
    fetchStockDetail,
    fetchIndustryList,
    type CustomSignal,
    type ScreenerResultItem,
    type StockDetail,
  } from '@/api/quant'
  import request from '@/utils/http'

  const router = useRouter()

  defineOptions({ name: 'Screener' })

  const advancedOpen = ref(false)

  // ── 行业列表 & 自定义信号 ─────────────────────────────────
  const industryList = ref<string[]>([])
  const customSignals = ref<CustomSignal[]>([])
  onMounted(async () => {
    try {
      industryList.value = (await fetchIndustryList()) as unknown as string[]
    } catch { /* ignore */ }
    try {
      const list = await fetchCustomSignals(true)
      customSignals.value = Array.isArray(list) ? list : []
    } catch { /* ignore */ }
    runScreener()
  })

  // ── 快速预设 ──────────────────────────────────────────────
  const PRESETS = [
    { label: '低估值',       value: 'low_pe' },
    { label: '高换手',       value: 'high_turnover' },
    { label: '资金净入',     value: 'money_inflow' },
    { label: '成长股',       value: 'growth' },
    { label: '尾盘一夜持股', value: 'tail_breakout' },
    { label: 'CAN SLIM动量', value: 'canslim_momentum' },
  ]

  // ── 自定义筛选分组（市值统一以「亿」输入，提交时换算万元） ──
  const OP_OPTIONS = [
    { label: '<',  value: 'lt'  },
    { label: '>',  value: 'gt'  },
    { label: '<=', value: 'lte' },
    { label: '>=', value: 'gte' },
    { label: '=',  value: 'eq'  },
  ]

  const OP_SYMBOL: Record<string, string> = {
    lt: '<', gt: '>', lte: '≤', gte: '≥', eq: '=',
  }

  interface ConditionItem { op: string; value: number | null }
  interface MetricItem    { label: string; field: string; multiplier?: number; conditions: ConditionItem[] }
  interface GroupItem     { title: string; emoji: string; metrics: MetricItem[] }

  const filterGroups = reactive<GroupItem[]>([
    {
      title: '估值与市值', emoji: '💰',
      metrics: [
        { label: 'PE(TTM)',     field: 'pe_ttm',   conditions: [{ op: '', value: null }] },
        { label: 'PB',          field: 'pb',       conditions: [{ op: '', value: null }] },
        { label: '总市值(亿)',   field: 'total_mv', multiplier: 10000, conditions: [{ op: '', value: null }] },
        { label: '流通市值(亿)', field: 'circ_mv',  multiplier: 10000, conditions: [{ op: '', value: null }] },
      ]
    },
    {
      title: '价格与涨跌幅', emoji: '📈',
      metrics: [
        { label: '收盘价(元)', field: 'close',   conditions: [{ op: '', value: null }] },
        { label: '涨跌幅(%)', field: 'pct_chg', conditions: [{ op: '', value: null }] },
      ]
    },
    {
      title: '成交与流动性', emoji: '📊',
      metrics: [
        { label: '换手率(%)',    field: 'turnover_rate', conditions: [{ op: '', value: null }] },
        { label: '量比',         field: 'volume_ratio',  conditions: [{ op: '', value: null }] },
        { label: '成交量(手)',   field: 'vol',           conditions: [{ op: '', value: null }] },
        { label: '成交额(千元)', field: 'amount',        conditions: [{ op: '', value: null }] },
      ]
    },
  ])

  function addCondition(metric: MetricItem) {
    metric.conditions.push({ op: '', value: null })
  }

  function removeCondition(metric: MetricItem, idx: number) {
    metric.conditions.splice(idx, 1)
  }

  function clearCondition(metric: MetricItem, idx: number) {
    if (metric.conditions.length > 1) {
      metric.conditions.splice(idx, 1)
    } else {
      metric.conditions[0].op = ''
      metric.conditions[0].value = null
    }
    page.value = 1
    runScreener()
  }

  const activeConditions = computed(() => {
    const list: { key: string; text: string; metric: MetricItem; index: number }[] = []
    for (const group of filterGroups) {
      for (const metric of group.metrics) {
        metric.conditions.forEach((cond, idx) => {
          if (cond.op && cond.value !== null) {
            list.push({
              key: `${metric.field}_${idx}`,
              text: `${metric.label} ${OP_SYMBOL[cond.op] || cond.op} ${cond.value}`,
              metric,
              index: idx,
            })
          }
        })
      }
    }
    return list
  })

  // ── 筛选状态 ──────────────────────────────────────────────
  const fs = reactive({
    trade_date: '',
    keyword:    '',
    market:     '',
    industry:   '',
    mv_range:   '',
    presets:    [] as string[],
    custom_signal_ids: [] as number[],
  })

  function togglePreset(val: string) {
    const i = fs.presets.indexOf(val)
    if (i >= 0) fs.presets.splice(i, 1)
    else fs.presets.push(val)
    page.value = 1
    runScreener()
  }

  function toggleCustomSignal(id: number) {
    const i = fs.custom_signal_ids.indexOf(id)
    if (i >= 0) fs.custom_signal_ids.splice(i, 1)
    else fs.custom_signal_ids.push(id)
    page.value = 1
    runScreener()
  }

  function resetFilters() {
    Object.assign(fs, {
      trade_date: '', keyword: '', market: '', industry: '', mv_range: '',
      presets: [], custom_signal_ids: [],
    })
    for (const group of filterGroups) {
      for (const metric of group.metrics) {
        metric.conditions = [{ op: '', value: null }]
      }
    }
    page.value = 1
    runScreener()
  }

  // ── 筛选执行 ──────────────────────────────────────────────
  const loading   = ref(false)
  const resultCardRef = ref<HTMLElement | null>(null)
  const total     = ref(0)
  const elapsed   = ref(0)
  const page      = ref(1)
  const pageSize  = ref(20)
  const tableData = ref<ScreenerResultItem[]>([])
  const baseDate  = ref('')
  const sortBy    = ref('total_mv')
  const sortOrder = ref<'asc' | 'desc'>('desc')
  const minuteLoading = ref(false)
  const minuteStatusMap = ref<Record<string, { above: boolean; last: number; avg: number }>>({})

  function toTxCode(tsCode: string): string {
    const [sym, ex] = tsCode.split('.')
    if (!sym || !ex) return tsCode.toLowerCase()
    return `${ex.toLowerCase()}${sym}`
  }

  async function checkIntradayVwap() {
    if (!tableData.value.length) return
    minuteLoading.value = true
    try {
      const slice = tableData.value.slice(0, 30)
      const codeMap = new Map<string, string>()
      for (const r of slice) codeMap.set(toTxCode(r.ts_code), r.ts_code)
      const data = (await request.get({
        url: '/api/v1/market/batch-minute',
        params: { codes: [...codeMap.keys()].join(',') },
        showErrorMessage: false,
      })) as unknown as Record<string, { points?: { p: number }[] } | null>
      const next: Record<string, { above: boolean; last: number; avg: number }> = {}
      for (const [tx, tsCode] of codeMap.entries()) {
        const pts = data?.[tx]?.points || []
        const valid = pts.map((x) => Number(x.p)).filter((v) => Number.isFinite(v) && v > 0)
        if (valid.length >= 2) {
          const last = valid[valid.length - 1]
          const avg = valid.reduce((a, b) => a + b, 0) / valid.length
          next[tsCode] = { above: last >= avg, last, avg }
        }
      }
      minuteStatusMap.value = next
    } finally {
      minuteLoading.value = false
    }
  }

  function handleSortChange({ prop, order }: { prop: string; order: string | null }) {
    sortBy.value    = prop || 'total_mv'
    sortOrder.value = order === 'ascending' ? 'asc' : 'desc'
    page.value      = 1
    runScreener()
  }

  // 市值范围映射（万元）
  const MV_MAP: Record<string, { min?: number; max?: number }> = {
    small:     { max: 500000 },
    mid_small: { min: 500000,  max: 2000000 },
    mid:       { min: 2000000, max: 5000000 },
    large:     { min: 5000000 },
  }

  async function runScreener(scrollResult = false) {
    loading.value = true
    minuteStatusMap.value = {}
    const t0 = Date.now()
    try {
      const filters: import('@/api/quant').ScreenerFilter[] = []

      for (const group of filterGroups) {
        for (const metric of group.metrics) {
          const scale = metric.multiplier ?? 1
          for (const cond of metric.conditions) {
            if (cond.op && cond.value !== null) {
              filters.push({
                field: metric.field,
                op: cond.op as any,
                value: cond.value * scale,
              })
            }
          }
        }
      }

      const add = (field: string, op: 'gte' | 'lte', val: number | null) => {
        if (val !== null) filters.push({ field, op, value: val })
      }
      const mv = fs.mv_range ? MV_MAP[fs.mv_range] : null
      if (mv) {
        if (mv.min != null) add('total_mv', 'gte', mv.min)
        if (mv.max != null) add('total_mv', 'lte', mv.max)
      }

      const res = await fetchScreenerResult({
        trade_date:  fs.trade_date || undefined,
        keyword:     fs.keyword.trim() || undefined,
        presets:           fs.presets.length ? fs.presets : undefined,
        custom_signal_ids: fs.custom_signal_ids.length ? fs.custom_signal_ids : undefined,
        filters:           filters.length ? filters : undefined,
        page:        page.value,
        page_size:   pageSize.value,
        industry:    fs.industry || undefined,
        market:      fs.market   || undefined,
        sort_by:     sortBy.value,
        sort_order:  sortOrder.value,
      }) as any

      tableData.value = res.items ?? []
      total.value     = res.total ?? 0
      baseDate.value  = (tableData.value[0] as any)?.trade_date ?? ''
      elapsed.value   = Date.now() - t0
      if (scrollResult) {
        resultCardRef.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }
    } finally {
      loading.value = false
    }
  }

  // ── 详情抽屉 ──────────────────────────────────────────────
  const drawerOpen    = ref(false)
  const detailLoading = ref(false)
  const detail        = ref<StockDetail | null>(null)

  async function openDetail(row: ScreenerResultItem) {
    drawerOpen.value    = true
    detailLoading.value = true
    detail.value        = null
    try {
      detail.value = (await fetchStockDetail(row.ts_code)) as unknown as StockDetail
    } finally {
      detailLoading.value = false
    }
  }

  const detailRows = computed(() => {
    if (!detail.value) return []
    const d = detail.value
    const f = (v: number | null, dp = 2) => v != null ? v.toFixed(dp) : '—'
    return [
      { label: '涨停价',     value: f(d.limit_up),       cls: 'is-up'  },
      { label: '跌停价',     value: f(d.limit_down),     cls: 'is-down'},
      { label: '昨收',       value: f(d.pre_close),      cls: '' },
      { label: '振幅',       value: d.amplitude != null ? d.amplitude.toFixed(2) + '%' : '—', cls: '' },
      { label: '最高',       value: f(d.high),            cls: '' },
      { label: '最低',       value: f(d.low),             cls: '' },
      { label: '成交量(手)', value: d.vol != null ? d.vol.toLocaleString() : '—', cls: '' },
      { label: '换手率',     value: d.turnover_rate != null ? d.turnover_rate.toFixed(2) + '%' : '—', cls: '' },
      { label: '量比',       value: f(d.volume_ratio),   cls: '' },
      { label: '自由换手',   value: d.turnover_rate_f != null ? d.turnover_rate_f.toFixed(2) + '%' : '—', cls: '' },
      { label: '市盈(TTM)',  value: d.pe_ttm != null ? (d.pe_ttm > 0 ? f(d.pe_ttm) : '亏损') : '—', cls: '' },
      { label: '市净率',     value: f(d.pb),              cls: '' },
      { label: '市销(TTM)',  value: f(d.ps_ttm),         cls: '' },
      { label: '股息率(TTM)',value: d.dv_ttm != null ? d.dv_ttm.toFixed(2) + '%' : '—', cls: '' },
      { label: '总股本',     value: d.total_share != null ? d.total_share.toFixed(2) + '亿' : '—', cls: '' },
      { label: '流通股',     value: d.float_share  != null ? d.float_share.toFixed(2)  + '亿' : '—', cls: '' },
      { label: '总市值',     value: d.total_mv != null ? d.total_mv.toFixed(2) + '亿' : '—', cls: '' },
      { label: '流通市值',   value: d.circ_mv  != null ? d.circ_mv.toFixed(2)  + '亿' : '—', cls: '' },
    ]
  })

  const fmtN   = (v: number | null, dp = 2) => v != null ? v.toFixed(dp) : '—'
  const fmtMv  = (v: number | null) => v != null ? (v / 10000).toFixed(2) : '—'
  const fmtPct = (v: number | null) => {
    if (v == null) return '—'
    const clean = Math.abs(v) < 0.005 ? 0 : v
    return `${clean > 0 ? '+' : ''}${clean.toFixed(2)}%`
  }
  const pctCls = (v: number | null) => {
    if (v == null || Math.abs(v) < 0.005) return ''
    return v > 0 ? 'is-up' : 'is-down'
  }
</script>

<style scoped lang="scss">
/* ── 整体布局（上筛选 + 下全宽表） ──────────────────────────── */
.sc-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  box-sizing: border-box;
}

/* ── 顶部筛选工作台 ──────────────────────────────────────────── */
.sc-filter-card {
  padding: 0;
  overflow: hidden;
}

.sc-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.sc-toolbar-inputs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
}

.sc-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.sc-w-kw   { width: 175px; }
.sc-w-date { width: 155px; }
.sc-w-mkt  { width: 118px; }
.sc-w-ind  { width: 150px; }
.sc-w-mv   { width: 155px; }

.sc-badge-cnt {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  margin-left: 5px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--el-color-primary);
  color: #fff;
  font-size: 11px;
  line-height: 1;
}

/* ── 预设与信号条 ────────────────────────────────────────────── */
.sc-chips-strip,
.sc-active-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 20px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-blank);
}

.sc-active-strip {
  background: var(--el-fill-color-lighter);
}

.sc-chips-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.sc-chips-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.sc-preset-tags,
.sc-active-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.sc-preset-tags :deep(.el-check-tag) {
  border-radius: 16px;
  font-size: 12px;
  height: 26px;
  line-height: 24px;
  padding: 0 11px;
  border: 1px solid var(--el-border-color);
  background: transparent;
  color: var(--el-text-color-regular);
  font-weight: 400;
  transition: all 0.15s;

  &:hover {
    border-color: var(--el-color-primary);
    color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
  }

  &.is-checked {
    background: var(--el-color-primary);
    border-color: var(--el-color-primary);
    color: #fff;
    font-weight: 500;
  }
}

/* ── 三栏高级指标条件面板 ────────────────────────────────────── */
.sc-adv-panel {
  display: grid;
  grid-template-columns: repeat(3, minmax(260px, 1fr));
  gap: 12px;
  padding: 14px 16px;
  background: var(--el-fill-color-lighter);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

@media (max-width: 1120px) {
  .sc-adv-panel {
    grid-template-columns: repeat(2, minmax(240px, 1fr));
  }
}

@media (max-width: 720px) {
  .sc-adv-panel {
    grid-template-columns: 1fr;
  }
}

.sc-adv-col {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  overflow: hidden;
}

.sc-adv-col-hd {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-light);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.sc-adv-col-bd {
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sc-adv-metric {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.sc-adv-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.sc-adv-label {
  width: 92px;
  flex-shrink: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sc-op-select {
  width: 78px;
  flex-shrink: 0;
  :deep(.el-select__wrapper) { min-height: 30px; padding: 0 8px; }
}

.sc-val-input {
  flex: 1;
  min-width: 0;
  :deep(.el-input__wrapper) { min-height: 30px; padding: 0 8px; }
  :deep(.el-input__inner)   { font-size: 13px; text-align: left; }
}

.sc-cond-btn {
  width: 28px !important;
  height: 30px !important;
  min-height: 30px !important;
  padding: 0 !important;
  flex-shrink: 0;
  font-size: 15px;
  color: var(--el-text-color-secondary) !important;
  background: var(--el-fill-color-lighter) !important;
  border-color: var(--el-border-color-light) !important;

  &:hover {
    color: var(--el-color-primary) !important;
    border-color: var(--el-color-primary) !important;
    background: var(--el-color-primary-light-9) !important;
  }

  &--rem {
    color: var(--el-color-danger) !important;
    &:hover {
      border-color: var(--el-color-danger) !important;
      background: var(--el-color-danger-light-9) !important;
    }
  }
}

/* ── 结果卡片 ─────────────────────────────────────────────── */
.sc-result-card {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}
.sc-result-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-light);
}
.sc-result-title {
  font-size: 14px;
  font-weight: 600;
}
.sc-result-meta {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.sc-pagination {
  display: flex;
  justify-content: flex-end;
  padding: 14px 20px;
  border-top: 1px solid var(--el-border-color-light);
}

/* ── 表格行 & 全局 cell 防折行 ───────────────────────────── */
:deep(.sc-row td) {
  padding: 11px 6px;
  cursor: pointer;
}
:deep(.el-table__header th) {
  padding: 8px 4px;
}
:deep(.el-table__header th .cell) {
  white-space: nowrap;
  overflow: hidden;
  padding: 0 4px;
}
:deep(.el-table__body td .cell) {
  word-break: normal;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ── 涨跌幅 Badge ─────────────────────────────────────────── */
.pct-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 12px;
  font-weight: 600;
  background: var(--el-fill-color-light);
}
.pct-badge.is-up   { background: #fff1f0; color: #f5222d; }
.pct-badge.is-down { background: #f6ffed; color: #52c41a; }

/* ── 颜色工具 ─────────────────────────────────────────────── */
.is-up   { color: #f5222d; }
.is-down { color: #52c41a; }

/* ── 详情抽屉 ─────────────────────────────────────────────── */
.sc-detail-loading { padding: 24px; }

.scd-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 20px 20px 16px;
  border-bottom: 1px solid var(--el-border-color-light);
  margin-bottom: 4px;
}
.scd-name {
  font-size: 18px;
  font-weight: 700;
  color: var(--el-text-color-primary);
}
.scd-meta {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 4px;
}
.scd-price-block { text-align: right; }
.scd-price {
  font-size: 28px;
  font-weight: 700;
  line-height: 1.2;
}
.scd-chg {
  font-size: 13px;
  font-weight: 600;
  margin-top: 2px;
}

/* ── 指标双列网格 ─────────────────────────────────────────── */
.scd-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  padding: 8px 20px 20px;
}
.scd-cell {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 8px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.scd-cell-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.scd-cell-value {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
</style>
