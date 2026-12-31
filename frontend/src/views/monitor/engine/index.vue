<template>
  <div class="engine-page">
    <el-card shadow="never">
      <div class="toolbar">
        <el-date-picker
          v-model="tradeDate"
          type="date"
          value-format="YYYYMMDD"
          placeholder="默认最近一个已收盘的交易日"
          clearable
          style="width: 240px"
        />
        <el-button type="primary" :loading="scanning" @click="loadScan">评估</el-button>
        <el-button :loading="running" @click="handleRun">执行并通知</el-button>
        <el-button :icon="RefreshRight" @click="reloadAll">刷新</el-button>
        <span class="hint">
          收盘后按日线、涨跌停与龙虎榜单评估监控池里的标的。分级结论由程序按信号权重汇总，权重是经验值；
          <span class="excluded-tag">红底</span>的信号表示本地历史（近 {{ catalog?.support_days ?? 250 }} 个交易日）不支持它的方向，只列出、不计分。不构成买卖建议。
        </span>
      </div>
    </el-card>

    <el-card shadow="never" class="mt-3">
      <el-tabs v-model="tab">
        <!-- 收盘评估 -->
        <el-tab-pane label="收盘评估" name="scan">
          <el-alert v-if="scan?.skipped" type="info" :closable="false" show-icon class="mb-3"
                    :title="scan.skipped" description="先在「监控池」里加入要跟踪的标的。" />
          <template v-else-if="scan">
            <el-alert v-if="scan.phase_change" type="warning" :closable="false" show-icon class="mb-3"
                      :title="`市场情绪阶段切换：${scan.phase_change.from} → ${scan.phase_change.to}（${scan.phase_change.prev_score.toFixed(1)} → ${scan.phase_change.score.toFixed(1)}）`" />
            <div class="scan-meta">
              <span class="muted">{{ scan.trade_date }} · {{ scan.context || '当日没有情绪快照' }}</span>
              <span class="grades">
                <el-tag v-for="grade in GRADES" :key="grade" :type="gradeType(grade)" effect="plain" size="small" class="chip">
                  {{ grade }} {{ gradeCount(grade) }}
                </el-tag>
              </span>
            </div>
            <el-table :data="scan.findings" border v-loading="scanning" :row-key="(row: Finding) => row.ts_code">
              <el-table-column type="expand">
                <template #default="{ row }">
                  <div class="reasons">
                    <div v-for="(reason, index) in row.reasons" :key="index">· {{ reason }}</div>
                    <div v-if="row.rule_hits.length" class="hits">
                      规则命中：
                      <el-tag v-for="hit in row.rule_hits" :key="hit.rule_id" size="small" :type="levelType(hit.level)" effect="plain" class="chip">
                        {{ hit.title }}
                      </el-tag>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="标的" min-width="150">
                <template #default="{ row }">
                  <div class="stock-name">{{ row.name }}</div>
                  <div class="muted">{{ row.ts_code }}</div>
                </template>
              </el-table-column>
              <el-table-column label="类型" width="80" align="center">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.kind === 'position' ? 'warning' : 'info'" effect="plain">
                    {{ row.kind === 'position' ? '持仓' : '自选' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="分级" width="84" align="center">
                <template #default="{ row }">
                  <el-tag size="small" :type="gradeType(row.grade)" effect="dark">{{ row.grade }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="净分" width="76" align="center">
                <template #default="{ row }">
                  <span :class="signedClass(row.net)">{{ signed(row.net, 1) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="收盘" width="96" align="right">
                <template #default="{ row }">{{ row.close !== null ? row.close.toFixed(2) : '—' }}</template>
              </el-table-column>
              <el-table-column label="涨跌幅" width="90" align="right">
                <template #default="{ row }">
                  <span :class="signedClass(row.pct_chg)">{{ signed(row.pct_chg, 2, '%') }}</span>
                </template>
              </el-table-column>
              <el-table-column label="60 日位置" width="150">
                <template #default="{ row }">
                  <el-progress v-if="row.position_60 !== null" :percentage="row.position_60" :stroke-width="8" />
                  <span v-else class="muted">—</span>
                </template>
              </el-table-column>
              <el-table-column label="浮动盈亏" width="96" align="right">
                <template #default="{ row }">
                  <span v-if="row.pnl_pct !== null" :class="signedClass(row.pnl_pct)">{{ signed(row.pnl_pct, 2, '%') }}</span>
                  <span v-else class="muted">—</span>
                </template>
              </el-table-column>
              <el-table-column label="触发的信号" min-width="240">
                <template #default="{ row }">
                  <el-tag
                    v-for="(value, key) in row.signals"
                    :key="key"
                    size="small"
                    :type="row.excluded?.includes(String(key)) ? 'danger' : 'info'"
                    :effect="row.excluded?.includes(String(key)) ? 'dark' : 'plain'"
                    :class="{ excluded: row.excluded?.includes(String(key)) }"
                    class="chip"
                  >
                    {{ signalName(String(key)) }}<span v-if="value && value !== '触发'" class="muted"> {{ value }}</span>
                  </el-tag>
                  <span v-if="!Object.keys(row.signals).length" class="muted">{{ row.stale ? '当日无行情' : '无' }}</span>
                </template>
              </el-table-column>
            </el-table>
            <div v-if="scan.digest" class="digest-block">
              <div class="digest-title">通知摘要</div>
              <pre class="digest">{{ scan.digest }}</pre>
            </div>
            <div v-else class="muted mt-3">当日没有值得通知的情况，不发送摘要。</div>
          </template>
          <el-empty v-else description="选择交易日后点击「评估」" :image-size="80" />
        </el-tab-pane>

        <!-- 监控池 -->
        <el-tab-pane label="监控池" name="items">
          <div class="pane-toolbar">
            <el-button type="primary" :icon="Plus" @click="openItemDialog()">添加标的</el-button>
            <span class="muted">持仓需要填写成本价与股数，才会参与盈亏与持仓巡检的仓位计算。</span>
          </div>
          <el-table :data="items" border v-loading="itemsLoading">
            <el-table-column label="代码" prop="ts_code" width="120" />
            <el-table-column label="名称" min-width="120">
              <template #default="{ row }">{{ row.name ?? '—' }}</template>
            </el-table-column>
            <el-table-column label="类型" width="80" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.kind === 'position' ? 'warning' : 'info'" effect="plain">
                  {{ row.kind === 'position' ? '持仓' : '自选' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="成本价" width="110" align="right">
              <template #default="{ row }">{{ row.cost_price !== null ? row.cost_price.toFixed(2) : '—' }}</template>
            </el-table-column>
            <el-table-column label="股数" prop="shares" width="100" align="right" />
            <el-table-column label="备注" prop="note" min-width="140" show-overflow-tooltip />
            <el-table-column label="参与评估" width="100" align="center">
              <template #default="{ row }">
                <el-switch :model-value="row.enabled" @change="(value: string | number | boolean) => toggleItem(row, Boolean(value))" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="150" align="center">
              <template #default="{ row }">
                <el-button size="small" @click="openItemDialog(row)">编辑</el-button>
                <el-button size="small" type="danger" plain @click="removeItem(row)">移除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- 规则 -->
        <el-tab-pane label="规则" name="rules">
          <div class="pane-toolbar">
            <el-button type="primary" :icon="Plus" @click="openRuleDialog()">新建规则</el-button>
            <span class="muted">作用范围留空表示整个监控池；冷却天数内的同一规则不重复提醒。</span>
          </div>
          <el-table :data="rules" border v-loading="rulesLoading">
            <el-table-column label="名称" prop="name" min-width="130" />
            <el-table-column label="条件" min-width="200">
              <template #default="{ row }">{{ conditionText(row) }}</template>
            </el-table-column>
            <el-table-column label="范围" width="120">
              <template #default="{ row }">{{ row.ts_code ?? '整个监控池' }}</template>
            </el-table-column>
            <el-table-column label="级别" width="80" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="levelType(row.level)" effect="plain">{{ LEVEL_LABELS[row.level] ?? row.level }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="通知" width="70" align="center">
              <template #default="{ row }">{{ row.notify ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column label="冷却" width="80" align="center">
              <template #default="{ row }">{{ row.cooldown_days }} 天</template>
            </el-table-column>
            <el-table-column label="最近触发" width="120">
              <template #default="{ row }">{{ row.last_fired_date ?? '—' }}</template>
            </el-table-column>
            <el-table-column label="启用" width="80" align="center">
              <template #default="{ row }">
                <el-switch :model-value="row.enabled" @change="(value: string | number | boolean) => toggleRule(row, Boolean(value))" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="220" align="center">
              <template #default="{ row }">
                <el-button size="small" @click="openRuleDialog(row)">编辑</el-button>
                <el-button size="small" @click="quickTest(row)">试算</el-button>
                <el-button size="small" type="danger" plain @click="removeRule(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- 触发记录 -->
        <el-tab-pane label="触发记录" name="events">
          <div class="pane-toolbar">
            <span class="muted">最近</span>
            <el-select v-model="eventDays" style="width: 110px" @change="loadEvents">
              <el-option v-for="days in [7, 20, 60, 120]" :key="days" :label="`${days} 天`" :value="days" />
            </el-select>
            <span class="muted">同一规则、同一交易日、同一标的只留一条。</span>
          </div>
          <el-table :data="events" border v-loading="eventsLoading" max-height="520">
            <el-table-column label="交易日" prop="trade_date" width="120" />
            <el-table-column label="标的" min-width="140">
              <template #default="{ row }">
                {{ row.name ?? '' }} <span class="muted">{{ row.ts_code }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="title" label="触发内容" min-width="240" show-overflow-tooltip />
            <el-table-column label="级别" width="80" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="levelType(row.level)" effect="plain">{{ LEVEL_LABELS[row.level] ?? row.level }}</el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- 信号可靠性 -->
        <el-tab-pane label="信号可靠性" name="reliability">
          <SignalReliabilityTab ref="reliabilityTabRef" />
        </el-tab-pane>

        <!-- 通知设置 -->
        <el-tab-pane label="通知设置" name="notify">
          <NotifySettingsTab ref="notifyTabRef" />
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <!-- 标的编辑 -->
    <el-dialog v-model="itemDialog" :title="itemForm.id ? '编辑标的' : '添加标的'" width="460px">
      <el-form label-width="90px">
        <el-form-item label="股票代码">
          <el-input v-model="itemForm.ts_code" placeholder="002226.SZ" />
        </el-form-item>
        <el-form-item label="类型">
          <el-radio-group v-model="itemForm.kind">
            <el-radio value="watch">自选</el-radio>
            <el-radio value="position">持仓</el-radio>
          </el-radio-group>
        </el-form-item>
        <template v-if="itemForm.kind === 'position'">
          <el-form-item label="成本价">
            <el-input-number v-model="itemForm.cost_price" :min="0" :precision="4" :step="0.1" :controls="false" style="width: 100%" />
          </el-form-item>
          <el-form-item label="股数">
            <el-input-number v-model="itemForm.shares" :min="0" :step="100" :controls="false" style="width: 100%" />
          </el-form-item>
        </template>
        <el-form-item label="备注">
          <el-input v-model="itemForm.note" maxlength="255" />
        </el-form-item>
        <el-form-item label="参与评估">
          <el-switch v-model="itemForm.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="itemDialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveItem">保存</el-button>
      </template>
    </el-dialog>

    <!-- 规则编辑 -->
    <el-dialog v-model="ruleDialog" :title="ruleForm.id ? '编辑规则' : '新建规则'" width="560px">
      <el-form label-width="100px">
        <el-form-item label="规则名称">
          <el-input v-model="ruleForm.name" maxlength="128" />
        </el-form-item>
        <el-form-item label="条件">
          <el-select v-model="ruleForm.signal" style="width: 100%" @change="onSignalChange">
            <el-option-group v-for="group in signalGroups" :key="group.label" :label="group.label">
              <el-option v-for="option in group.options" :key="option.value" :label="option.label" :value="option.value" />
            </el-option-group>
          </el-select>
        </el-form-item>
        <el-form-item v-if="isThresholdRule(ruleForm.signal)" label="阈值">
          <el-input-number v-model="ruleThresholdValue" :controls="false" style="width: 100%" />
          <div class="muted">{{ thresholdHint }}</div>
        </el-form-item>
        <el-form-item label="作用范围">
          <el-input v-model="ruleForm.ts_code" placeholder="留空表示整个监控池" />
        </el-form-item>
        <el-form-item label="级别">
          <el-radio-group v-model="ruleForm.level">
            <el-radio v-for="level in catalog?.levels ?? ['info', 'warning', 'critical']" :key="level" :value="level">
              {{ LEVEL_LABELS[level] ?? level }}
            </el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="进入通知">
          <el-switch v-model="ruleForm.notify" />
        </el-form-item>
        <el-form-item label="冷却天数">
          <el-input-number v-model="ruleForm.cooldown_days" :min="0" :max="60" />
          <span class="muted ml-2">0 或 1 表示每个交易日都可触发</span>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="ruleForm.enabled" />
        </el-form-item>
        <el-form-item v-if="testResult" label="试算结果">
          <div class="test-result">
            <div>{{ testResult.trade_date }} 在监控池 {{ testResult.total }} 只标的中会触发 <b>{{ testResult.would_fire }}</b> 只：</div>
            <div v-for="sample in testResult.samples" :key="sample.ts_code">· {{ sample.title }}</div>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ruleDialog = false">取消</el-button>
        <el-button :loading="testing" @click="testRule">试算</el-button>
        <el-button type="primary" :loading="saving" @click="saveRule">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
  import { computed, onMounted, reactive, ref, watch } from 'vue'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import { Plus, RefreshRight } from '@element-plus/icons-vue'
  import {
    addMonitorItem,
    addMonitorRule,
    deleteMonitorItem,
    deleteMonitorRule,
    fetchCatalog,
    fetchMonitorEvents,
    fetchMonitorItems,
    fetchMonitorRules,
    fetchScan,
    runMonitor,
    testMonitorRule,
    updateMonitorItem,
    updateMonitorRule,
    type EventItem,
    type Finding,
    type MonitorItem,
    type MonitorRule
  } from '@/api/monitor'
  import SignalReliabilityTab from './modules/SignalReliabilityTab.vue'
  import NotifySettingsTab from './modules/NotifySettingsTab.vue'

  defineOptions({ name: 'MonitorEngine' })

  type TagType = 'primary' | 'success' | 'warning' | 'danger' | 'info'
  const GRADES = ['机会', '风险', '观察', '无信号']
  const GRADE_TYPE: Record<string, TagType> = { 机会: 'danger', 风险: 'primary', 观察: 'warning', 无信号: 'info' }
  const LEVEL_LABELS: Record<string, string> = { info: '提示', warning: '提醒', critical: '重要' }
  const LEVEL_TYPE: Record<string, TagType> = { info: 'info', warning: 'warning', critical: 'danger' }

  const tab = ref('scan')
  const tradeDate = ref('')
  const scanning = ref(false)
  const running = ref(false)
  const saving = ref(false)
  const scan = ref<Awaited<ReturnType<typeof fetchScan>> | null>(null)

  // ── 收盘评估 ──────────────────────────────────────────────────
  async function loadScan() {
    scanning.value = true
    try {
      scan.value = await fetchScan(tradeDate.value || undefined)
    } catch {
      scan.value = null
    } finally {
      scanning.value = false
    }
  }

  async function handleRun() {
    running.value = true
    try {
      const result = await runMonitor(tradeDate.value || undefined)
      if (result.skipped) {
        ElMessage.info(result.skipped)
      } else {
        ElMessage.success(`${result.trade_date}：规则触发 ${result.events} 条，通知发出 ${result.notifications.filter(n => n.status === 'sent').length} 条`)
      }
      await Promise.all([loadScan(), loadEvents()])
    } finally {
      running.value = false
    }
  }

  function gradeCount(grade: string): number {
    return scan.value?.findings.filter(finding => finding.grade === grade).length ?? 0
  }
  function gradeType(grade: string): TagType {
    return GRADE_TYPE[grade] ?? 'info'
  }
  function levelType(level: string): TagType {
    return LEVEL_TYPE[level] ?? 'info'
  }
  function signed(value: number | null | undefined, digits: number, unit = ''): string {
    if (value === null || value === undefined) return '—'
    return `${value > 0 ? '+' : ''}${value.toFixed(digits)}${unit}`
  }
  function signedClass(value: number | null | undefined): string {
    if (value === null || value === undefined || value === 0) return ''
    return value > 0 ? 'up' : 'down'
  }

  // ── 信号目录 ──────────────────────────────────────────────────
  const catalog = ref<Awaited<ReturnType<typeof fetchCatalog>> | null>(null)
  /** 目录只请求一次；信号可靠性要等它到了再取默认口径 */
  const catalogReady = fetchCatalog().then(value => {
    catalog.value = value
    return value
  })
  const signalNames = computed<Record<string, string>>(() => {
    const map: Record<string, string> = {}
    catalog.value?.signals.forEach(signal => (map[signal.key] = signal.name))
    return map
  })
  const signalGroups = computed(() => {
    const signals = catalog.value?.signals ?? []
    const groups: Record<string, { label: string; options: { label: string; value: string }[] }> = {}
    signals.forEach(signal => {
      const group = (groups[signal.group] ??= { label: signal.group, options: [] })
      group.options.push({ label: signal.name, value: signal.key })
    })
    return [
      ...Object.values(groups),
      {
        label: '阈值条件',
        options: (catalog.value?.threshold_rules ?? []).map(rule => ({ label: rule.name, value: rule.key }))
      }
    ]
  })
  function signalName(key: string): string {
    return signalNames.value[key] ?? key
  }
  function isThresholdRule(key: string): boolean {
    return (catalog.value?.threshold_rules ?? []).some(rule => rule.key === key)
  }
  /** 规则列表里的条件说明：阈值规则把名称里的 x 换成实际阈值 */
  function conditionText(row: MonitorRule): string {
    const template = catalog.value?.threshold_rules.find(item => item.key === row.signal)?.name
    if (!template) return signalName(row.signal)
    const value = row.params?.value
    return value === null || value === undefined || value === '' ? template : template.replace('x', String(value))
  }

  // ── 监控池 ────────────────────────────────────────────────────
  const items = ref<MonitorItem[]>([])
  const itemsLoading = ref(false)
  const itemDialog = ref(false)
  const blankItem = () => ({ id: 0, ts_code: '', kind: 'watch' as 'watch' | 'position', cost_price: undefined as number | undefined, shares: undefined as number | undefined, note: '', enabled: true })
  const itemForm = reactive(blankItem())

  async function loadItems() {
    itemsLoading.value = true
    try {
      items.value = await fetchMonitorItems()
    } finally {
      itemsLoading.value = false
    }
  }

  function openItemDialog(row?: MonitorItem) {
    Object.assign(itemForm, blankItem(), row ? {
      id: row.id, ts_code: row.ts_code, kind: row.kind, cost_price: row.cost_price ?? undefined,
      shares: row.shares ?? undefined, note: row.note ?? '', enabled: row.enabled
    } : {})
    itemDialog.value = true
  }

  async function saveItem() {
    saving.value = true
    try {
      const payload = {
        ts_code: itemForm.ts_code.trim().toUpperCase(), kind: itemForm.kind, note: itemForm.note || null,
        cost_price: itemForm.kind === 'position' ? itemForm.cost_price ?? null : null,
        shares: itemForm.kind === 'position' ? itemForm.shares ?? null : null, enabled: itemForm.enabled
      }
      if (itemForm.id) {
        await updateMonitorItem(itemForm.id, payload)
      } else {
        await addMonitorItem(payload)
      }
      ElMessage.success('已保存')
      itemDialog.value = false
      await loadItems()
    } catch {
      // 错误提示由请求封装统一处理
    } finally {
      saving.value = false
    }
  }

  async function toggleItem(row: MonitorItem, enabled: boolean) {
    await updateMonitorItem(row.id, {
      ts_code: row.ts_code, kind: row.kind, note: row.note, cost_price: row.cost_price, shares: row.shares, enabled
    })
    row.enabled = enabled
  }

  async function removeItem(row: MonitorItem) {
    try {
      await ElMessageBox.confirm(`把 ${row.name ?? row.ts_code} 移出监控池？`, '确认', { type: 'warning' })
      await deleteMonitorItem(row.id)
      ElMessage.success('已移除')
      await loadItems()
    } catch {
      // 取消或请求失败
    }
  }

  // ── 规则 ──────────────────────────────────────────────────────
  const rules = ref<MonitorRule[]>([])
  const rulesLoading = ref(false)
  const ruleDialog = ref(false)
  const testing = ref(false)
  const ruleThresholdValue = ref<number>(5)
  const testResult = ref<Awaited<ReturnType<typeof testMonitorRule>> | null>(null)
  const blankRule = () => ({
    id: 0, name: '', signal: '', ts_code: '', params: {} as Record<string, unknown>, level: 'warning' as MonitorRule['level'],
    enabled: true, notify: true, cooldown_days: 1
  })
  const ruleForm = reactive(blankRule())
  const thresholdHint = computed(() => {
    const rule = catalog.value?.threshold_rules.find(item => item.key === ruleForm.signal)
    return rule ? `条件名称：${rule.name}` : ''
  })

  async function loadRules() {
    rulesLoading.value = true
    try {
      rules.value = await fetchMonitorRules()
    } finally {
      rulesLoading.value = false
    }
  }

  function openRuleDialog(row?: MonitorRule) {
    Object.assign(ruleForm, blankRule(), row ? {
      id: row.id, name: row.name, signal: row.signal, ts_code: row.ts_code ?? '', params: { ...row.params },
      level: row.level, enabled: row.enabled, notify: row.notify, cooldown_days: row.cooldown_days
    } : {})
    ruleThresholdValue.value = Number(row?.params?.value ?? 5)
    testResult.value = null
    ruleDialog.value = true
  }

  function onSignalChange() {
    testResult.value = null
  }

  function rulePayload(): Partial<MonitorRule> {
    return {
      name: ruleForm.name.trim(), signal: ruleForm.signal, ts_code: ruleForm.ts_code.trim() || null,
      params: isThresholdRule(ruleForm.signal) ? { value: ruleThresholdValue.value } : {}, level: ruleForm.level,
      enabled: ruleForm.enabled, notify: ruleForm.notify, cooldown_days: ruleForm.cooldown_days
    }
  }

  async function saveRule() {
    if (!ruleForm.name.trim() || !ruleForm.signal) {
      ElMessage.warning('请填写规则名称并选择条件')
      return
    }
    saving.value = true
    try {
      if (ruleForm.id) {
        await updateMonitorRule(ruleForm.id, rulePayload())
      } else {
        await addMonitorRule(rulePayload())
      }
      ElMessage.success('已保存')
      ruleDialog.value = false
      await loadRules()
    } catch {
      // 错误提示由请求封装统一处理
    } finally {
      saving.value = false
    }
  }

  async function testRule() {
    if (!ruleForm.signal) {
      ElMessage.warning('先选择条件')
      return
    }
    testing.value = true
    try {
      testResult.value = await testMonitorRule({ ...rulePayload(), name: ruleForm.name.trim() || '试算' })
    } catch {
      testResult.value = null
    } finally {
      testing.value = false
    }
  }

  async function quickTest(row: MonitorRule) {
    const result = await testMonitorRule({
      name: row.name, signal: row.signal, ts_code: row.ts_code, params: row.params, level: row.level,
      enabled: row.enabled, notify: row.notify, cooldown_days: row.cooldown_days
    })
    if (result.would_fire === 0) {
      ElMessage.info(`${result.trade_date}：不会触发`)
    } else {
      ElMessageBox.alert(result.samples.map(sample => sample.title).join('\n'), `${result.trade_date} 会触发 ${result.would_fire} 只`, {
        dangerouslyUseHTMLString: false,
        customStyle: { whiteSpace: 'pre-line', fontFamily: 'inherit' }
      })
    }
  }

  async function toggleRule(row: MonitorRule, enabled: boolean) {
    await updateMonitorRule(row.id, {
      name: row.name, signal: row.signal, ts_code: row.ts_code, params: row.params, level: row.level,
      enabled, notify: row.notify, cooldown_days: row.cooldown_days
    })
    row.enabled = enabled
  }

  async function removeRule(row: MonitorRule) {
    try {
      await ElMessageBox.confirm(`删除规则「${row.name}」？`, '确认', { type: 'warning' })
      await deleteMonitorRule(row.id)
      ElMessage.success('已删除')
      await loadRules()
    } catch {
      // 取消或请求失败
    }
  }

  // ── 触发记录 ──────────────────────────────────────────────────
  const events = ref<EventItem[]>([])
  const eventsLoading = ref(false)
  const eventDays = ref(20)

  async function loadEvents() {
    eventsLoading.value = true
    try {
      events.value = (await fetchMonitorEvents(eventDays.value)).items
    } finally {
      eventsLoading.value = false
    }
  }

  // ── 子 Tab 引用（信号可靠性 / 通知设置） ─────────────────────────
  const reliabilityTabRef = ref<InstanceType<typeof SignalReliabilityTab> | null>(null)
  const notifyTabRef = ref<InstanceType<typeof NotifySettingsTab> | null>(null)

  // ── 汇总加载 ──────────────────────────────────────────────────
  async function reloadAll() {
    await Promise.all([
      catalogReady,
      loadScan(),
      loadItems(),
      loadRules(),
      loadEvents(),
      notifyTabRef.value?.load()
    ])
  }

  watch(tab, async value => {
    if (value === 'reliability' && reliabilityTabRef.value && !reliabilityTabRef.value.hasData()) {
      const meta = await catalogReady
      await reliabilityTabRef.value.load({
        horizon: meta.support_horizon,
        days: meta.support_days
      })
    }
  })

  onMounted(reloadAll)
</script>

<style scoped lang="scss">
  .engine-page {
    .toolbar,
    .pane-toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
    }
    .pane-toolbar {
      margin-bottom: 12px;
    }

    .hint,
    .muted {
      font-size: 12px;
      color: var(--el-text-color-secondary);
    }
    .ml-2 { margin-left: 8px; }
    .mt-2 { margin-top: 8px; }
    .mt-3 { margin-top: 12px; }
    .mb-3 { margin-bottom: 12px; }

    .scan-meta {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 16px;
      margin-bottom: 10px;

      .grades .chip + .chip { margin-left: 6px; }
    }

    .stock-name {
      font-weight: 600;
    }

    .chip + .chip { margin-left: 4px; }

    .excluded-tag {
      padding: 0 4px;
      color: #fff;
      background: var(--el-color-danger);
      border-radius: 3px;
    }

    .reasons {
      padding: 4px 12px;
      line-height: 1.9;
      font-size: 13px;

      .hits {
        margin-top: 4px;
      }
    }

    .digest-block {
      margin-top: 16px;

      .digest-title {
        margin-bottom: 6px;
        font-weight: 600;
      }
      .digest {
        margin: 0;
        padding: 12px;
        max-height: 360px;
        overflow: auto;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 12px;
        line-height: 1.7;
        white-space: pre-wrap;
        background: var(--el-fill-color-light);
        border-radius: 6px;
      }
    }

    .baseline {
      margin-bottom: 10px;
      font-size: 13px;
    }

    .warn {
      color: var(--el-color-warning);
    }

    .notify-form {
      max-width: 640px;
    }

    .test-result {
      width: 100%;
      padding: 8px 12px;
      line-height: 1.8;
      font-size: 13px;
      background: var(--el-fill-color-light);
      border-radius: 6px;
    }
  }

  .up { color: var(--el-color-success); }
  .down { color: var(--el-color-danger); }

  :deep(.excluded) {
    text-decoration: line-through;
    opacity: 0.85;
  }
</style>
