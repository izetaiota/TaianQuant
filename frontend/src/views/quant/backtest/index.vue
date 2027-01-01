<template>
  <div class="backtest-page art-full-height">
    <!-- 顶部工作台工具栏 -->
    <div class="bt-topbar art-card">
      <div class="bt-topbar-left">
        <span class="bt-topbar-title">策略回测工作台</span>
        <el-radio-group v-model="backtestMode" size="small">
          <el-radio-button value="single">单标的</el-radio-button>
          <el-radio-button value="portfolio">多标的组合</el-radio-button>
          <el-radio-button value="factor">多因子轮动</el-radio-button>
        </el-radio-group>
      </div>
      <div class="bt-topbar-actions">
        <el-button size="small" plain @click="showPlanDrawer = true">计划与复核</el-button>
        <el-button size="small" type="success" plain @click="openPaperDrawer">模拟盘</el-button>
        <el-button size="small" plain @click="showSignalDrawer = true">自定义信号</el-button>
        <el-button size="small" type="warning" plain @click="showAiDrawer = true">AI 工坊</el-button>
        <el-button size="small" type="primary" @click="showCreate = true">+ 新建策略</el-button>
      </div>
    </div>

    <!-- 主工作区：左参数配置 + 右表现与资金曲线（等高对齐） -->
    <div class="bt-workspace">
      <!-- 左侧：策略选择与回测配置 -->
      <el-card class="bt-left-card" shadow="never">
        <template #header>
          <div class="flex items-center justify-between">
            <span class="font-medium">
              {{ backtestMode === 'factor' ? '多因子轮动配置' : '策略与回测配置' }}
            </span>
            <span v-if="backtestMode !== 'factor'" class="text-xs text-gray-400">
              共 {{ strategies.length }} 个策略
            </span>
          </div>
        </template>

        <!-- 策略列表（非多因子模式展示） -->
        <div v-if="backtestMode !== 'factor'" class="bt-strategy-wrap">
          <el-empty v-if="!strategies.length" description="暂无策略，点击右上角「+ 新建策略」" :image-size="56" />
          <div v-else class="bt-strategy-list">
            <div
              v-for="s in strategies"
              :key="s.id"
              :class="['strategy-item', (form.strategy_id || currentStrategy?.id) === s.id ? 'active' : '']"
              @click="currentStrategy = s; form.strategy_id = s.id"
            >
              <div class="flex items-center justify-between gap-1">
                <span class="font-medium text-sm truncate">{{ s.name }}</span>
                <div class="flex items-center gap-1 flex-shrink-0">
                  <el-tag size="small" :type="decayTagType(s.health_state)" effect="light">
                    {{ decayLabel(s.health_state) }}
                  </el-tag>
                  <el-tag size="small" :type="typeMap[s.strategy_type] ?? 'info'">{{ s.strategy_type }}</el-tag>
                </div>
              </div>
              <div class="text-xs text-gray-400 mt-1 flex items-center justify-between gap-2">
                <span class="truncate">{{ s.description || '无描述' }}</span>
                <div class="flex items-center gap-1 flex-shrink-0" @click.stop>
                  <el-button link type="primary" size="small" :loading="decayLoadingId === s.id" @click="runDecayEval(s.id)">
                    检测衰减
                  </el-button>
                  <el-button
                    v-if="s.health_state === 'disabled'"
                    link
                    type="warning"
                    size="small"
                    @click="runDecayReset(s.id)"
                  >
                    恢复
                  </el-button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <el-divider v-if="backtestMode !== 'factor'" class="!my-3" />

        <!-- 回测参数表单（紧凑双列） -->
        <el-form :model="form" label-position="top" size="small" class="bt-form">
          <div v-if="backtestMode === 'single'" class="bt-form-grid">
            <el-form-item label="选择策略">
              <el-select v-model="form.strategy_id" placeholder="请选择策略" style="width:100%">
                <el-option v-for="s in strategies" :key="s.id" :label="s.name" :value="s.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="股票代码">
              <el-input v-model="form.ts_code" placeholder="如 600519.SH" />
            </el-form-item>
          </div>

          <template v-else-if="backtestMode === 'portfolio'">
            <el-form-item label="选择策略">
              <el-select v-model="form.strategy_id" placeholder="请选择策略" style="width:100%">
                <el-option v-for="s in strategies" :key="s.id" :label="s.name" :value="s.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="组合标的">
              <div class="w-full space-y-1.5">
                <div class="flex gap-1">
                  <el-input
                    v-model="portfolioInput"
                    placeholder="输入代码如 600519.SH 或逗号分隔"
                    @keyup.enter="addPortfolioCodes"
                  />
                  <el-button plain @click="addPortfolioCodes">添加</el-button>
                </div>
                <div class="flex flex-wrap gap-1">
                  <el-tag
                    v-for="c in portfolioForm.ts_codes"
                    :key="c"
                    closable
                    size="small"
                    @close="portfolioForm.ts_codes = portfolioForm.ts_codes.filter((x) => x !== c)"
                  >
                    {{ c }}
                  </el-tag>
                </div>
              </div>
            </el-form-item>
            <div class="bt-form-grid">
              <el-form-item label="最大持仓 / 敞口">
                <div class="flex gap-1.5 items-center w-full">
                  <el-input-number v-model="portfolioForm.max_positions" :min="1" :max="20" style="flex:1" />
                  <span class="text-xs text-gray-400">只</span>
                  <el-input-number v-model="portfolioForm.max_exposure_pct" :min="10" :max="100" :step="5" style="flex:1" />
                  <span class="text-xs text-gray-400">%</span>
                </div>
              </el-form-item>
              <el-form-item label="配权 / 持有天数">
                <div class="flex gap-1.5 items-center w-full">
                  <el-select v-model="portfolioForm.sizing_mode" style="flex:1">
                    <el-option label="等权分配" value="equal" />
                    <el-option label="评分加权" value="score" />
                    <el-option label="逆波动率(IPS)" value="inv_vol" />
                  </el-select>
                  <el-input-number
                    v-model="portfolioForm.hold_days"
                    :min="1"
                    :max="250"
                    placeholder="按信号"
                    style="width:88px"
                  />
                </div>
              </el-form-item>
            </div>
            <el-form-item label="ADV参与上限（% 日均成交额，超额次日递延）">
              <el-input-number v-model="portfolioForm.max_adv_pct_ui" :min="1" :max="100" :step="5" :validate-event="false" placeholder="不限制" style="width:100%" />
            </el-form-item>
          </template>

          <template v-else>
            <el-form-item label="开源模板">
              <div class="flex flex-wrap gap-1">
                <el-button
                  v-for="p in factorPresets"
                  :key="p.key"
                  size="small"
                  plain
                  type="primary"
                  @click="applyFactorPreset(p)"
                >{{ p.label }}</el-button>
              </div>
            </el-form-item>
            <el-form-item label="候选股票池">
              <div class="w-full space-y-1.5">
                <div class="flex gap-1">
                  <el-input
                    v-model="factorCodeInput"
                    placeholder="输入代码如 600519.SH 或逗号分隔"
                    @keyup.enter="addFactorCodes"
                  />
                  <el-button plain @click="addFactorCodes">添加</el-button>
                  <el-button plain type="info" @click="fillDefaultFactorUniverse">沪深10龙头</el-button>
                </div>
                <div class="flex flex-wrap gap-1">
                  <el-tag
                    v-for="c in factorForm.ts_codes"
                    :key="c"
                    closable
                    size="small"
                    @close="factorForm.ts_codes = factorForm.ts_codes.filter((x) => x !== c)"
                  >
                    {{ c }}
                  </el-tag>
                </div>
              </div>
            </el-form-item>
            <el-form-item label="因子与权重">
              <div class="w-full">
                <div v-for="(fw, fi) in factorForm.factors" :key="fi" class="flex gap-1 mb-1 items-center">
                  <el-select v-model="fw.factor_key" style="flex:1" filterable>
                    <el-option
                      v-for="f in factorLibrary"
                      :key="f.key"
                      :label="`${f.label} (${f.source})`"
                      :value="f.key"
                    />
                  </el-select>
                  <el-input-number v-model="fw.weight" :min="-5" :max="5" :step="0.5" style="width:90px" />
                  <el-button v-if="factorForm.factors.length > 1" text type="danger" @click="factorForm.factors.splice(fi, 1)">删</el-button>
                </div>
                <div class="flex items-center gap-2 flex-wrap">
                  <el-button size="small" plain @click="factorForm.factors.push({ factor_key: 'mom_20', weight: 1.0 })">+ 添加因子</el-button>
                  <span class="text-[11px] text-gray-400">正权重越高越优，MAD 去极值标准化</span>
                </div>
              </div>
            </el-form-item>
            <div class="bt-form-grid">
              <el-form-item label="调仓 / 选股">
                <div class="flex gap-1 items-center w-full">
                  <el-input-number v-model="factorForm.rebalance_days" :min="1" :max="60" style="width:72px" />
                  <span class="text-xs text-gray-400">天选</span>
                  <el-input-number v-model="factorForm.top_n" :min="1" :max="20" style="width:72px" />
                  <el-select v-model="factorForm.sizing_mode" style="flex:1">
                    <el-option label="等权" value="equal" />
                    <el-option label="逆波动率" value="inv_vol" />
                  </el-select>
                </div>
              </el-form-item>
              <el-form-item label="ADV参与上限 (%)">
                <el-input-number v-model="factorForm.max_adv_pct_ui" :min="1" :max="100" :step="5" :validate-event="false" placeholder="不限制" style="width:100%" />
              </el-form-item>
            </div>
          </template>

          <div class="bt-form-grid">
            <el-form-item label="开始日期">
              <el-date-picker v-model="form.start_date" type="date" value-format="YYYY-MM-DD" style="width:100%" />
            </el-form-item>
            <el-form-item label="结束日期">
              <el-date-picker v-model="form.end_date" type="date" value-format="YYYY-MM-DD" style="width:100%" />
            </el-form-item>
          </div>

          <el-form-item label="初始资金 (元)">
            <el-input-number
              v-model="form.initial_capital"
              :min="10000"
              :step="10000"
              :controls="false"
              :validate-event="false"
              style="width:100%"
            />
          </el-form-item>

          <div class="bt-submit-row">
            <el-button
              type="primary"
              :loading="running"
              :disabled="running || (backtestMode !== 'factor' && (!strategies.length || !form.strategy_id))"
              @click="runBacktest"
              style="flex:1"
            >
              {{ backtestMode !== 'factor' && !strategies.length ? '请先创建策略' : '运行回测' }}
            </el-button>
            <el-button
              v-if="backtestMode === 'factor'"
              type="success"
              plain
              :loading="rankingFactors"
              @click="runFactorRank"
            >
              今日全市场选股榜
            </el-button>
          </div>
        </el-form>
      </el-card>

      <!-- 右侧：回测表现 KPI + 对抗审查 + 资金曲线 -->
      <el-card class="bt-right-card" shadow="never">
        <template #header>
          <div class="flex items-center justify-between">
            <span class="font-medium">回测表现与资金曲线</span>
            <el-button
              v-if="result"
              size="small"
              type="warning"
              plain
              :loading="critiquing"
              @click="runCritique"
            >
              基金经理对抗审查
            </el-button>
          </div>
        </template>

        <template v-if="result">
          <div class="bt-kpi-grid">
            <div v-for="m in metrics" :key="m.label" class="metric-card">
              <div class="metric-label">{{ m.label }}</div>
              <div :class="['metric-value', m.color]">{{ m.value }}</div>
            </div>
          </div>

          <el-alert
            v-if="critiqueResult"
            :type="critiqueResult.verdict === 'PASS' ? 'success' : critiqueResult.verdict === 'REVISE' ? 'warning' : 'error'"
            :title="`${critiqueResult.verdict_label} · ${critiqueResult.summary}`"
            :closable="false"
            class="mb-3"
          >
            <template #default>
              <div v-for="(iss, idx) in critiqueResult.issues" :key="idx" class="text-xs mt-1">
                <b>[{{ iss.severity }}] {{ iss.title }}</b>：{{ iss.detail }}（建议：{{ iss.fix }}）
              </div>
            </template>
          </el-alert>

          <div ref="equityRef" class="bt-equity-chart" />
        </template>

        <div v-else class="bt-empty-chart">
          <el-empty description="在左侧配置策略与区间，点击「运行回测」后在此查看绩效指标与资金曲线" :image-size="110" />
        </div>
      </el-card>
    </div>

    <!-- 今日开源多因子全市场实时打分选股榜 -->
    <el-row v-if="backtestMode === 'factor' && factorRankResult" :gutter="16" style="margin-top:16px">
      <el-col :span="24">
        <el-card shadow="never">
          <template #header>
            <div class="flex items-center justify-between flex-wrap gap-2">
              <span>
                今日开源多因子综合打分 Top-{{ factorRankResult.items.length }}
                <span class="text-xs text-gray-400 ml-2">
                  基准日 {{ factorRankResult.trade_date || '—' }} · 有效样本 {{ factorRankResult.universe_count }} 只非ST活跃A股（MAD去极值标准化）
                </span>
              </span>
              <el-button size="small" type="primary" plain @click="adoptTopRankedUniverse">
                将 Top-{{ Math.min(10, factorRankResult.items.length) }} 填入回测池
              </el-button>
            </div>
          </template>
          <el-table :data="factorRankResult.items" size="small" border max-height="280" style="width: 100%">
            <el-table-column prop="rank" label="排名" min-width="65" align="center" />
            <el-table-column prop="ts_code" label="代码" min-width="110" />
            <el-table-column prop="name" label="名称" min-width="105" />
            <el-table-column prop="industry" label="行业" min-width="100" />
            <el-table-column label="最新价" min-width="85" align="right">
              <template #default="{ row }">{{ row.close.toFixed(2) }}</template>
            </el-table-column>
            <el-table-column label="涨跌幅" min-width="85" align="right">
              <template #default="{ row }">
                <span v-if="row.pct_chg != null" :class="row.pct_chg >= 0 ? 'text-red-500' : 'text-green-600'">
                  {{ row.pct_chg >= 0 ? '+' : '' }}{{ row.pct_chg.toFixed(2) }}%
                </span>
                <span v-else>—</span>
              </template>
            </el-table-column>
            <el-table-column label="成交额(亿)" min-width="95" align="right">
              <template #default="{ row }">{{ row.amount_yi.toFixed(2) }}</template>
            </el-table-column>
            <el-table-column label="综合Z得分" min-width="105" align="right">
              <template #default="{ row }">
                <el-tag size="small" :type="row.score >= 0 ? 'danger' : 'info'">{{ row.score >= 0 ? '+' : '' }}{{ row.score.toFixed(3) }}</el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <!-- 质量门槛检查 & 研究日志 -->
    <el-row :gutter="16" style="margin-top:16px">
      <el-col v-if="result?.quality_report" :span="10">
        <el-card shadow="never">
          <template #header>
            <div class="flex items-center justify-between gap-2 flex-wrap">
              <span>防过拟合与质量检查</span>
              <div class="flex items-center gap-1.5">
                <el-button
                  v-if="result.config_snapshot?.snapshot_hash && lastTaskId"
                  size="small"
                  plain
                  type="primary"
                  :loading="replaying"
                  @click="runSnapshotReplay"
                >
                  SHA-256 离线复跑校验
                </el-button>
                <el-tag size="small" :type="result.quality_report.passed ? 'success' : 'warning'" effect="dark">
                  {{ result.quality_report.passed ? '全部通过' : '存在风险提示' }}
                </el-tag>
              </div>
            </div>
          </template>
          <div v-if="result.config_snapshot" class="text-xs text-gray-500 mb-2">
            撮合模式：{{ result.config_snapshot.fill_mode === 'next_open' ? '次日开盘撮合 (T+1)' : '当日收盘撮合' }} ·
            最低佣金 {{ result.config_snapshot.min_commission_yuan ?? 5 }} 元 ·
            印花税 {{ ((Number(result.config_snapshot.stamp_duty_rate) || 0.0005) * 1000).toFixed(1) }}‰
            <template v-if="result.quality_report?.deflated_sharpe != null">
              · DSR {{ Number(result.quality_report.deflated_sharpe).toFixed(3) }}
            </template>
            <template v-if="result.quality_report?.avg_positions != null">
              · 平均持仓 {{ result.quality_report.avg_positions }} 只 ({{ result.quality_report.avg_exposure_pct }}% 敞口)
            </template>
            <template v-if="result.config_snapshot?.snapshot_hash">
              · 快照 <code>{{ String(result.config_snapshot.snapshot_hash).slice(0, 12) }}</code>
            </template>
          </div>
          <div v-if="result.quality_report?.capacity_summary?.adv_enabled" class="flex flex-wrap gap-1.5 mb-2">
            <el-tag size="small" type="info" effect="plain">
              ADV 上限 {{ ((result.quality_report.capacity_summary.max_adv_pct || 0) * 100).toFixed(0) }}%
            </el-tag>
            <el-tag size="small" :type="result.quality_report.capacity_summary.deferred_order_count > 0 ? 'warning' : 'success'" effect="plain">
              容量递延 {{ result.quality_report.capacity_summary.deferred_order_count }} 次
            </el-tag>
            <el-tag size="small" effect="plain">
              均值参与率 {{ result.quality_report.capacity_summary.avg_participation_pct }}% · 冲击 {{ result.quality_report.capacity_summary.estimated_impact_cost_bps }} bps
            </el-tag>
          </div>
          <el-alert
            v-if="replayResult"
            :type="replayResult.exact_match ? 'success' : 'warning'"
            :title="`SHA-256 零联网复跑${replayResult.exact_match ? '完全一致' : '存在数值差异'} (${replayResult.snapshot_hash.slice(0, 16)}...)`"
            :description="`原收益 ${replayResult.expected_summary?.total_return}% / 复跑 ${replayResult.replayed_summary?.total_return}% · 笔数 ${replayResult.replayed_summary?.trade_count}`"
            :closable="true"
            class="mb-2"
            @close="replayResult = null"
          />
          <div v-if="result.quality_report?.ips_summary" class="flex flex-wrap gap-1.5 mb-2">
            <el-tag size="small" effect="plain">配权: {{ result.quality_report.ips_summary.sizing_mode }}</el-tag>
            <el-tag
              size="small"
              :type="result.quality_report.ips_summary.single_cap_within_20pct ? 'success' : 'warning'"
              effect="plain"
            >最大单股 {{ result.quality_report.ips_summary.max_single_weight_pct }}% (IPS ≤20%)</el-tag>
            <el-tag
              size="small"
              :type="result.quality_report.ips_summary.drawdown_within_15pct ? 'success' : 'danger'"
              effect="plain"
            >回撤 {{ result.quality_report.ips_summary.max_drawdown_pct }}% (IPS ≤15%)</el-tag>
          </div>
          <el-table :data="result.quality_report.checks ?? []" size="small" border>
            <el-table-column prop="name" label="检查项" min-width="150" />
            <el-table-column label="状态" width="70" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.passed ? 'success' : 'danger'">{{ row.passed ? '通过' : '未过' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="detail" label="详情" min-width="140" />
          </el-table>
        </el-card>
      </el-col>

      <el-col :span="result?.quality_report ? 14 : 24">
        <el-card shadow="never">
          <template #header>
            <div class="flex items-center justify-between">
              <span class="font-medium">研究日志（变体试验记录，防数据窥探）</span>
              <el-button size="small" @click="loadResearchLogs">刷新日志</el-button>
            </div>
          </template>
          <el-table :data="researchLogs" size="small" border max-height="260" style="width: 100%">
            <el-table-column prop="variant_index" label="变体#" width="65" align="center" />
            <el-table-column prop="ts_code" label="标的" min-width="130" show-overflow-tooltip />
            <el-table-column label="区间" width="185">
              <template #default="{ row }">{{ row.start_date }} ~ {{ row.end_date }}</template>
            </el-table-column>
            <el-table-column label="总收益" width="85" align="right">
              <template #default="{ row }">{{ row.total_return != null ? `${Number(row.total_return).toFixed(2)}%` : '--' }}</template>
            </el-table-column>
            <el-table-column label="夏普 / OOS" width="115" align="right">
              <template #default="{ row }">
                {{ row.sharpe_ratio != null ? Number(row.sharpe_ratio).toFixed(2) : '--' }} /
                {{ row.oos_sharpe != null ? Number(row.oos_sharpe).toFixed(2) : '--' }}
              </template>
            </el-table-column>
            <el-table-column label="t 值" width="70" align="right">
              <template #default="{ row }">{{ row.t_stat != null ? Number(row.t_stat).toFixed(2) : '--' }}</template>
            </el-table-column>
            <el-table-column label="质量门槛" width="80" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.passed_quality ? 'success' : 'info'">{{ row.passed_quality ? '通过' : '未过' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="conclusion" label="诊断结论" min-width="240" show-overflow-tooltip />
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <!-- 组合成分股贡献与 BH 多重检验 -->
    <el-row v-if="result?.quality_report?.per_stock_summary?.length" :gutter="16" style="margin-top:16px">
      <el-col :span="24">
        <el-card>
          <template #header>
            <div class="flex items-center justify-between">
              <span>组合成分股归因与 Benjamini-Hochberg 多重检验校正</span>
              <span class="text-xs text-gray-400">
                显著标的 {{ result.quality_report.bh_passed_count ?? 0 }} / {{ result.quality_report.bh_total ?? 0 }}
              </span>
            </div>
          </template>
          <el-table :data="result.quality_report.per_stock_summary" size="small" border max-height="240" style="width: 100%">
            <el-table-column prop="ts_code" label="标的" min-width="120" />
            <el-table-column prop="trade_count" label="成交笔数" min-width="95" align="center" />
            <el-table-column label="胜率" min-width="95" align="right">
              <template #default="{ row }">{{ Number(row.win_rate).toFixed(1) }}%</template>
            </el-table-column>
            <el-table-column label="组合贡献收益" min-width="130" align="right">
              <template #default="{ row }">
                <span :class="row.contribution_pct >= 0 ? 'text-red-500' : 'text-green-600'">
                  {{ row.contribution_pct >= 0 ? '+' : '' }}{{ Number(row.contribution_pct).toFixed(2) }}%
                </span>
              </template>
            </el-table-column>
            <el-table-column label="NW t值" min-width="95" align="right">
              <template #default="{ row }">{{ Number(row.nw_t_stat).toFixed(2) }}</template>
            </el-table-column>
            <el-table-column label="p 值 / BH q 值" min-width="150" align="right">
              <template #default="{ row }">{{ Number(row.p_value).toFixed(3) }} / {{ Number(row.q_value).toFixed(3) }}</template>
            </el-table-column>
            <el-table-column label="BH FDR 显著" min-width="120" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.bh_significant ? 'success' : 'info'">
                  {{ row.bh_significant ? '显著' : '未达标' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <!-- 新建策略弹窗 -->
    <el-dialog v-model="showCreate" title="新建策略" width="420px">
      <el-form :model="newStrategy" label-width="90px" size="small">
        <el-form-item label="策略名称">
          <el-input v-model="newStrategy.name" />
        </el-form-item>
        <el-form-item label="策略类型">
          <el-select v-model="newStrategy.strategy_type" style="width:100%">
            <el-option label="MA双均线" value="ma_cross" />
            <el-option label="MACD" value="macd" />
            <el-option label="RSI" value="rsi" />
            <el-option label="自定义信号" value="custom" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="newStrategy.strategy_type === 'custom'" label="绑定信号">
          <el-select v-model="newStrategy.custom_signal_id" placeholder="选择自定义信号" style="width:100%">
            <el-option v-for="cs in customSignals" :key="cs.id" :label="cs.name" :value="cs.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="newStrategy.description" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="doCreate">创建</el-button>
      </template>
    </el-dialog>

    <!-- 统一自定义信号管理抽屉（选股器 / 回测 / 监控三处共用） -->
    <el-drawer v-model="showSignalDrawer" title="统一自定义信号（选股 / 回测 / 监控共用）" size="600px">
      <div class="mb-3 flex flex-wrap items-center gap-1.5">
        <span class="text-xs text-gray-500">一键模板：</span>
        <el-button
          v-for="tpl in SIGNAL_PRESETS"
          :key="tpl.label"
          size="small"
          plain
          type="primary"
          @click="applySignalPreset(tpl)"
        >{{ tpl.label }}</el-button>
      </div>
      <el-form :model="sigForm" label-width="85px" size="small">
        <el-form-item label="信号名称">
          <el-input v-model="sigForm.name" placeholder="如 海龟20/10突破" />
        </el-form-item>
        <el-form-item label="方向 / 组合">
          <div class="flex gap-2" style="width:100%">
            <el-select v-model="sigForm.direction" style="width:120px">
              <el-option label="偏多 (+1)" :value="1" />
              <el-option label="偏空 (-1)" :value="-1" />
              <el-option label="中性 (0)" :value="0" />
            </el-select>
            <el-select v-model="sigForm.logic" style="width:120px">
              <el-option label="全部满足 (AND)" value="AND" />
              <el-option label="任一满足 (OR)" value="OR" />
            </el-select>
          </div>
        </el-form-item>
        <el-form-item label="入场条件">
          <div class="w-full">
            <div v-for="(c, ci) in sigForm.conditions" :key="ci" class="flex gap-1 mb-1 items-center">
              <el-select v-model="c.field" placeholder="字段" style="width:145px" filterable>
                <el-option v-for="f in signalMetaFields" :key="f.key" :label="`${f.label} (${f.group})`" :value="f.key" />
              </el-select>
              <el-select v-model="c.op" style="width:90px">
                <el-option v-for="op in signalMetaOps" :key="op.key" :label="op.label" :value="op.key" />
              </el-select>
              <el-select v-model="c.right_field" clearable placeholder="或选对比字段" style="width:135px" filterable>
                <el-option v-for="f in signalMetaFields" :key="f.key" :label="f.label" :value="f.key" />
              </el-select>
              <el-input-number v-if="!c.right_field" v-model="c.value" :controls="false" placeholder="阈值" style="width:85px" />
              <el-button v-if="sigForm.conditions.length > 1" text type="danger" @click="sigForm.conditions.splice(ci, 1)">删</el-button>
            </div>
            <el-button size="small" plain @click="sigForm.conditions.push({ field: 'close', op: 'gt', value: null, right_field: null })">
              + 添加入场条件
            </el-button>
          </div>
        </el-form-item>
        <el-form-item label="离场条件">
          <div class="w-full">
            <div v-for="(c, ci) in sigForm.sell_conditions" :key="`sell-${ci}`" class="flex gap-1 mb-1 items-center">
              <el-select v-model="c.field" placeholder="字段" style="width:145px" filterable>
                <el-option v-for="f in signalMetaFields" :key="f.key" :label="`${f.label} (${f.group})`" :value="f.key" />
              </el-select>
              <el-select v-model="c.op" style="width:90px">
                <el-option v-for="op in signalMetaOps" :key="op.key" :label="op.label" :value="op.key" />
              </el-select>
              <el-select v-model="c.right_field" clearable placeholder="或选对比字段" style="width:135px" filterable>
                <el-option v-for="f in signalMetaFields" :key="f.key" :label="f.label" :value="f.key" />
              </el-select>
              <el-input-number v-if="!c.right_field" v-model="c.value" :controls="false" placeholder="阈值" style="width:85px" />
              <el-button text type="danger" @click="sigForm.sell_conditions.splice(ci, 1)">删</el-button>
            </div>
            <div class="flex items-center gap-2">
              <el-button size="small" plain @click="sigForm.sell_conditions.push({ field: 'close', op: 'lt', value: null, right_field: 'donchian_low_10' })">
                + 添加离场条件
              </el-button>
              <span class="text-[11px] text-gray-400">可空；配置后可用于非对称趋势离场（如海龟跌破10日低点卖）</span>
            </div>
          </div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="savingSig" @click="saveCustomSignal">保存自定义信号</el-button>
        </el-form-item>
      </el-form>
      <el-divider />
      <el-table :data="customSignals" size="small" border>
        <el-table-column prop="name" label="信号名称" min-width="130" />
        <el-table-column prop="logic" label="逻辑" width="55" align="center" />
        <el-table-column label="入 / 离场" width="80" align="center">
          <template #default="{ row }">{{ row.conditions?.length ?? 0 }} / {{ row.sell_conditions?.length ?? 0 }}</template>
        </el-table-column>
        <el-table-column label="操作" width="70" align="center">
          <template #default="{ row }">
            <el-button text type="danger" size="small" @click="removeCustomSignal(row.id)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-drawer>

    <!-- AI 策略草稿有界迭代工坊 -->
    <el-drawer v-model="showAiDrawer" title="AI 策略工坊（有界迭代 + 对抗审查）" size="600px">
      <el-form :model="aiForm" label-width="85px" size="small">
        <el-form-item label="策略思路">
          <el-input v-model="aiForm.goal" type="textarea" :rows="2" placeholder="如：放量站上20日均线顺势跟踪，控制回撤不超过15%" />
        </el-form-item>
        <el-form-item label="标的与迭代">
          <div class="flex gap-2 items-center">
            <el-input v-model="aiForm.ts_code" style="width:140px" placeholder="600519.SH" />
            <el-input-number v-model="aiForm.max_rounds" :min="1" :max="4" style="width:110px" />
            <span class="text-xs text-gray-400">轮（最多 4 轮）</span>
          </div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="aiRunning" @click="runAiIterate">开始有界迭代回测</el-button>
        </el-form-item>
      </el-form>
      <template v-if="aiResult">
        <el-alert
          :type="aiResult.critique.verdict === 'PASS' ? 'success' : aiResult.critique.verdict === 'REVISE' ? 'warning' : 'error'"
          :title="`最佳第 R${aiResult.best_round} 轮 · ${aiResult.critique.verdict_label}`"
          :description="aiResult.critique.summary"
          :closable="false"
          class="mb-3"
        />
        <el-table :data="aiResult.rounds" size="small" border class="mb-3">
          <el-table-column prop="round" label="轮" width="45" align="center" />
          <el-table-column prop="hypothesis" label="本轮假设/改动" min-width="150" show-overflow-tooltip />
          <el-table-column label="收益 / 夏普 / OOS" width="145" align="right">
            <template #default="{ row }">
              {{ Number(row.metrics?.total_return ?? 0).toFixed(1) }}% /
              {{ Number(row.metrics?.sharpe_ratio ?? 0).toFixed(2) }} /
              {{ row.quality_report?.oos_sharpe != null ? Number(row.quality_report.oos_sharpe).toFixed(2) : '--' }}
            </template>
          </el-table-column>
          <el-table-column label="门槛" width="60" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="row.passed_quality ? 'success' : 'info'">{{ row.passed_quality ? '过' : '未过' }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
        <div class="flex justify-between items-center">
          <span class="text-xs text-gray-400">{{ aiResult.note }}</span>
          <el-button type="success" size="small" :loading="savingAiDraft" @click="adoptAiDraft">采纳并保存策略</el-button>
        </div>
      </template>
    </el-drawer>

    <!-- Paper / Shadow 模拟盘（5m StockMinute / 1D） -->
    <el-drawer v-model="showPaperDrawer" title="Paper / Shadow 模拟盘（5m StockMinute / 1D）" size="720px">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div class="flex items-center gap-2">
          <el-select v-model="selectedPaperId" placeholder="选择模拟盘账户" size="small" style="width:210px" @change="loadPaperDetail">
            <el-option v-for="acc in paperAccounts" :key="acc.id" :label="`${acc.name} (${acc.bar_freq})`" :value="acc.id" />
          </el-select>
          <el-button size="small" plain @click="showCreatePaper = !showCreatePaper">
            {{ showCreatePaper ? '收起新建' : '+ 新建模拟盘' }}
          </el-button>
        </div>
        <div v-if="selectedPaperId" class="flex flex-wrap items-center gap-1.5">
          <el-radio-group v-model="paperStepFreq" size="small">
            <el-radio-button value="5m">5m 分钟</el-radio-button>
            <el-radio-button value="1D">日线 (1D)</el-radio-button>
          </el-radio-group>
          <el-checkbox v-if="paperDetail?.account.strategy_id" v-model="paperAutoSignal" size="small">策略自动发单</el-checkbox>
          <el-button size="small" type="success" plain :loading="paperSyncingStep" @click="runSyncAndStepPaper">同步5m并结算</el-button>
          <el-button size="small" type="primary" :loading="paperStepping" @click="runPaperStep">推进结算 (Step)</el-button>
        </div>
      </div>

      <el-card v-if="showCreatePaper" shadow="never" class="mb-3">
        <el-form :model="paperCreateForm" label-width="95px" size="small">
          <el-row :gutter="10">
            <el-col :span="12">
              <el-form-item label="账户名称">
                <el-input v-model="paperCreateForm.name" placeholder="例如：5m海龟模拟盘" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="默认频率">
                <el-select v-model="paperCreateForm.bar_freq" style="width:100%">
                  <el-option label="5m (StockMinute 优先)" value="5m" />
                  <el-option label="1D (StockDaily)" value="1D" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="初始资金">
                <el-input-number v-model="paperCreateForm.initial_capital" :min="10000" :step="100000" :validate-event="false" style="width:100%" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="影子基准">
                <el-input v-model="paperCreateForm.shadow_benchmark_code" placeholder="000001.SH" />
              </el-form-item>
            </el-col>
          </el-row>
          <div class="text-right">
            <el-button type="primary" size="small" :loading="paperCreating" @click="doCreatePaperAccount">创建模拟盘</el-button>
          </div>
        </el-form>
      </el-card>

      <template v-if="paperDetail">
        <el-row :gutter="8" class="mb-3">
          <el-col :span="6">
            <div class="metric-card">
              <div class="metric-label">模拟盘净值 (NAV)</div>
              <div class="metric-value text-blue-600">{{ paperDetail.shadow_comparison.latest_paper_nav.toFixed(4) }}</div>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="metric-card">
              <div class="metric-label">影子基准 ({{ paperDetail.shadow_comparison.shadow_benchmark_code }})</div>
              <div class="metric-value">{{ paperDetail.shadow_comparison.latest_shadow_nav != null ? paperDetail.shadow_comparison.latest_shadow_nav.toFixed(4) : '—' }}</div>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="metric-card">
              <div class="metric-label">影子偏离度</div>
              <div :class="['metric-value', paperDetail.shadow_comparison.latest_nav_diff_pct >= 0 ? 'text-red-500' : 'text-green-600']">
                {{ paperDetail.shadow_comparison.latest_nav_diff_pct >= 0 ? '+' : '' }}{{ paperDetail.shadow_comparison.latest_nav_diff_pct.toFixed(2) }}%
              </div>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="metric-card">
              <div class="metric-label">跟踪误差 / 数据源</div>
              <div class="metric-value text-xs leading-tight break-all">
                {{ paperDetail.shadow_comparison.tracking_error_pct.toFixed(2) }}%
                <div class="text-[11px] font-normal text-gray-500 mt-0.5">{{ paperDetail.shadow_comparison.latest_data_source }}</div>
              </div>
            </div>
          </el-col>
        </el-row>

        <el-card shadow="never" class="mb-3">
          <template #header><span class="text-xs font-medium">下达 T+1 模拟委托（当前可用现金 {{ paperDetail.account.cash.toFixed(2) }} 元）</span></template>
          <div class="flex flex-wrap items-center gap-2">
            <el-input v-model="paperOrderForm.ts_code" size="small" placeholder="600519.SH" style="width:115px" />
            <el-select v-model="paperOrderForm.side" size="small" style="width:82px">
              <el-option label="买入" value="buy" />
              <el-option label="卖出" value="sell" />
            </el-select>
            <el-input-number v-model="paperOrderForm.shares" size="small" :min="100" :step="100" :validate-event="false" style="width:115px" />
            <el-input-number v-model="paperOrderForm.fill_price" size="small" :min="0.01" :step="0.5" :validate-event="false" placeholder="自动取最新价" style="width:155px" />
            <el-button size="small" type="primary" :loading="paperOrdering" @click="doPlacePaperOrder">下单成交</el-button>
          </div>
        </el-card>

        <div class="text-xs font-medium mb-1">当前持仓（T+1 可卖校验）</div>
        <el-table :data="paperDetail.positions" size="small" border class="mb-3" max-height="170">
          <el-table-column prop="ts_code" label="代码" width="100" />
          <el-table-column prop="shares" label="总股数" width="85" align="right" />
          <el-table-column prop="available_shares" label="可卖(T+1)" width="90" align="right" />
          <el-table-column label="成本 / 现价" min-width="120" align="right">
            <template #default="{ row }">{{ row.avg_cost.toFixed(2) }} / {{ row.last_price.toFixed(2) }}</template>
          </el-table-column>
          <el-table-column label="浮盈" width="85" align="right">
            <template #default="{ row }">
              <span :class="row.unrealized_pnl_pct >= 0 ? 'text-red-500' : 'text-green-600'">
                {{ row.unrealized_pnl_pct >= 0 ? '+' : '' }}{{ row.unrealized_pnl_pct.toFixed(2) }}%
              </span>
            </template>
          </el-table-column>
        </el-table>

        <div class="text-xs font-medium mb-1">近期委托与影子净值日志</div>
        <el-table :data="paperDetail.nav_logs.slice().reverse()" size="small" border max-height="180">
          <el-table-column prop="snap_time" label="结算时间" min-width="145" show-overflow-tooltip />
          <el-table-column prop="bar_freq" label="频率" width="60" align="center" />
          <el-table-column prop="data_source" label="数据源" width="135" />
          <el-table-column label="Paper / Shadow" width="135" align="right">
            <template #default="{ row }">{{ row.paper_nav.toFixed(4) }} / {{ row.shadow_nav != null ? row.shadow_nav.toFixed(4) : '—' }}</template>
          </el-table-column>
          <el-table-column label="偏离%" width="80" align="right">
            <template #default="{ row }">{{ row.nav_diff_pct != null ? row.nav_diff_pct.toFixed(2) : '—' }}</template>
          </el-table-column>
        </el-table>
      </template>
      <el-empty v-else description="点击「+ 新建模拟盘」开启 5m / 1D Paper/Shadow 仿真对照" />
    </el-drawer>

    <TradePlanDrawer v-model="showPlanDrawer" />
  </div>
</template>

<script setup lang="ts">
  import { ref, reactive, computed, onMounted, onUnmounted, nextTick } from 'vue'
  import * as echarts from 'echarts/core'
  import { LineChart } from 'echarts/charts'
  import { GridComponent, TooltipComponent } from 'echarts/components'
  import { CanvasRenderer } from 'echarts/renderers'
  import {
    aiCritiqueBacktest,
    aiIterateStrategy,
    createCustomSignal,
    createPaperAccount,
    createStrategy,
    deleteCustomSignal,
    evaluateStrategyDecay,
    fetchBacktestResult,
    fetchCustomSignalMeta,
    fetchCustomSignals,
    fetchFactorLibrary,
    fetchPaperAccountDetail,
    fetchPaperAccounts,
    fetchResearchLogs,
    fetchStrategies,
    fetchStrategyDefaults,
    placePaperOrder,
    replayBacktestSnapshot,
    resetStrategyHealth,
    stepPaperAccount,
    submitBacktest,
    submitFactorPortfolioBacktest,
    submitFactorRank,
    submitPortfolioBacktest,
    syncAndStepPaperAccount,
    type AiCritiqueResult,
    type AiIterateResult,
    type AlphaFactorMetaItem,
    type AlphaPortfolioPreset,
    type BacktestResult,
    type CustomSignal,
    type CustomSignalCondition,
    type CustomSignalMetaField,
    type FactorRankResult,
    type PaperAccountDetail,
    type PaperAccountItem,
    type ResearchLog,
    type SnapshotReplayResult,
    type Strategy
  } from '@/api/quant'
  import { ElMessage } from 'element-plus'
  import TradePlanDrawer from '../components/TradePlanDrawer.vue'

  echarts.use([LineChart, GridComponent, TooltipComponent, CanvasRenderer])
  defineOptions({ name: 'Backtest' })

  const strategies = ref<Strategy[]>([])
  const currentStrategy = ref<Strategy | null>(null)
  const decayLoadingId = ref<number | null>(null)
  const running = ref(false)
  const creating = ref(false)
  const showCreate = ref(false)
  const showSignalDrawer = ref(false)
  const showAiDrawer = ref(false)
  const savingSig = ref(false)
  const aiRunning = ref(false)
  const savingAiDraft = ref(false)
  const critiquing = ref(false)
  const result = ref<BacktestResult | null>(null)
  const lastTaskId = ref<number | null>(null)
  const critiqueResult = ref<AiCritiqueResult | null>(null)
  const replaying = ref(false)
  const replayResult = ref<SnapshotReplayResult | null>(null)
  const showPaperDrawer = ref(false)
  const showPlanDrawer = ref(false)
  const showCreatePaper = ref(false)
  const paperCreating = ref(false)
  const paperOrdering = ref(false)
  const paperStepping = ref(false)
  const paperSyncingStep = ref(false)
  const paperAutoSignal = ref(false)
  const paperAccounts = ref<PaperAccountItem[]>([])
  const selectedPaperId = ref<number | null>(null)
  const paperDetail = ref<PaperAccountDetail | null>(null)
  const paperStepFreq = ref<'5m' | '1D'>('5m')
  const paperCreateForm = reactive({
    name: '',
    bar_freq: '5m' as '5m' | '1D',
    initial_capital: 1_000_000,
    shadow_benchmark_code: '000001.SH',
  })
  const paperOrderForm = reactive({
    ts_code: '600519.SH',
    side: 'buy' as 'buy' | 'sell',
    shares: 100,
    fill_price: null as number | null,
  })
  const researchLogs = ref<ResearchLog[]>([])
  const customSignals = ref<CustomSignal[]>([])
  const signalMetaFields = ref<CustomSignalMetaField[]>([])
  const signalMetaOps = ref<{ key: string; label: string }[]>([])
  const aiResult = ref<AiIterateResult | null>(null)
  const equityRef = ref<HTMLDivElement>()

  const typeMap: Record<string, 'success' | 'primary' | 'warning' | 'info' | 'danger'> = {
    ma_cross: 'success', macd: 'primary', rsi: 'warning', custom: 'danger', multi_factor: 'primary'
  }

  const backtestMode = ref<'single' | 'portfolio' | 'factor'>('single')
  const portfolioInput = ref('')
  const portfolioForm = reactive({
    ts_codes: ['600519.SH', '000858.SZ', '300750.SZ'],
    max_positions: 10,
    max_exposure_pct: 95,
    sizing_mode: 'equal' as 'equal' | 'score' | 'inv_vol',
    hold_days: null as number | null,
    max_adv_pct_ui: null as number | null,
  })

  const factorLibrary = ref<AlphaFactorMetaItem[]>([])
  const factorPresets = ref<AlphaPortfolioPreset[]>([])
  const factorCodeInput = ref('')
  const rankingFactors = ref(false)
  const factorRankResult = ref<FactorRankResult | null>(null)
  const factorForm = reactive({
    ts_codes: ['600519.SH', '000858.SZ', '300750.SZ', '601318.SH', '600036.SH', '002594.SZ'],
    factors: [
      { factor_key: 'alpha_006', weight: 1.0 },
      { factor_key: 'alpha_012', weight: 1.0 },
      { factor_key: 'vol_20', weight: -0.5 },
    ] as { factor_key: string; weight: number }[],
    rebalance_days: 5,
    top_n: 3,
    sizing_mode: 'equal' as 'equal' | 'inv_vol',
    max_adv_pct_ui: null as number | null,
  })

  function parseStockCodes(rawStr: string, target: string[], limit: number) {
    const parts = rawStr
      .split(/[,，\s]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean)
    for (const raw of parts) {
      const code = raw.includes('.')
        ? raw
        : raw.startsWith('6') || raw.startsWith('9')
          ? `${raw}.SH`
          : raw.startsWith('8') || raw.startsWith('4') || raw.startsWith('92')
            ? `${raw}.BJ`
            : `${raw}.SZ`
      if (!target.includes(code) && target.length < limit) {
        target.push(code)
      }
    }
  }

  function addPortfolioCodes() {
    parseStockCodes(portfolioInput.value, portfolioForm.ts_codes, 20)
    portfolioInput.value = ''
  }

  function addFactorCodes() {
    parseStockCodes(factorCodeInput.value, factorForm.ts_codes, 50)
    factorCodeInput.value = ''
  }

  function fillDefaultFactorUniverse() {
    factorForm.ts_codes = [
      '600519.SH', '000858.SZ', '300750.SZ', '601318.SH', '600036.SH',
      '002594.SZ', '600900.SH', '000333.SZ', '601138.SH', '688981.SH',
    ]
  }

  function applyFactorPreset(preset: AlphaPortfolioPreset) {
    factorForm.rebalance_days = preset.rebalance_days
    factorForm.top_n = preset.top_n
    factorForm.sizing_mode = preset.sizing_mode
    factorForm.factors = preset.factors.map((f) => ({ ...f }))
  }

  async function runFactorRank() {
    if (!factorForm.factors.length) {
      ElMessage.warning('请至少选择 1 个开源因子')
      return
    }
    rankingFactors.value = true
    try {
      factorRankResult.value = await submitFactorRank({
        factors: factorForm.factors,
        top_n: 20,
        min_amount_yi: 0.5,
        exclude_st: true,
      })
      if (!factorRankResult.value?.items?.length) {
        ElMessage.info(factorRankResult.value?.note || '暂无符合条件标的')
      }
    } finally {
      rankingFactors.value = false
    }
  }

  function adoptTopRankedUniverse() {
    const items = factorRankResult.value?.items ?? []
    if (!items.length) return
    factorForm.ts_codes = items.slice(0, 10).map((it) => it.ts_code)
    ElMessage.success(`已将排名前 ${factorForm.ts_codes.length} 只标的一键填入候选池`)
  }

  const form = reactive({
    strategy_id: null as number | null,
    ts_code: '600519.SH',
    start_date: '2025-01-01',
    end_date: '2026-12-18',
    initial_capital: 1000000
  })

  const newStrategy = reactive({
    name: '',
    strategy_type: 'ma_cross',
    description: '',
    custom_signal_id: null as number | null
  })

  const sigForm = reactive({
    name: '',
    direction: 1,
    logic: 'AND' as 'AND' | 'OR',
    conditions: [{ field: 'close', op: 'gt', value: null as number | null, right_field: 'ma20' as string | null }] as CustomSignalCondition[],
    sell_conditions: [] as CustomSignalCondition[],
  })

  const SIGNAL_PRESETS: {
    label: string
    name: string
    logic: 'AND' | 'OR'
    conditions: CustomSignalCondition[]
    sell_conditions: CustomSignalCondition[]
  }[] = [
    {
      label: '海龟20/10通道突破',
      name: '海龟20日突破_ADX过滤',
      logic: 'AND',
      conditions: [
        { field: 'close', op: 'gt', value: null, right_field: 'donchian_high_20' },
        { field: 'adx14', op: 'gt', value: 25, right_field: null },
      ],
      sell_conditions: [
        { field: 'close', op: 'lt', value: null, right_field: 'donchian_low_10' },
      ],
    },
    {
      label: 'ADX+均线多头',
      name: '均线多头排列_ADX确认',
      logic: 'AND',
      conditions: [
        { field: 'ma_bull_fan', op: 'eq', value: 1, right_field: null },
        { field: 'adx14', op: 'gte', value: 25, right_field: null },
        { field: 'vol_ratio_20', op: 'gte', value: 1.2, right_field: null },
      ],
      sell_conditions: [
        { field: 'close', op: 'lt', value: null, right_field: 'ma20' },
      ],
    },
    {
      label: '布林挤压突破',
      name: '布林极窄挤压_ATR扩张突破',
      logic: 'AND',
      conditions: [
        { field: 'boll_width_120_pctile', op: 'lte', value: 20, right_field: null },
        { field: 'close', op: 'gt', value: null, right_field: 'boll_upper' },
        { field: 'atr_expand_pct', op: 'gte', value: 20, right_field: null },
      ],
      sell_conditions: [
        { field: 'close', op: 'lt', value: null, right_field: 'boll_mid' },
      ],
    },
    {
      label: 'EMA55/144顺势回踩',
      name: 'EMA55_144多头回踩',
      logic: 'AND',
      conditions: [
        { field: 'ema55', op: 'gt', value: null, right_field: 'ema144' },
        { field: 'close', op: 'gt', value: null, right_field: 'ema55' },
        { field: 'close', op: 'lte', value: null, right_field: 'ma10' },
      ],
      sell_conditions: [
        { field: 'close', op: 'lt', value: null, right_field: 'ema55' },
      ],
    },
    {
      label: '向上跳空回踩不破',
      name: '向上跳空缺口回踩支撑',
      logic: 'AND',
      conditions: [
        { field: 'up_gap_hold', op: 'eq', value: 1, right_field: null },
        { field: 'close_in_range', op: 'gte', value: 40, right_field: null },
      ],
      sell_conditions: [
        { field: 'close', op: 'lt', value: null, right_field: 'up_gap_lower' },
      ],
    },
    {
      label: 'MACD/RSI底背离',
      name: '底背离低吸反转',
      logic: 'OR',
      conditions: [
        { field: 'macd_bull_div', op: 'eq', value: 1, right_field: null },
        { field: 'rsi_bull_div', op: 'eq', value: 1, right_field: null },
      ],
      sell_conditions: [
        { field: 'rsi14', op: 'gte', value: 70, right_field: null },
        { field: 'close', op: 'lt', value: null, right_field: 'donchian_low_10' },
      ],
    },
  ]

  function applySignalPreset(tpl: (typeof SIGNAL_PRESETS)[number]) {
    sigForm.name = tpl.name
    sigForm.direction = 1
    sigForm.logic = tpl.logic
    sigForm.conditions = tpl.conditions.map((c) => ({ ...c }))
    sigForm.sell_conditions = tpl.sell_conditions.map((c) => ({ ...c }))
  }

  const aiForm = reactive({
    goal: '放量突破20日均线顺势跟踪，控制回撤',
    ts_code: '600519.SH',
    max_rounds: 3
  })

  const metrics = computed(() => {
    const r = result.value
    if (!r) return []
    return [
      { label: '总收益率', value: `${r.total_return?.toFixed(2)}%`, color: (r.total_return ?? 0) >= 0 ? 'text-red-500' : 'text-green-500' },
      { label: '年化收益', value: `${r.annual_return?.toFixed(2)}%`, color: (r.annual_return ?? 0) >= 0 ? 'text-red-500' : 'text-green-500' },
      { label: '夏普比率', value: r.sharpe_ratio?.toFixed(3) ?? '—', color: 'text-blue-500' },
      { label: '最大回撤', value: `${r.max_drawdown?.toFixed(2)}%`, color: 'text-red-400' },
      { label: '胜率', value: `${r.win_rate?.toFixed(2)}%`, color: 'text-yellow-500' },
      { label: '交易次数', value: r.trade_count ?? '—', color: '' },
      { label: 'Calmar', value: r.calmar_ratio != null ? Number(r.calmar_ratio).toFixed(2) : '—', color: 'text-blue-500' },
      { label: 'NW t值', value: r.quality_report?.newey_west_t_stat != null ? Number(r.quality_report.newey_west_t_stat).toFixed(2) : (r.t_stat != null ? Number(r.t_stat).toFixed(2) : '—'), color: (Number(r.quality_report?.newey_west_t_stat ?? r.t_stat) || 0) >= 2 ? 'text-green-500' : '' },
      { label: '最长水下(天)', value: r.max_underwater_days ?? '—', color: '' }
    ]
  })

  async function loadResearchLogs() {
    try {
      const res = await fetchResearchLogs({ strategy_id: form.strategy_id ?? undefined, limit: 30 })
      researchLogs.value = Array.isArray(res) ? res : []
    } catch {
      researchLogs.value = []
    }
  }

  async function loadStrategies() {
    const res = await fetchStrategies()
    strategies.value = Array.isArray(res) ? res : []
    if (!form.strategy_id && strategies.value.length > 0) {
      form.strategy_id = strategies.value[0].id
      currentStrategy.value = strategies.value[0]
    }
  }

  function decayLabel(st?: string) {
    const map: Record<string, string> = {
      active: '正常',
      monitoring: '衰减观察',
      decayed: '已衰减',
      disabled: '已停用',
    }
    return map[st || 'active'] || '正常'
  }

  function decayTagType(st?: string): 'success' | 'warning' | 'danger' | 'info' {
    if (st === 'monitoring') return 'warning'
    if (st === 'decayed' || st === 'disabled') return 'danger'
    return 'success'
  }

  async function runDecayEval(strategyId: number) {
    decayLoadingId.value = strategyId
    try {
      const res = await evaluateStrategyDecay(strategyId)
      ElMessage.success(`${res.health_label || res.next_state}：${res.reason}`)
      await loadStrategies()
    } finally {
      decayLoadingId.value = null
    }
  }

  async function runDecayReset(strategyId: number) {
    await resetStrategyHealth(strategyId)
    ElMessage.success('策略已人工核查并重置为运行正常')
    await loadStrategies()
  }

  async function runSnapshotReplay() {
    if (!lastTaskId.value) return
    replaying.value = true
    try {
      replayResult.value = await replayBacktestSnapshot(lastTaskId.value)
      ElMessage.success(replayResult.value.exact_match ? 'SHA-256 离线复跑完全一致' : 'SHA-256 验证完成')
    } finally {
      replaying.value = false
    }
  }

  async function openPaperDrawer() {
    showPaperDrawer.value = true
    await loadPaperAccounts()
  }

  async function loadPaperAccounts() {
    try {
      const list = await fetchPaperAccounts()
      paperAccounts.value = Array.isArray(list) ? list : []
      if (paperAccounts.value.length && !selectedPaperId.value) {
        selectedPaperId.value = paperAccounts.value[0].id
      }
      if (selectedPaperId.value) {
        await loadPaperDetail()
      }
    } catch {
      paperAccounts.value = []
    }
  }

  async function loadPaperDetail() {
    if (!selectedPaperId.value) return
    paperDetail.value = await fetchPaperAccountDetail(selectedPaperId.value)
    paperStepFreq.value = paperDetail.value.account.bar_freq
  }

  async function doCreatePaperAccount() {
    if (!paperCreateForm.name.trim()) {
      ElMessage.warning('请填写模拟盘账户名称')
      return
    }
    paperCreating.value = true
    try {
      const created = await createPaperAccount({
        name: paperCreateForm.name.trim(),
        bar_freq: paperCreateForm.bar_freq,
        initial_capital: paperCreateForm.initial_capital,
        strategy_id: form.strategy_id,
        shadow_benchmark_code: paperCreateForm.shadow_benchmark_code,
        universe: portfolioForm.ts_codes,
      })
      ElMessage.success('模拟盘创建成功')
      showCreatePaper.value = false
      paperCreateForm.name = ''
      await loadPaperAccounts()
      selectedPaperId.value = created.id
      await loadPaperDetail()
    } finally {
      paperCreating.value = false
    }
  }

  async function doPlacePaperOrder() {
    if (!selectedPaperId.value || !paperOrderForm.ts_code.trim()) return
    paperOrdering.value = true
    try {
      await placePaperOrder(selectedPaperId.value, {
        ts_code: paperOrderForm.ts_code.trim(),
        side: paperOrderForm.side,
        shares: paperOrderForm.shares,
        fill_price: paperOrderForm.fill_price,
      })
      ElMessage.success('模拟委托已成交')
      await loadPaperDetail()
    } finally {
      paperOrdering.value = false
    }
  }

  async function runPaperStep() {
    if (!selectedPaperId.value) return
    paperStepping.value = true
    try {
      const res = await stepPaperAccount(selectedPaperId.value, {
        bar_freq: paperStepFreq.value,
        auto_signal: paperAutoSignal.value,
      })
      ElMessage.success(`结算完成 (${res.data_source}) · 净值 ${Number(res.paper_nav).toFixed(4)}`)
      await loadPaperDetail()
    } finally {
      paperStepping.value = false
    }
  }

  async function runSyncAndStepPaper() {
    if (!selectedPaperId.value) return
    paperSyncingStep.value = true
    try {
      const res = await syncAndStepPaperAccount(selectedPaperId.value, {
        auto_signal: paperAutoSignal.value,
        limit: 96,
      })
      const synced = res?.sync_summary?.codes_synced ?? 0
      const inserted = res?.sync_summary?.total_inserted ?? 0
      const st = res?.steps?.[0]
      ElMessage.success(
        `同步 ${synced} 标的(${inserted}条5m) · ${st?.data_source || '5m'} · 净值 ${Number(st?.paper_nav ?? 1).toFixed(4)}`,
      )
      await loadPaperDetail()
    } finally {
      paperSyncingStep.value = false
    }
  }

  async function doCreate() {
    if (!newStrategy.name) return
    creating.value = true
    try {
      const params =
        newStrategy.strategy_type === 'custom' && newStrategy.custom_signal_id
          ? { custom_signal_id: newStrategy.custom_signal_id }
          : undefined
      await createStrategy({
        name: newStrategy.name,
        strategy_type: newStrategy.strategy_type,
        description: newStrategy.description || undefined,
        params
      })
      ElMessage.success('策略创建成功')
      showCreate.value = false
      await loadStrategies()
    } finally {
      creating.value = false
    }
  }

  async function loadCustomSignals() {
    try {
      const [list, meta] = await Promise.all([fetchCustomSignals(), fetchCustomSignalMeta()])
      customSignals.value = Array.isArray(list) ? list : []
      signalMetaFields.value = meta?.fields ?? []
      signalMetaOps.value = meta?.ops ?? []
    } catch {
      // ignore
    }
  }

  async function saveCustomSignal() {
    if (!sigForm.name.trim()) {
      ElMessage.warning('请填写信号名称')
      return
    }
    savingSig.value = true
    try {
      await createCustomSignal({
        name: sigForm.name.trim(),
        direction: sigForm.direction,
        logic: sigForm.logic,
        conditions: sigForm.conditions,
        sell_conditions: sigForm.sell_conditions.length ? sigForm.sell_conditions : undefined,
      })
      ElMessage.success('自定义信号已保存，可在选股器、回测与监控中共用')
      sigForm.name = ''
      sigForm.sell_conditions = []
      await loadCustomSignals()
    } finally {
      savingSig.value = false
    }
  }

  async function removeCustomSignal(id: number) {
    await deleteCustomSignal(id)
    ElMessage.success('已删除')
    await loadCustomSignals()
  }

  async function runAiIterate() {
    if (!aiForm.goal.trim() || !aiForm.ts_code.trim()) {
      ElMessage.warning('请填写研究目标与回测标的')
      return
    }
    aiRunning.value = true
    aiResult.value = null
    try {
      aiResult.value = await aiIterateStrategy({
        goal: aiForm.goal.trim(),
        ts_code: aiForm.ts_code.trim(),
        start_date: form.start_date,
        end_date: form.end_date,
        max_rounds: aiForm.max_rounds,
        initial_capital: form.initial_capital
      })
    } finally {
      aiRunning.value = false
    }
  }

  async function adoptAiDraft() {
    if (!aiResult.value) return
    savingAiDraft.value = true
    try {
      const d = aiResult.value.best_draft
      const saved = await createStrategy({
        name: `${d.name}_${Date.now().toString().slice(-4)}`,
        strategy_type: d.strategy_type,
        description: d.description,
        params: d.params
      })
      ElMessage.success('已保存为正式策略草稿')
      showAiDrawer.value = false
      await loadStrategies()
      form.strategy_id = saved.id
    } finally {
      savingAiDraft.value = false
    }
  }

  async function runCritique() {
    if (!lastTaskId.value) return
    critiquing.value = true
    try {
      critiqueResult.value = await aiCritiqueBacktest(lastTaskId.value)
    } finally {
      critiquing.value = false
    }
  }

  async function runBacktest() {
    if (backtestMode.value !== 'factor' && !form.strategy_id) {
      ElMessage.warning('请先选择策略')
      return
    }
    if (backtestMode.value === 'single' && !form.ts_code) {
      ElMessage.warning('请输入股票代码')
      return
    }
    if (backtestMode.value === 'portfolio' && portfolioForm.ts_codes.length < 2) {
      ElMessage.warning('组合回测至少需要 2 只标的')
      return
    }
    if (backtestMode.value === 'factor') {
      if (factorForm.ts_codes.length < 3) {
        ElMessage.warning('多因子轮动至少需要 3 只候选标的')
        return
      }
      if (!factorForm.factors.length) {
        ElMessage.warning('请至少选择 1 个开源因子')
        return
      }
    }
    running.value = true
    result.value = null
    critiqueResult.value = null
    replayResult.value = null
    lastTaskId.value = null
    try {
      const task = backtestMode.value === 'factor'
        ? await submitFactorPortfolioBacktest({
            strategy_id: form.strategy_id,
            ts_codes: factorForm.ts_codes,
            factors: factorForm.factors,
            rebalance_days: factorForm.rebalance_days,
            top_n: factorForm.top_n,
            sizing_mode: factorForm.sizing_mode,
            start_date: form.start_date,
            end_date: form.end_date,
            initial_capital: form.initial_capital,
            max_adv_pct: factorForm.max_adv_pct_ui ? factorForm.max_adv_pct_ui / 100 : null,
          })
        : backtestMode.value === 'portfolio'
        ? await submitPortfolioBacktest({
            strategy_id: form.strategy_id!,
            ts_codes: portfolioForm.ts_codes,
            start_date: form.start_date,
            end_date: form.end_date,
            initial_capital: form.initial_capital,
            max_positions: portfolioForm.max_positions,
            max_total_exposure: portfolioForm.max_exposure_pct / 100,
            sizing_mode: portfolioForm.sizing_mode,
            hold_days: portfolioForm.hold_days || null,
            max_adv_pct: portfolioForm.max_adv_pct_ui ? portfolioForm.max_adv_pct_ui / 100 : null,
          })
        : await submitBacktest({
            strategy_id: form.strategy_id!,
            ts_code: form.ts_code,
            start_date: form.start_date,
            end_date: form.end_date,
            initial_capital: form.initial_capital
          })
      if (task.status === 'done') {
        lastTaskId.value = task.id
        result.value = await fetchBacktestResult(task.id)
        await loadResearchLogs()
        await nextTick()
        renderEquityCurve()
        ElMessage.success('回测完成')
      } else {
        ElMessage.error(task.error_msg ?? '回测失败')
      }
    } finally {
      running.value = false
    }
  }

  let equityChart: echarts.ECharts | null = null
  let equityRo: ResizeObserver | null = null

  function renderEquityCurve() {
    if (!equityRef.value || !result.value?.equity_curve) return
    if (equityChart) {
      equityChart.dispose()
      equityChart = null
    }
    equityChart = echarts.init(equityRef.value)
    if (!equityRo) {
      equityRo = new ResizeObserver(() => equityChart?.resize())
      equityRo.observe(equityRef.value)
    }
    const curve = result.value.equity_curve
    equityChart.setOption({
      tooltip: { trigger: 'axis' },
      grid: { left: 56, right: 20, top: 20, bottom: 28 },
      xAxis: { type: 'category', data: curve.map((p) => p.date), axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', scale: true },
      series: [{
        type: 'line', data: curve.map((p) => p.equity),
        smooth: true, lineStyle: { width: 2 },
        areaStyle: { opacity: 0.12 }, symbol: 'none'
      }]
    })
  }

  async function loadStrategyDefaults() {
    try {
      const cfg = await fetchStrategyDefaults()
      const cap = Number(cfg?.initial_capital)
      if (Number.isFinite(cap) && cap >= 10000) form.initial_capital = cap
      const rounds = Number(cfg?.ai_max_rounds)
      if (Number.isFinite(rounds)) aiForm.max_rounds = Math.min(4, Math.max(1, rounds))
    } catch {
      // ignore if user lacks permission or fallback cleanly
    }
  }

  async function loadFactorLibraryData() {
    try {
      const lib = await fetchFactorLibrary()
      factorLibrary.value = lib?.factors ?? []
      factorPresets.value = lib?.presets ?? []
    } catch {
      // ignore
    }
  }

  onMounted(() => {
    loadStrategyDefaults()
    loadStrategies()
    loadResearchLogs()
    loadCustomSignals()
    loadFactorLibraryData()
  })
  onUnmounted(() => {
    equityRo?.disconnect()
    equityRo = null
    if (equityChart) {
      equityChart.dispose()
      equityChart = null
    }
  })
</script>

<style scoped lang="scss">
  .backtest-page {
    padding: 16px;
    display: flex;
    flex-direction: column;
  }
  .backtest-page :deep(.el-scrollbar__view) {
    width: 100%;
  }

  .bt-topbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 16px;
    margin-bottom: 16px;
  }
  .bt-topbar-left {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
  }
  .bt-topbar-title {
    font-size: 15px;
    font-weight: 700;
    color: var(--el-text-color-primary);
  }
  .bt-topbar-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }

  .bt-workspace {
    display: grid;
    grid-template-columns: minmax(390px, 460px) 1fr;
    gap: 16px;
    align-items: stretch;
  }
  @media (max-width: 1120px) {
    .bt-workspace {
      grid-template-columns: 1fr;
    }
  }

  .bt-left-card,
  .bt-right-card {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .bt-left-card :deep(.el-card__body),
  .bt-right-card :deep(.el-card__body) {
    flex: 1;
    display: flex;
    flex-direction: column;
  }

  .bt-strategy-list {
    max-height: 196px;
    overflow-y: auto;
    padding-right: 2px;
  }
  .strategy-item {
    padding: 9px 12px;
    border-radius: 8px;
    cursor: pointer;
    margin-bottom: 8px;
    border: 1px solid var(--el-border-color-lighter);
    transition: border-color 0.15s, background-color 0.15s;
    &:last-child { margin-bottom: 0; }
    &:hover { border-color: var(--el-color-primary-light-5); }
    &.active { border-color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
  }

  .bt-form {
    flex: 1;
    display: flex;
    flex-direction: column;
  }
  .bt-form :deep(.el-form-item) {
    margin-bottom: 12px;
  }
  .bt-form :deep(.el-form-item__label) {
    padding-bottom: 4px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .bt-form-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  @media (max-width: 560px) {
    .bt-form-grid {
      grid-template-columns: 1fr;
    }
  }
  .bt-submit-row {
    margin-top: auto;
    padding-top: 6px;
    display: flex;
    gap: 8px;
  }

  .bt-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: 8px;
    margin-bottom: 12px;
  }
  .bt-equity-chart {
    width: 100%;
    flex: 1;
    min-height: 320px;
  }
  .bt-empty-chart {
    flex: 1;
    min-height: 320px;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .metric-card {
    background: var(--el-fill-color-light);
    border-radius: 8px;
    padding: 10px 12px;
    text-align: center;
  }
  .metric-label { font-size: 11px; color: var(--el-text-color-secondary); }
  .metric-value { font-size: 16px; font-weight: bold; margin-top: 4px; }
</style>
