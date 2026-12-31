<template>
  <div class="emotion-page">
    <!-- 工具栏 -->
    <el-card shadow="never">
      <div class="toolbar">
        <el-date-picker
          v-model="tradeDate"
          type="date"
          value-format="YYYYMMDD"
          placeholder="默认最新交易日"
          clearable
          style="width: 180px"
        />
        <el-radio-group v-model="period">
          <el-radio-button value="pre_market">盘前</el-radio-button>
          <el-radio-button value="post_market">盘后</el-radio-button>
        </el-radio-group>
        <el-button :icon="RefreshRight" :loading="loading" @click="loadAll">刷新</el-button>
        <el-button type="primary" plain :loading="syncing" @click="handleSyncLatest">{{ syncLabel }}</el-button>
        <span class="hint">情绪分描述当日市场状态，用于跨交易日比较，不构成买卖信号。</span>
      </div>
    </el-card>

    <el-row :gutter="12" class="mt-3">
      <!-- 当日快照 -->
      <el-col :xs="24" :md="10">
        <el-card shadow="never" class="full-height" v-loading="loading">
          <template #header>
            <span class="card-title">情绪快照<span class="sub">{{ snapshot?.trade_date ?? '—' }}</span></span>
          </template>
          <el-empty v-if="!snapshot && !loading" description="尚无情绪快照，请先在「数据中心」执行「市场情绪快照」任务" :image-size="80" />
          <template v-else-if="snapshot">
            <div class="score-row">
              <div class="score">
                <div class="score-num" :style="{ color: phaseColor(snapshot.phase) }">{{ fmtScore(snapshot.score) }}</div>
                <div class="score-label">情绪总分</div>
              </div>
              <div class="phase-block">
                <el-tag :type="phaseTagType(snapshot.phase)" effect="dark" size="large" class="phase-tag">
                  {{ snapshot.phase || '—' }}
                </el-tag>
                <div class="trend">
                  较前三日均值
                  <b :class="trendClass(snapshot.trend_vs_prev3)">{{ fmtSigned(snapshot.trend_vs_prev3) }}</b>
                  <span class="muted">（三日均分 {{ fmtScore(snapshot.smoothed_score) }}）</span>
                </div>
                <div class="muted">置信度 {{ snapshot.confidence || '—' }} · 历史样本 {{ snapshot.history_samples ?? 0 }} 个交易日</div>
              </div>
            </div>
            <div v-if="snapshot.phase_note" class="phase-note">{{ snapshot.phase_note }}</div>
            <el-divider />
            <div v-for="(label, key) in snapshot.group_labels" :key="key" class="group">
              <span class="group-label">{{ label }}</span>
              <el-progress
                class="group-bar"
                :percentage="clamp(groups[key])"
                :show-text="false"
                :stroke-width="10"
                :color="'var(--el-color-primary)'"
              />
              <span class="group-value">{{ fmtScore(groups[key]) }}</span>
            </div>
            <el-alert
              v-if="snapshot.missing?.length"
              class="mt-3"
              type="warning"
              :closable="false"
              :title="`缺少数据：${snapshot.missing.join('；')}`"
            />
          </template>
        </el-card>
      </el-col>

      <!-- 历史走势 -->
      <el-col :xs="24" :md="14">
        <el-card shadow="never" class="full-height">
          <template #header>
            <span class="card-title">情绪走势<span class="sub">最近 {{ history.length }} 个交易日，虚线为 35 / 55 / 70 分界</span></span>
          </template>
          <div ref="historyChartRef" class="chart" @chartVisible="renderHistory"></div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="12" class="mt-3">
      <!-- 因子明细 -->
      <el-col :xs="24" :md="13">
        <el-card shadow="never">
          <template #header><span class="card-title">因子明细<span class="sub">总分 = 热度×35% + 赚钱效应×40% + 结构×25% − 跌停压力</span></span></template>
          <el-table :data="factorRows" size="small" border v-loading="loading">
            <el-table-column label="分组" width="92">
              <template #default="{ row }">
                <el-tag size="small" :type="row.group === 'penalty' ? 'danger' : 'info'" effect="plain">{{ row.groupLabel }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="name" label="指标" min-width="120" />
            <el-table-column label="数值" width="150">
              <template #default="{ row }">
                <span class="num">{{ row.shown }}</span>
              </template>
            </el-table-column>
            <el-table-column label="得分" width="70" align="center">
              <template #default="{ row }">{{ row.score ?? '—' }}</template>
            </el-table-column>
            <el-table-column prop="detail" label="说明" min-width="170" show-overflow-tooltip />
          </el-table>
        </el-card>
      </el-col>

      <!-- 连板梯队 -->
      <el-col :xs="24" :md="11">
        <el-card shadow="never">
          <template #header>
            <span class="card-title">连板梯队<span class="sub">{{ ladder?.trade_date ?? '—' }}</span></span>
          </template>
          <template v-if="ladder">
            <div class="stat-row">
              <div class="stat"><div class="stat-num up">{{ ladder.limit_up }}</div><div class="stat-label">涨停</div></div>
              <div class="stat"><div class="stat-num up">{{ ladder.lianban }}</div><div class="stat-label">连板</div></div>
              <div class="stat"><div class="stat-num down">{{ ladder.broken_count }}</div><div class="stat-label">炸板</div></div>
              <div class="stat"><div class="stat-num down">{{ ladder.limit_down_count }}</div><div class="stat-label">跌停</div></div>
            </div>
            <div v-for="level in ladder.levels" :key="level.height" class="level">
              <div class="level-head">
                <span class="level-tag">{{ level.height }} 板</span>
                <span class="muted">{{ level.count }} 只</span>
                <span v-if="level.promotion_rate !== null" class="muted">晋级率 {{ level.promotion_rate }}%</span>
              </div>
              <div class="chips">
                <el-tag v-for="stock in level.stocks" :key="stock.ts_code" size="small" effect="plain" class="chip">
                  {{ stock.name }}
                </el-tag>
                <span v-if="level.count > level.stocks.length" class="muted">等 {{ level.count }} 只</span>
              </div>
            </div>
            <el-empty v-if="!ladder.levels.length" description="当日没有涨停" :image-size="60" />
          </template>
          <el-empty v-else description="尚无涨跌停数据" :image-size="60" />
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="12" class="mt-3">
      <!-- 题材热度 -->
      <el-col :xs="24" :md="11">
        <el-card shadow="never">
          <template #header>
            <span class="card-title">题材热度<span class="sub">按涨停股的题材标注统计</span></span>
          </template>
          <template v-if="themes?.themes.length">
            <div v-for="theme in themes.themes" :key="theme.theme" class="theme-row">
              <div class="theme-head">
                <span class="theme-name">{{ theme.theme }}</span>
                <span class="muted">涨停 {{ theme.limit_up }} 只 · 最高 {{ theme.max_height }} 板</span>
              </div>
              <el-progress :percentage="theme.share ?? 0" :show-text="false" :stroke-width="8" color="var(--el-color-danger)" />
              <div class="chips">
                <el-tag v-for="stock in theme.stocks ?? []" :key="stock.ts_code" size="small" type="danger" effect="plain" class="chip">
                  {{ stock.name }}<template v-if="stock.height > 1"> {{ stock.height }}板</template>
                </el-tag>
              </div>
            </div>
            <div class="muted mt-2">{{ themes.note }}</div>
          </template>
          <el-empty v-else description="当日没有带题材标注的涨停股" :image-size="60" />
        </el-card>
      </el-col>

      <!-- 简报 -->
      <el-col :xs="24" :md="13">
        <el-card shadow="never">
          <template #header>
            <span class="card-title">{{ period === 'pre_market' ? '盘前简报' : '盘后简报' }}<span class="sub">{{ brief?.trade_date ?? '—' }}</span></span>
          </template>
          <pre v-if="brief" class="brief">{{ brief.text }}</pre>
          <el-empty v-else description="暂无简报" :image-size="60" />
          <div class="muted mt-2">{{ brief?.note }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="12" class="mt-3">
      <!-- 观点共识 -->
      <el-col :xs="24" :md="14">
        <el-card shadow="never">
          <template #header>
            <span class="card-title">观点共识<span class="sub">{{ consensus?.period_label ?? periodLabel }} · {{ consensus?.total ?? 0 }} 条已分析内容</span></span>
          </template>
          <template v-if="consensus">
            <div class="summary">{{ consensus.summary }}</div>
            <el-table :data="consensus.stocks" size="small" border max-height="220">
              <el-table-column prop="name" label="个股" width="110" />
              <el-table-column prop="mentions" label="提及" width="70" align="center" />
              <el-table-column prop="positive" label="看多" width="70" align="center" />
              <el-table-column prop="negative" label="看空" width="70" align="center" />
              <el-table-column label="定性" width="100" align="center">
                <template #default="{ row }">
                  <el-tag size="small" :type="stanceType(row.stance)" effect="plain">{{ row.stance }}</el-tag>
                </template>
              </el-table-column>
            </el-table>
            <div v-if="consensus.themes.length" class="mt-2">
              <span class="muted">板块 / 题材：</span>
              <el-tag v-for="theme in consensus.themes.slice(0, 12)" :key="theme.term" size="small" effect="plain" class="chip">
                {{ theme.term }} {{ theme.mentions }}
              </el-tag>
            </div>
          </template>
          <el-empty v-else description="该时段还没有观点共识" :image-size="60" />
        </el-card>
      </el-col>

      <!-- 验证留痕 -->
      <el-col :xs="24" :md="10">
        <el-card shadow="never">
          <template #header>
            <span class="card-title">共识验证留痕<span class="sub">用实际走势检验看多、看空个股</span></span>
          </template>
          <el-table v-if="checks?.items.length" :data="checks.items" size="small" border max-height="300">
            <el-table-column label="共识日" width="150">
              <template #default="{ row }">{{ row.trade_date }} {{ row.period_label }}</template>
            </el-table-column>
            <el-table-column prop="verdict" label="验证结果" min-width="200" />
          </el-table>
          <el-empty v-else description="还没有验证记录" :image-size="60" />
          <div class="muted mt-2">{{ checks?.note }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row v-if="mainline" :gutter="12" class="mt-3">
      <el-col :xs="24" :md="24">
        <el-card shadow="never">
          <template #header>
            <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px">
              <span class="card-title">
                每日 10 分钟 A 股主线跟踪
                <span class="sub">{{ mainline.trade_date }} · 最高 {{ mainline.max_height }} 板 · 炸板率 {{ mainline.broken_rate_pct ?? '—' }}%</span>
              </span>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                <el-tag
                  v-for="m in mainline.current_mainlines"
                  :key="`cur-${m.theme}`"
                  type="danger"
                  effect="dark"
                  size="small"
                >当前主线：{{ m.theme }}（{{ m.limit_up }}涨停 · {{ m.continuity }}）</el-tag>
                <el-tag
                  v-for="m in mainline.potential_mainlines"
                  :key="`pot-${m.theme}`"
                  type="warning"
                  effect="plain"
                  size="small"
                >潜在：{{ m.theme }}（{{ m.limit_up }}家）</el-tag>
              </div>
            </div>
          </template>
          <el-alert
            v-for="trap in mainline.traps"
            :key="trap"
            class="mb-2"
            type="warning"
            show-icon
            :closable="false"
            :title="trap"
          />
          <div class="muted mb-2">早盘率先封板前 5 只（按首次涨停时间排序）：</div>
          <div class="chips">
            <el-tag
              v-for="s in mainline.early_limit_ups"
              :key="s.ts_code"
              size="small"
              effect="plain"
              class="chip"
            >{{ s.first_time }} {{ s.name }}（{{ s.limit_times }}板 · {{ s.theme }}）</el-tag>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
  import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
  import { RefreshRight } from '@element-plus/icons-vue'
  import { ElMessage } from 'element-plus'
  import { useChart, useChartOps } from '@/hooks/core/useChart'
  import type { EChartsOption } from '@/plugins/echarts'
  import {
    fetchBrief,
    fetchConsensus,
    fetchConsensusChecks,
    fetchEmotion,
    fetchEmotionHistory,
    fetchLadder,
    fetchLatestEmotion,
    fetchMainline10Min,
    fetchSyncEmotionStatus,
    fetchThemes,
    triggerSyncEmotionLatest,
    type Brief,
    type Consensus,
    type EmotionSnapshot,
    type EmotionHistoryItem,
    type Ladder,
    type Mainline10Min,
    type ThemeHeat
  } from '@/api/monitor'

  defineOptions({ name: 'MarketEmotion' })

  type PhaseTag = 'primary' | 'success' | 'warning' | 'danger' | 'info'
  const PHASE_TAG: Record<string, PhaseTag> = { 冰点: 'info', 修复: 'primary', 升温: 'warning', 高潮: 'danger', 回落: 'warning', 退潮: 'success' }
  const PHASE_COLOR: Record<string, string> = {
    冰点: '#5b8def', 修复: '#409eff', 升温: '#e6a23c', 高潮: '#f56c6c', 回落: '#b882d9', 退潮: '#67c23a'
  }
  const GROUP_LABELS: Record<string, string> = { heat: '热度', profit: '赚钱效应', structure: '结构', penalty: '跌停压力' }
  const HISTORY_DAYS = 60

  const loading = ref(false)
  const syncing = ref(false)
  const syncProgress = ref('')
  let syncTimer: ReturnType<typeof setInterval> | null = null
  const tradeDate = ref('')
  const period = ref<'pre_market' | 'post_market'>('pre_market')
  const snapshot = ref<EmotionSnapshot | null>(null)
  const history = ref<EmotionHistoryItem[]>([])
  const ladder = ref<Ladder | null>(null)
  const themes = ref<{ themes: ThemeHeat[]; note?: string } | null>(null)
  const mainline = ref<Mainline10Min | null>(null)
  const brief = ref<Brief | null>(null)
  const consensus = ref<Consensus | null>(null)
  const checks = ref<{ items: { trade_date: string; period_label: string; verdict: string }[]; note?: string } | null>(null)

  const periodLabel = computed(() => (period.value === 'pre_market' ? '盘前' : '盘后'))
  const syncLabel = computed(() => {
    if (!syncing.value) return '同步最新'
    return syncProgress.value ? `同步中 ${syncProgress.value}` : '同步中…'
  })
  const groups = computed<Record<string, number | null>>(() => snapshot.value?.groups ?? {})

  const factorRows = computed(() => {
    const factors = snapshot.value?.factors ?? {}
    return Object.entries(factors).map(([key, factor]) => ({
      key,
      name: factor.name,
      group: factor.group,
      groupLabel: GROUP_LABELS[factor.group ?? ''] ?? factor.group,
      shown: showValue(key, factor.value),
      score: factor.score ?? null,
      detail: factor.detail || (factor.percentile !== null && factor.percentile !== undefined ? `历史分位 ${factor.percentile}%` : '')
    }))
  })

  function showValue(key: string, value: number | null | undefined): string {
    if (value === null || value === undefined) return '—'
    if (['median_change', 'limit_premium', 'lhb_net_yi'].includes(key)) return `${value > 0 ? '+' : ''}${value.toFixed(2)}`
    if (key === 'theme_concentration') return `${value.toFixed(0)}%`
    return Number.isInteger(value) ? String(value) : value.toFixed(1)
  }

  function fmtScore(value: number | null | undefined): string {
    return value === null || value === undefined ? '—' : value.toFixed(1)
  }
  function fmtSigned(value: number | null | undefined): string {
    return value === null || value === undefined ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(1)}`
  }
  function clamp(value: number | null | undefined): number {
    return Math.max(0, Math.min(100, value ?? 0))
  }
  function phaseTagType(phase: string): PhaseTag {
    return PHASE_TAG[phase] ?? 'info'
  }
  function phaseColor(phase: string): string {
    return PHASE_COLOR[phase] ?? '#909399'
  }
  function trendClass(value: number | null | undefined): string {
    if (value === null || value === undefined || value === 0) return ''
    return value > 0 ? 'up' : 'down'
  }
  function stanceType(stance: string): PhaseTag {
    if (stance === '偏多') return 'success'
    if (stance === '偏空') return 'danger'
    return 'info'
  }

  // ── 走势图 ────────────────────────────────────────────────────
  const { chartRef: historyChartRef, initChart, updateChart, getAxisLineStyle, getSplitLineStyle, getAxisLabelStyle, getTooltipStyle } = useChart()
  const chartOps = useChartOps()

  function renderHistory() {
    if (!history.value.length) return
    const dates = history.value.map(item => item.trade_date.slice(5))
    const option: EChartsOption = {
      tooltip: { ...getTooltipStyle('axis'), formatter: (params: unknown) => {
        const list = params as { dataIndex: number; value: number }[]
        const item = history.value[list[0]?.dataIndex]
        return item ? `${item.trade_date}<br/>情绪总分 ${fmtScore(item.score)}（${item.phase}）<br/>较前三日 ${fmtSigned(item.trend_vs_prev3)}` : ''
      } },
      grid: { top: 20, right: 20, bottom: 10, left: 0, containLabel: true },
      xAxis: { type: 'category', data: dates, axisLine: getAxisLineStyle(), axisTick: { show: false }, axisLabel: getAxisLabelStyle() },
      yAxis: { type: 'value', min: 0, max: 100, splitLine: getSplitLineStyle(), axisLabel: getAxisLabelStyle() },
      series: [{
        name: '情绪总分', type: 'line', smooth: true, symbol: 'circle', symbolSize: 7, data: history.value.map(item => item.score),
        areaStyle: { opacity: 0.08 },
        lineStyle: { width: 2, color: chartOps.themeColor },
        itemStyle: { color: (params: { dataIndex: number }) => phaseColor(history.value[params.dataIndex]?.phase ?? '') },
        markLine: {
          silent: true, symbol: 'none',
          lineStyle: { type: 'dashed', color: '#c0c4cc' },
          label: { show: false },
          data: [{ yAxis: 35 }, { yAxis: 55 }, { yAxis: 70 }]
        }
      }]
    }
    updateChart(option)
  }

  // ── 加载 ──────────────────────────────────────────────────────
  async function loadAll() {
    loading.value = true
    const day = tradeDate.value || undefined
    try {
      const [emotion, historyData, ladderData, themeData, briefData, mainlineData] = await Promise.all([
        day ? fetchEmotion(day) : fetchLatestEmotion(),
        fetchEmotionHistory(HISTORY_DAYS, day),
        fetchLadder(day).catch(() => null),
        fetchThemes(day).catch(() => null),
        fetchBrief(day, period.value).catch(() => null),
        fetchMainline10Min(day).catch(() => null),
      ])
      snapshot.value = emotion
      history.value = historyData.items
      ladder.value = ladderData
      themes.value = themeData
      brief.value = briefData
      mainline.value = mainlineData
      await loadConsensus(emotion.trade_date)
      await nextTick()
      renderHistory()
    } finally {
      loading.value = false
    }
  }

  async function loadConsensus(day?: string) {
    consensus.value = null
    const normalizedDay = day?.replace(/-/g, '')
    if (!normalizedDay) return
    const [consensusData, checkData] = await Promise.all([
      fetchConsensus(normalizedDay, period.value).catch(() => null),
      fetchConsensusChecks(10).catch(() => null)
    ])
    consensus.value = consensusData
    checks.value = checkData
  }

  watch(period, () => {
    if (snapshot.value) {
      loadConsensus(snapshot.value.trade_date)
      fetchBrief(tradeDate.value || undefined, period.value).then(data => (brief.value = data)).catch(() => null)
    }
  })

  function stopSyncPoll() {
    if (syncTimer) {
      clearInterval(syncTimer)
      syncTimer = null
    }
  }

  async function pollSyncStatus() {
    try {
      const st = await fetchSyncEmotionStatus()
      if (st.running) {
        if (st.total > 0) {
          syncProgress.value = `${st.current}/${st.total}`
        }
        return
      }
      stopSyncPoll()
      syncing.value = false
      syncProgress.value = ''
      if (st.last_error && !st.computed_days && !st.synced_days) {
        ElMessage.warning(`短线补全未完全成功：${st.last_error}`)
      } else if (st.computed_days > 0 || st.synced_days > 0) {
        ElMessage.success(
          `已同步 ${st.synced_days} 天短线数据并生成 ${st.computed_days} 天情绪快照` +
            (st.latest_date ? `（最新 ${st.latest_date}）` : '')
        )
      } else {
        ElMessage.info(st.latest_date ? `情绪快照已是最新（${st.latest_date}）` : '暂无需要补全的新交易日')
      }
      tradeDate.value = ''
      await loadAll()
    } catch {
      stopSyncPoll()
      syncing.value = false
      syncProgress.value = ''
    }
  }

  async function handleSyncLatest() {
    if (syncing.value) return
    syncing.value = true
    syncProgress.value = ''
    try {
      const res = await triggerSyncEmotionLatest(30)
      ElMessage.info(res.message || '已启动短线数据补全与情绪快照重算')
      stopSyncPoll()
      syncTimer = setInterval(pollSyncStatus, 1500)
    } catch {
      syncing.value = false
      syncProgress.value = ''
    }
  }

  onMounted(async () => {
    await loadAll()
    try {
      const st = await fetchSyncEmotionStatus()
      if (st.running) {
        syncing.value = true
        if (st.total > 0) syncProgress.value = `${st.current}/${st.total}`
        stopSyncPoll()
        syncTimer = setInterval(pollSyncStatus, 1500)
      }
    } catch {
      // ignore initial status check error
    }
  })

  onUnmounted(stopSyncPoll)
</script>

<style scoped lang="scss">
  .emotion-page {
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;

      .hint {
        font-size: 12px;
        color: var(--el-text-color-secondary);
      }
    }

    .mt-3 { margin-top: 12px; }
    .mt-2 { margin-top: 8px; }
    .full-height { height: 100%; }

    .card-title {
      font-weight: 600;

      .sub {
        margin-left: 8px;
        font-size: 12px;
        font-weight: 400;
        color: var(--el-text-color-secondary);
      }
    }

    .muted {
      font-size: 12px;
      color: var(--el-text-color-secondary);
    }

    .score-row {
      display: flex;
      align-items: center;
      gap: 20px;

      .score {
        text-align: center;
        min-width: 110px;

        .score-num {
          font-size: 44px;
          font-weight: 600;
          line-height: 1.1;
        }
        .score-label {
          font-size: 12px;
          color: var(--el-text-color-secondary);
        }
      }

      .phase-block {
        flex: 1;
        line-height: 1.9;

        .phase-tag {
          font-size: 16px;
        }
        .trend b {
          font-size: 15px;
          &.up { color: var(--el-color-danger); }
          &.down { color: var(--el-color-success); }
        }
      }
    }

    .phase-note {
      margin-top: 12px;
      padding: 8px 12px;
      font-size: 12px;
      line-height: 1.6;
      color: var(--el-text-color-regular);
      background: var(--el-fill-color-light);
      border-radius: 6px;
    }

    .group {
      display: flex;
      align-items: center;
      gap: 10px;
      margin-bottom: 8px;

      .group-label {
        width: 64px;
        font-size: 13px;
      }
      .group-bar {
        flex: 1;
      }
      .group-value {
        width: 40px;
        text-align: right;
        font-variant-numeric: tabular-nums;
      }
    }

    .chart {
      width: 100%;
      height: 330px;
    }

    .num {
      font-variant-numeric: tabular-nums;
    }

    .stat-row {
      display: flex;
      justify-content: space-around;
      margin-bottom: 12px;

      .stat {
        text-align: center;

        .stat-num {
          font-size: 24px;
          font-weight: 600;
          line-height: 1.2;
          &.up { color: var(--el-color-danger); }
          &.down { color: var(--el-color-success); }
        }
        .stat-label {
          font-size: 12px;
          color: var(--el-text-color-secondary);
        }
      }
    }

    .level {
      padding: 6px 0;
      border-top: 1px solid var(--el-border-color-lighter);

      &:first-of-type { border-top: none; }
      .level-head {
        display: flex;
        gap: 12px;
        align-items: center;
        margin-bottom: 4px;
      }
      .level-tag {
        font-weight: 600;
      }
    }

    .chips {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      align-items: center;

      .chip + .chip { margin-left: 0; }
    }

    .theme-row {
      padding: 6px 0;

      .theme-head {
        display: flex;
        justify-content: space-between;
        margin-bottom: 4px;
      }
      .theme-name {
        font-weight: 600;
      }
    }

    .brief {
      margin: 0;
      padding: 12px;
      max-height: 420px;
      overflow: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      line-height: 1.7;
      white-space: pre-wrap;
      background: var(--el-fill-color-light);
      border-radius: 6px;
    }

    .summary {
      margin-bottom: 10px;
      line-height: 1.7;
    }
  }

  .up { color: var(--el-color-danger); }
  .down { color: var(--el-color-success); }
</style>
