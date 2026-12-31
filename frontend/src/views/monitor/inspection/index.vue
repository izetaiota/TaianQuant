<template>
  <div class="inspection-page">
    <el-card shadow="never">
      <div class="toolbar">
        <span class="label">风格</span>
        <el-radio-group v-model="profile">
          <el-radio-button v-for="(meta, key) in profiles" :key="key" :value="key">{{ meta.label }}</el-radio-button>
        </el-radio-group>
        <span class="label">现金（元）</span>
        <el-input-number v-model="cashAmount" :min="0" :step="10000" :controls="false" style="width: 160px" />
        <el-button type="primary" :loading="running" @click="run">开始巡检</el-button>
        <el-button :icon="RefreshRight" :loading="loadingLatest" @click="loadLatest">读取最近快照</el-button>
        <el-button plain @click="showPlanDrawer = true">7要素计划 & 4+4复盘</el-button>
        <span class="hint">
          持仓取自「监控评估 → 监控池」里类型为持仓且填了股数的标的。四个维度与总分都由程序计算，风格参考值是经验值，不构成投资建议。
        </span>
      </div>
    </el-card>

    <template v-if="result">
      <el-alert
        v-if="result.metrics.drawdown_pause_alert?.triggered"
        class="mt-3"
        type="error"
        show-icon
        :closable="false"
        :title="result.metrics.drawdown_pause_alert.message"
      />
      <el-alert
        v-if="result.metrics.reverse_repo_window"
        class="mt-2"
        :type="result.metrics.reverse_repo_window.holiday_t2 ? 'warning' : result.metrics.reverse_repo_window.active ? 'success' : 'info'"
        show-icon
        :closable="false"
        :title="`A 股国债逆回购日历提醒：${result.metrics.reverse_repo_window.hint}`"
      />

      <el-row :gutter="12" class="mt-3">
        <el-col :xs="12" :md="4">
          <el-card shadow="hover" class="score-card">
            <div class="score-label">总分<span class="sub">{{ result.profile_label }}</span></div>
            <div class="score-num" :style="{ color: scoreColor(result.scores.total) }">{{ result.scores.total }}</div>
            <div class="muted">{{ result.trade_date }}<span v-if="result.scores.capped"> · 风险极端，封顶 50</span></div>
          </el-card>
        </el-col>
        <el-col :xs="12" :md="5" v-for="key in DIMENSIONS" :key="key">
          <el-card shadow="hover" class="score-card">
            <div class="score-label">{{ labels[key] }}<span class="sub">权重 {{ Math.round(weights[key] * 100) }}%</span></div>
            <div class="score-num small" :style="{ color: scoreColor(result.scores[key]) }">{{ result.scores[key] }}</div>
            <el-progress :percentage="result.scores[key]" :show-text="false" :stroke-width="8" :color="scoreColor(result.scores[key])" />
          </el-card>
        </el-col>
      </el-row>

      <el-row :gutter="12" class="mt-3">
        <el-col :xs="24" :md="8">
          <el-card shadow="never">
            <template #header><span class="card-title">发现的问题<span class="sub">{{ result.warnings.length }} 项</span></span></template>
            <el-alert v-if="!result.warnings.length" type="success" :closable="false" show-icon title="没有触发任何问题项" />
            <ul v-else class="warning-list">
              <li v-for="warning in result.warnings" :key="warning">{{ warning }}</li>
            </ul>
            <template v-if="result.notes.length">
              <el-divider content-position="left">说明</el-divider>
              <ul class="note-list">
                <li v-for="note in result.notes" :key="note">{{ note }}</li>
              </ul>
            </template>
          </el-card>
        </el-col>

        <el-col :xs="24" :md="16">
          <el-card shadow="never" class="full-height metric-card">
            <template #header><span class="card-title">组合指标</span></template>
            <div class="metric-grid">
              <div v-for="item in metricItems" :key="item.label" class="metric">
                <div class="metric-value">{{ item.value }}<span class="unit">{{ item.unit }}</span></div>
                <div class="metric-label">{{ item.label }}</div>
              </div>
            </div>
          </el-card>
        </el-col>
      </el-row>

      <el-row :gutter="12" class="mt-3">
        <el-col :xs="24" :md="24">
          <el-card shadow="never">
            <template #header>
              <span class="card-title">持仓明细<span class="sub">按权重从大到小</span></span>
            </template>
            <el-table :data="result.holdings" border size="small">
              <el-table-column label="标的" min-width="130">
                <template #default="{ row }">
                  <div class="stock-name">{{ row.name }}</div>
                  <div class="muted">{{ row.ts_code }} · {{ row.theme || '行业未知' }}</div>
                </template>
              </el-table-column>
              <el-table-column label="权重" width="110">
                <template #default="{ row }">
                  <el-progress :percentage="Math.min(100, row.weight_pct)" :stroke-width="6" :format="() => `${row.weight_pct.toFixed(1)}%`" />
                </template>
              </el-table-column>
              <el-table-column label="收盘" width="90" align="right">
                <template #default="{ row }">{{ row.close.toFixed(2) }}</template>
              </el-table-column>
              <el-table-column label="浮动盈亏" width="96" align="right">
                <template #default="{ row }">
                  <span v-if="row.pnl_pct !== null" :class="signedClass(row.pnl_pct)">{{ signed(row.pnl_pct, 2, '%') }}</span>
                  <span v-else class="muted">—</span>
                </template>
              </el-table-column>
              <el-table-column label="年化波动" width="92" align="right">
                <template #default="{ row }">{{ row.vol_pct !== null ? `${row.vol_pct.toFixed(1)}%` : '—' }}</template>
              </el-table-column>
              <el-table-column label="距 60 日高点" width="110" align="right">
                <template #default="{ row }">
                  <span v-if="row.drawdown_pct !== null" class="down">{{ row.drawdown_pct.toFixed(1) }}%</span>
                  <span v-else class="muted">—</span>
                </template>
              </el-table-column>
              <el-table-column label="止损距离" width="96" align="right">
                <template #default="{ row }">{{ row.stop_pct !== undefined && row.stop_pct !== null ? `${row.stop_pct.toFixed(1)}%` : '—' }}</template>
              </el-table-column>
              <el-table-column label="风险标记" min-width="170">
                <template #default="{ row }">
                  <el-tag v-if="row.high_risk" size="small" type="danger" effect="plain" class="chip">
                    高风险：{{ row.risk_reasons.join('、') }}
                  </el-tag>
                  <el-tag v-if="row.short_term" size="small" type="warning" effect="plain" class="chip">短线 / 题材</el-tag>
                  <span v-if="!row.high_risk && !row.short_term" class="muted">—</span>
                </template>
              </el-table-column>
              <el-table-column label="持仓状态分" width="200">
                <template #default="{ row }">
                  <span :style="{ color: scoreColor(row.state_score) }" class="state-score">{{ row.state_score }}</span>
                  <span class="muted"> {{ row.state_basis }}</span>
                </template>
              </el-table-column>
            </el-table>
            <div v-if="result.skipped.length" class="muted mt-2">
              未计入：{{ result.skipped.map(item => `${item.name || item.ts_code}（${item.reason}）`).join('；') }}
            </div>
          </el-card>
        </el-col>
      </el-row>

      <el-row :gutter="12" class="mt-3">
        <el-col :xs="24" :md="12">
          <el-card shadow="never">
            <template #header><span class="card-title">行业敞口与高相关持仓</span></template>
            <div v-for="theme in result.metrics.themes" :key="theme.theme" class="bar-row">
              <span class="bar-label">{{ theme.theme }}<span class="muted">（{{ theme.count }} 只）</span></span>
              <el-progress class="bar" :percentage="Math.min(100, theme.weight_pct)" :stroke-width="8" :show-text="false" />
              <span class="bar-value">{{ theme.weight_pct.toFixed(1) }}%</span>
            </div>
            <el-table v-if="result.metrics.high_correlations.length" :data="result.metrics.high_correlations" size="small" class="mt-3">
              <el-table-column label="高相关持仓" min-width="150">
                <template #default="{ row }">{{ row.left_name }} ↔ {{ row.right_name }}</template>
              </el-table-column>
              <el-table-column prop="correlation" label="相关系数" width="90" align="right" />
              <el-table-column label="合计仓位" width="100" align="right">
                <template #default="{ row }">{{ row.combined_pct.toFixed(1) }}%</template>
              </el-table-column>
            </el-table>
            <div v-else class="muted">没有相关性达到 0.7 的持仓对。</div>
          </el-card>
        </el-col>

        <el-col :xs="24" :md="12">
          <el-card shadow="never" class="full-height">
            <template #header><span class="card-title">风险贡献<span class="sub">仓位 × 波动 × 相关性</span></span></template>
            <div v-for="item in result.metrics.risk_contributions" :key="item.ts_code" class="bar-row">
              <span class="bar-label">{{ item.name }}</span>
              <el-progress class="bar" :percentage="item.share_pct" :stroke-width="8" :show-text="false" color="var(--el-color-warning)" />
              <span class="bar-value">{{ item.share_pct.toFixed(1) }}%</span>
            </div>
          </el-card>
        </el-col>
      </el-row>

      <el-row :gutter="12" class="mt-3">
        <el-col :xs="24" :md="14">
          <el-card shadow="never">
            <template #header><span class="card-title">总分走势<span class="sub">最近 {{ history.length }} 次巡检</span></span></template>
            <!-- 图表在首屏之外时，useChart 会等它可见再初始化，并派发 chartVisible 让页面补画一次。
                 事件名必须写成驼峰：写成 @chart-visible 会被 Vue 注册成连字符形式，收不到 -->
            <div ref="historyChartRef" class="chart" @chartVisible="renderHistory"></div>
          </el-card>
        </el-col>
        <el-col :xs="24" :md="10">
          <el-card shadow="never" class="full-height">
            <template #header><span class="card-title">通知正文<span class="sub">每日 19:45 巡检后推送到飞书 / 钉钉</span></span></template>
            <pre class="notify-text">{{ result.text }}</pre>
          </el-card>
        </el-col>
      </el-row>
    </template>
    <el-empty v-else-if="!loadingLatest" description="点击「开始巡检」或读取最近快照" :image-size="90" />
    <TradePlanDrawer v-model="showPlanDrawer" />
  </div>
</template>

<script setup lang="ts">
  import { computed, nextTick, onMounted, ref } from 'vue'
  import { ElMessage } from 'element-plus'
  import { RefreshRight } from '@element-plus/icons-vue'
  import { useChart, useChartOps } from '@/hooks/core/useChart'
  import type { EChartsOption } from '@/plugins/echarts'
  import TradePlanDrawer from '@/views/quant/components/TradePlanDrawer.vue'
  import {
    fetchInspectionHistory,
    fetchInspectionProfiles,
    fetchLatestInspection,
    runInspection,
    type InspectionResult
  } from '@/api/monitor'

  defineOptions({ name: 'PortfolioInspection' })

  const DIMENSIONS = ['state', 'resilience', 'diversification', 'style'] as const
  type Dimension = (typeof DIMENSIONS)[number]

  const profile = ref('balanced')
  const cashAmount = ref(0)
  const running = ref(false)
  const loadingLatest = ref(false)
  const showPlanDrawer = ref(false)
  const result = ref<InspectionResult | null>(null)
  const history = ref<Awaited<ReturnType<typeof fetchInspectionHistory>>['items']>([])
  const profiles = ref<Record<string, { label: string }>>({})
  const labels = ref<Record<string, string>>({})
  const weights = ref<Record<Dimension, number>>({ state: 0.45, resilience: 0.25, diversification: 0.2, style: 0.1 })

  const metricItems = computed(() => {
    const metrics = result.value?.metrics
    if (!metrics) return []
    return [
      { label: '持仓只数', value: String(metrics.holdings), unit: '只' },
      { label: '总资产', value: metrics.total_assets.toLocaleString(), unit: '元' },
      { label: '仓位', value: metrics.position_pct.toFixed(1), unit: '%' },
      { label: '现金', value: metrics.cash_pct.toFixed(1), unit: '%' },
      { label: '单只最大仓位', value: metrics.max_single_pct.toFixed(1), unit: '%' },
      { label: '前三大合计', value: metrics.top3_pct.toFixed(1), unit: '%' },
      { label: '集中度 HHI', value: metrics.hhi.toFixed(0), unit: '' },
      { label: '加权年化波动率', value: metrics.weighted_vol_pct !== null ? metrics.weighted_vol_pct.toFixed(1) : '—', unit: '%' },
      { label: '止损风险预算', value: metrics.stop_risk_pct.toFixed(2), unit: '%' },
      { label: '有止损参考价的仓位', value: metrics.stop_coverage_pct.toFixed(0), unit: '%' },
      { label: '高风险持仓仓位', value: metrics.high_risk_pct.toFixed(1), unit: '%' },
      { label: '短线 / 题材仓位', value: metrics.short_term_pct.toFixed(1), unit: '%' },
      { label: '有近期 AI 评级的仓位', value: metrics.ai_coverage_pct.toFixed(0), unit: '%' }
    ]
  })

  function signed(value: number | null | undefined, digits: number, unit = ''): string {
    if (value === null || value === undefined) return '—'
    return `${value > 0 ? '+' : ''}${value.toFixed(digits)}${unit}`
  }
  function signedClass(value: number | null | undefined): string {
    if (value === null || value === undefined || value === 0) return ''
    return value > 0 ? 'up' : 'down'
  }
  function scoreColor(score: number): string {
    if (score >= 75) return 'var(--el-color-success)'
    if (score >= 60) return 'var(--el-color-primary)'
    if (score >= 40) return 'var(--el-color-warning)'
    return 'var(--el-color-danger)'
  }

  // ── 走势图 ────────────────────────────────────────────────────
  const { chartRef: historyChartRef, updateChart, getAxisLineStyle, getSplitLineStyle, getAxisLabelStyle, getTooltipStyle } = useChart()
  const chartOps = useChartOps()

  function renderHistory() {
    if (!history.value.length) return
    const items = [...history.value].reverse()
    // 四个维度取调色板里明暗主题下都看得清的颜色，总分用主题色加粗突出（ECharts 不认 CSS 变量，要用解析后的色值）
    const palette = chartOps.colors.filter(item => item !== chartOps.themeColor && item.toLowerCase() !== '#edf2ff')
    const line = (name: string, data: (number | undefined)[], width: number, color: string) => ({
      name, type: 'line' as const, smooth: true, symbol: 'circle', symbolSize: 6, data,
      lineStyle: { width, color }, itemStyle: { color }
    })
    const option: EChartsOption = {
      tooltip: getTooltipStyle('axis'),
      legend: { top: 0, textStyle: { color: '#666' } },
      grid: { top: 36, right: 20, bottom: 10, left: 0, containLabel: true },
      xAxis: { type: 'category', data: items.map(item => item.trade_date), axisLine: getAxisLineStyle(), axisTick: { show: false }, axisLabel: getAxisLabelStyle() },
      yAxis: { type: 'value', min: 0, max: 100, splitLine: getSplitLineStyle(), axisLabel: getAxisLabelStyle() },
      series: [
        ...DIMENSIONS.map((key, index) => line(labels.value[key] ?? key, items.map(item => item.scores[key]),
          1.5, palette[index] ?? chartOps.themeColor)),
        line('总分', items.map(item => item.scores.total), 3, chartOps.themeColor)
      ] as EChartsOption['series']
    }
    updateChart(option)
  }

  // ── 加载 ──────────────────────────────────────────────────────
  function applyResult(data: InspectionResult) {
    result.value = data
    profile.value = data.profile
    cashAmount.value = data.metrics.cash_amount
  }

  async function run() {
    running.value = true
    try {
      applyResult(await runInspection({ profile: profile.value, cash_amount: cashAmount.value, save: true }))
      history.value = (await fetchInspectionHistory(30)).items
      ElMessage.success(`巡检完成：总分 ${result.value?.scores.total}`)
      await nextTick()
      renderHistory()
    } catch {
      // 错误提示由请求封装统一处理
    } finally {
      running.value = false
    }
  }

  async function loadLatest() {
    loadingLatest.value = true
    try {
      const latest = await fetchLatestInspection()
      if (!latest) return
      applyResult(latest)
      history.value = (await fetchInspectionHistory(30)).items
      await nextTick()
      renderHistory()
    } catch {
      // 读取失败时保留已经在显示的结果：清空会移除图表容器，而图表实例还绑在旧容器上
    } finally {
      loadingLatest.value = false
    }
  }

  onMounted(async () => {
    try {
      const data = await fetchInspectionProfiles()
      profiles.value = data.profiles
      labels.value = data.labels
      weights.value = data.weights as Record<Dimension, number>
    } catch {
      // 使用默认标签
    }
    await loadLatest()
  })
</script>

<style scoped lang="scss">
  .inspection-page {
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;

      .label {
        font-size: 13px;
        color: var(--el-text-color-regular);
      }
      .hint {
        font-size: 12px;
        color: var(--el-text-color-secondary);
      }
    }

    .mt-2 { margin-top: 8px; }
    .mt-3 { margin-top: 12px; }
    .full-height { height: 100%; }
    .muted {
      font-size: 12px;
      color: var(--el-text-color-secondary);
    }

    .card-title {
      font-weight: 600;

      .sub {
        margin-left: 8px;
        font-size: 12px;
        font-weight: 400;
        color: var(--el-text-color-secondary);
      }
    }

    .score-card {
      text-align: center;

      .score-label {
        font-size: 13px;
        color: var(--el-text-color-regular);

        .sub {
          display: block;
          font-size: 12px;
          color: var(--el-text-color-secondary);
        }
      }
      .score-num {
        margin: 6px 0;
        font-size: 40px;
        font-weight: 600;
        line-height: 1.1;

        &.small { font-size: 30px; }
      }
    }

    .stock-name {
      font-weight: 600;
    }
    .chip + .chip { margin-left: 4px; }
    .state-score {
      font-weight: 600;
    }

    .warning-list {
      margin: 0;
      padding-left: 18px;
      line-height: 2;

      li::marker { color: var(--el-color-warning); }
    }
    .note-list {
      margin: 0;
      padding-left: 18px;
      font-size: 13px;
      line-height: 1.9;
      color: var(--el-text-color-regular);
    }

    // 与左侧「发现的问题」等高时，指标格子垂直居中
    .metric-card {
      display: flex;
      flex-direction: column;

      :deep(.el-card__body) {
        display: flex;
        flex: 1;
        align-items: center;
      }
      .metric-grid {
        width: 100%;
      }
    }

    .metric-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
      gap: 14px 8px;

      .metric {
        text-align: center;
      }
      .metric-value {
        font-size: 20px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;

        .unit {
          margin-left: 2px;
          font-size: 12px;
          font-weight: 400;
          color: var(--el-text-color-secondary);
        }
      }
      .metric-label {
        font-size: 12px;
        color: var(--el-text-color-secondary);
      }
    }

    .bar-row {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 8px;

      .bar-label {
        flex: none;
        width: 130px;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        font-size: 13px;
      }
      .bar {
        flex: 1;
      }
      .bar-value {
        flex: none;
        width: 58px;
        text-align: right;
        font-size: 12px;
        font-variant-numeric: tabular-nums;
      }
    }

    .chart {
      width: 100%;
      height: 300px;
    }

    .notify-text {
      margin: 0;
      padding: 12px;
      max-height: 300px;
      overflow: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      line-height: 1.7;
      white-space: pre-wrap;
      background: var(--el-fill-color-light);
      border-radius: 6px;
    }
  }

  .up { color: var(--el-color-success); }
  .down { color: var(--el-color-danger); }
</style>
