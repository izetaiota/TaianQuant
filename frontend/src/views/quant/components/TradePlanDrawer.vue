<template>
  <el-drawer
    :model-value="modelValue"
    title="盘前 7 要素交易计划 · 三本账 · 1M/3M/6M 无后见复核"
    size="820px"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
      <div class="flex flex-wrap items-center gap-1.5 text-xs">
        <el-tag size="small" effect="plain">三本账总复盘 {{ ledgerSummary?.total_reviews ?? 0 }}</el-tag>
        <el-tag size="small" type="success" effect="plain">先触目标 {{ ledgerSummary?.signal_ledger?.hit_target_first ?? 0 }}</el-tag>
        <el-tag size="small" type="danger" effect="plain">先触止损 {{ ledgerSummary?.signal_ledger?.hit_invalid_first ?? 0 }}</el-tag>
        <el-tag size="small" type="primary" effect="plain">守纪盈利 {{ ledgerSummary?.discipline_ledger?.rule_win ?? 0 }}</el-tag>
      </div>
      <div class="flex items-center gap-1.5">
        <el-button size="small" plain @click="showCreate = !showCreate">
          {{ showCreate ? '收起新建' : '+ 冻结盘前 7 要素计划' }}
        </el-button>
        <el-button size="small" type="primary" :loading="reconciling" @click="runReconcile">
          执行 1M/3M/6M 无后见复核
        </el-button>
      </div>
    </div>

    <el-card v-if="showCreate" shadow="never" class="mb-3">
      <el-form :model="planForm" label-width="96px" size="small">
        <el-row :gutter="10">
          <el-col :span="8">
            <el-form-item label="股票代码">
              <el-input v-model="planForm.ts_code" placeholder="600519.SH" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="计划日期">
              <el-date-picker v-model="planForm.plan_date" type="date" value-format="YYYY-MM-DD" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="单笔风险预算">
              <el-input-number v-model="planForm.risk_budget_yuan" :min="500" :step="1000" :validate-event="false" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="拟入场价">
              <el-input-number v-model="planForm.entry_price" :min="0.01" :precision="2" :controls="false" :validate-event="false" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="追高上限Pmax">
              <el-input-number v-model="planForm.max_entry_price" :min="0.01" :precision="2" :controls="false" :validate-event="false" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="失效止损价">
              <el-input-number v-model="planForm.invalidation_price" :min="0.01" :precision="2" :controls="false" :validate-event="false" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="第一阻力位">
              <el-input-number v-model="planForm.first_resistance" :min="0.01" :precision="2" :controls="false" :validate-event="false" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="入场结构理由">
              <el-input v-model="planForm.entry_rationale" placeholder="回踩确认 / 突破放量站稳等" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="反面假说与放弃">
              <el-input v-model="planForm.counter_hypothesis" placeholder="高开>Pmax放弃 / 放量跌破止损离场" />
            </el-form-item>
          </el-col>
        </el-row>
        <div class="text-right">
          <el-button type="primary" size="small" :loading="creating" @click="submitPlan">冻结并计算 Qmax</el-button>
        </div>
      </el-form>
    </el-card>

    <el-table v-loading="loading" :data="plans" size="small" border max-height="420">
      <el-table-column prop="ts_code" label="标的" width="98" />
      <el-table-column prop="plan_date" label="计划日" width="98" />
      <el-table-column label="入场 / 止损 / 第一阻力" min-width="165">
        <template #default="{ row }">
          <span>{{ row.entry_price ?? '—' }}</span> /
          <span class="text-green-600">{{ row.invalidation_price ?? '—' }}</span> /
          <span class="text-red-500">{{ row.first_resistance ?? '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="S/R · Qmax" width="115" align="center">
        <template #default="{ row }">
          {{ row.space_risk_ratio != null ? Number(row.space_risk_ratio).toFixed(2) : '—' }} ·
          {{ row.suggested_shares_100 ?? '—' }}股
        </template>
      </el-table-column>
      <el-table-column label="1M / 3M / 6M 无后见超额" min-width="195">
        <template #default="{ row }">
          <div class="flex flex-wrap gap-1">
            <el-tag
              v-for="m in ['1M', '3M', '6M']"
              :key="m"
              size="small"
              :type="horizonTagType(row.horizon_reviews?.[m])"
              effect="plain"
            >
              {{ formatHorizonBadge(m, row.horizon_reviews?.[m]) }}
            </el-tag>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="108" align="center" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="openReviewDialog(row)">三本账复盘</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="showReviewDialog" title="盘后三本账 + 4+4 复盘记录" width="580px" append-to-body>
      <div v-if="paperMatches.length > 0" class="mb-3 p-2.5 rounded border border-blue-200 bg-blue-50/60">
        <div class="text-xs font-medium text-blue-700 mb-1.5">模拟盘成交 / 持仓联动导入（Paper / Shadow）</div>
        <div class="flex items-center gap-2">
          <el-select v-model="selectedPaperKey" size="small" placeholder="选择关联模拟盘记录" style="flex:1">
            <el-option v-for="m in paperMatches" :key="m.key" :label="m.label" :value="m.key" />
          </el-select>
          <el-button size="small" type="primary" plain @click="applySelectedPaperMatch">一键回填</el-button>
        </div>
      </div>
      <el-form :model="reviewForm" label-width="96px" size="small">
        <el-form-item label="复盘日期">
          <el-date-picker v-model="reviewForm.review_date" type="date" value-format="YYYY-MM-DD" style="width:100%" />
        </el-form-item>
        <el-form-item label="信号结果账">
          <el-select v-model="reviewForm.signal_outcome" style="width:100%">
            <el-option label="先触及目标阻力" value="hit_target_first" />
            <el-option label="先触及失效止损" value="hit_invalid_first" />
            <el-option label="暂未决" value="undecided" />
          </el-select>
        </el-form-item>
        <el-form-item label="实际成交/股数">
          <div class="flex gap-2 w-full">
            <el-input-number v-model="reviewForm.actual_fill_price" :min="0" :step="0.01" :precision="2" placeholder="成交价" :validate-event="false" style="flex:1" />
            <el-input-number v-model="reviewForm.actual_shares" :min="0" :step="100" placeholder="股数" :validate-event="false" style="flex:1" />
          </div>
        </el-form-item>
        <el-form-item label="盈亏(%)">
          <el-input-number v-model="reviewForm.pnl_pct" :precision="2" :step="0.5" :validate-event="false" style="width:100%" />
        </el-form-item>
        <el-form-item label="执行纪律账">
          <el-select v-model="reviewForm.rule_adherence" style="width:100%">
            <el-option label="守纪盈利 (rule_win)" value="rule_win" />
            <el-option label="守纪亏损 (rule_loss)" value="rule_loss" />
            <el-option label="违纪侥幸赚 (lucky_violation)" value="lucky_violation" />
            <el-option label="违纪亏损 (bad_violation)" value="bad_violation" />
            <el-option label="依规放弃 (skipped)" value="skipped" />
          </el-select>
        </el-form-item>
        <el-form-item label="买入前4检查">
          <el-input
            v-model="reviewForm.buy_logic_check"
            type="textarea"
            :rows="2"
            placeholder="4+4 买前核对：核心逻辑 / 买点位置 / 止损线 / 仓位比例是否全部确认"
          />
        </el-form-item>
        <el-form-item label="卖出归因">
          <el-input
            v-model="reviewForm.exit_emotion_or_rule"
            placeholder="计划内止盈止损触发 vs 情绪波动干预"
          />
        </el-form-item>
        <el-form-item label="最做对的事">
          <el-input
            v-model="reviewForm.what_went_right"
            placeholder="4+4 买后复盘：本次执行最值得保留的一条动作"
          />
        </el-form-item>
        <el-form-item label="最大经验/偏差">
          <el-input v-model="reviewForm.biggest_mistake" type="textarea" :rows="2" placeholder="偏离计划或可改进之处" />
        </el-form-item>
        <el-form-item label="本周纠偏弱项">
          <el-input
            v-model="reviewForm.weekly_focus_weakness"
            placeholder="归纳本周重点盯防的行为偏差（如追高、扛单、提前减仓）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showReviewDialog = false">取消</el-button>
        <el-button type="primary" :loading="reviewing" @click="submitReview">保存复盘</el-button>
      </template>
    </el-dialog>
  </el-drawer>
</template>

<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  createTradePlan,
  createTradeReview,
  fetchPaperAccountDetail,
  fetchPaperAccounts,
  listTradePlans,
  reconcileThesisMilestones,
  type StockStructureSnapshot,
} from '@/api/quant'

const props = defineProps<{
  modelValue: boolean
  defaultTsCode?: string
  defaultStockName?: string
  defaultPrice?: number | null
  defaultStructure?: StockStructureSnapshot | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
}>()

const loading = ref(false)
const creating = ref(false)
const reconciling = ref(false)
const reviewing = ref(false)
const showCreate = ref(false)
const showReviewDialog = ref(false)
const activePlanId = ref<number | null>(null)
const activePlanRow = ref<any>(null)
const plans = ref<any[]>([])
const ledgerSummary = ref<any>(null)

interface PaperReviewMatch {
  key: string
  label: string
  review_date: string
  fill_price: number
  shares: number
  pnl_pct: number | null
  side?: 'buy' | 'sell'
}
const paperMatches = ref<PaperReviewMatch[]>([])
const selectedPaperKey = ref('')

const todayIso = () => new Date().toISOString().slice(0, 10)

const planForm = reactive({
  ts_code: '600519.SH',
  name: '',
  plan_date: todayIso(),
  risk_budget_yuan: 10000,
  entry_price: null as number | null,
  max_entry_price: null as number | null,
  invalidation_price: null as number | null,
  first_resistance: null as number | null,
  entry_rationale: '',
  counter_hypothesis: '',
})

const reviewForm = reactive({
  review_date: todayIso(),
  signal_outcome: 'undecided',
  actual_fill_price: null as number | null,
  actual_shares: 0,
  pnl_pct: null as number | null,
  rule_adherence: 'rule_win',
  buy_logic_check: '',
  exit_emotion_or_rule: '',
  what_went_right: '',
  biggest_mistake: '',
  weekly_focus_weakness: '',
})

function prefillFromContext() {
  if (props.defaultTsCode) {
    planForm.ts_code = props.defaultTsCode
  }
  planForm.name = props.defaultStockName || ''
  const s = props.defaultStructure
  if (s?.available) {
    if (props.defaultPrice && props.defaultPrice > 0) {
      planForm.entry_price = Number(props.defaultPrice.toFixed(2))
    }
    planForm.max_entry_price = s.max_entry_price ?? planForm.max_entry_price
    planForm.invalidation_price = s.invalidation_ref ?? s.thrust_low ?? planForm.invalidation_price
    planForm.first_resistance = s.next_resistance_lower ?? s.resistance_zone?.lower ?? planForm.first_resistance
  }
}

async function loadPlans() {
  loading.value = true
  try {
    const res = await listTradePlans({ limit: 30 })
    plans.value = res?.items ?? []
    ledgerSummary.value = res?.three_ledgers_summary ?? null
  } finally {
    loading.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      prefillFromContext()
      loadPlans()
    }
  },
)

function horizonTagType(rec: any): 'success' | 'danger' | 'info' {
  if (!rec) return 'info'
  const val = rec.excess_ret_pct ?? rec.stock_ret_pct ?? 0
  return val >= 0 ? 'success' : 'danger'
}

function formatHorizonBadge(m: string, rec: any): string {
  if (!rec) return `${m}: 未到期`
  if (rec.excess_ret_pct != null) {
    const v = Number(rec.excess_ret_pct)
    return `${m}: 超额${v >= 0 ? '+' : ''}${v.toFixed(2)}%`
  }
  const s = Number(rec.stock_ret_pct ?? 0)
  return `${m}: 个股${s >= 0 ? '+' : ''}${s.toFixed(2)}%`
}

async function submitPlan() {
  if (!planForm.ts_code.trim()) {
    ElMessage.warning('请填写股票代码')
    return
  }
  creating.value = true
  try {
    await createTradePlan({
      ts_code: planForm.ts_code.trim(),
      name: planForm.name || undefined,
      plan_date: planForm.plan_date,
      risk_budget_yuan: planForm.risk_budget_yuan,
      entry_price: planForm.entry_price,
      max_entry_price: planForm.max_entry_price,
      invalidation_price: planForm.invalidation_price,
      first_resistance: planForm.first_resistance,
      entry_rationale: planForm.entry_rationale || undefined,
      counter_hypothesis: planForm.counter_hypothesis || undefined,
    })
    ElMessage.success('盘前 7 要素交易计划已冻结')
    showCreate.value = false
    await loadPlans()
  } finally {
    creating.value = false
  }
}

async function runReconcile() {
  reconciling.value = true
  try {
    const res = await reconcileThesisMilestones({ benchmark_code: '000001.SH' })
    ElMessage.success(`1M/3M/6M 无后见复核完成：更新计划 ${res.plans_updated ?? 0} 条，研报 ${res.reports_updated ?? 0} 条`)
    await loadPlans()
  } finally {
    reconciling.value = false
  }
}

async function loadPaperMatches(tsCode: string, planRow: any) {
  paperMatches.value = []
  selectedPaperKey.value = ''
  try {
    const accounts = await fetchPaperAccounts()
    if (!Array.isArray(accounts) || accounts.length === 0) return
    const details = await Promise.allSettled(
      accounts.slice(0, 6).map((acc) => fetchPaperAccountDetail(acc.id)),
    )
    const matches: PaperReviewMatch[] = []
    for (const item of details) {
      if (item.status !== 'fulfilled' || !item.value) continue
      const detail = item.value
      const accName = detail.account?.name || `模拟盘#${detail.account?.id}`
      const pos = (detail.positions || []).find((p) => p.ts_code === tsCode)

      for (const ord of (detail.orders || []).slice().reverse()) {
        if (ord.ts_code !== tsCode) continue
        const entry = Number(planRow?.entry_price ?? 0)
        let calcPnl: number | null = pos ? Number(pos.unrealized_pnl_pct) : null
        if (ord.side === 'sell' && entry > 0) {
          calcPnl = Number((((ord.fill_price - entry) / entry) * 100).toFixed(2))
        }
        const day = (ord.bar_time || '').slice(0, 10) || todayIso()
        const sideLabel = ord.side === 'buy' ? '买入' : '卖出'
        matches.push({
          key: `ord_${detail.account.id}_${ord.id}`,
          label: `[${accName}] ${sideLabel} ${ord.shares}股 @ ${Number(ord.fill_price).toFixed(2)} (${day})`,
          review_date: day,
          fill_price: Number(ord.fill_price),
          shares: Number(ord.shares),
          pnl_pct: calcPnl,
          side: ord.side,
        })
      }

      if (pos) {
        matches.push({
          key: `pos_${detail.account.id}_${pos.ts_code}`,
          label: `[${accName}] 当前持仓 ${pos.shares}股 · 均价 ${Number(pos.avg_cost).toFixed(2)} · 浮盈 ${Number(pos.unrealized_pnl_pct).toFixed(2)}%`,
          review_date: pos.last_buy_date || todayIso(),
          fill_price: Number(pos.avg_cost),
          shares: Number(pos.shares),
          pnl_pct: Number(pos.unrealized_pnl_pct),
          side: 'buy',
        })
      }
    }
    paperMatches.value = matches
    if (matches.length > 0) {
      selectedPaperKey.value = matches[0].key
    }
  } catch {
    /* silent fallback when paper trading not used */
  }
}

function applySelectedPaperMatch() {
  const m = paperMatches.value.find((item) => item.key === selectedPaperKey.value)
  if (!m) return
  reviewForm.review_date = m.review_date
  reviewForm.actual_fill_price = Number(m.fill_price.toFixed(2))
  reviewForm.actual_shares = m.shares
  if (m.pnl_pct != null) {
    reviewForm.pnl_pct = Number(m.pnl_pct.toFixed(2))
  }
  const p = activePlanRow.value
  if (p) {
    const invalid = Number(p.invalidation_price ?? 0)
    const target = Number(p.first_resistance ?? 0)
    const maxEntry = Number(p.max_entry_price ?? 0)
    if (target > 0 && m.fill_price >= target) {
      reviewForm.signal_outcome = 'hit_target_first'
    } else if (invalid > 0 && m.fill_price <= invalid) {
      reviewForm.signal_outcome = 'hit_invalid_first'
    }
    const chased = m.side === 'buy' && maxEntry > 0 && m.fill_price > maxEntry
    if (chased) {
      reviewForm.rule_adherence = (m.pnl_pct ?? 0) >= 0 ? 'lucky_violation' : 'bad_violation'
    } else if (m.pnl_pct != null) {
      reviewForm.rule_adherence = m.pnl_pct >= 0 ? 'rule_win' : 'rule_loss'
    }
  }
  ElMessage.success('已回填模拟盘成交与盈亏数据')
}

function openReviewDialog(row: any) {
  activePlanId.value = row.id
  activePlanRow.value = row
  reviewForm.actual_fill_price = row.entry_price ?? null
  reviewForm.actual_shares = row.suggested_shares_100 ?? 0
  reviewForm.pnl_pct = null
  showReviewDialog.value = true
  loadPaperMatches(row.ts_code, row)
}

async function submitReview() {
  if (!activePlanId.value) return
  reviewing.value = true
  try {
    await createTradeReview(activePlanId.value, {
      review_date: reviewForm.review_date,
      signal_outcome: reviewForm.signal_outcome,
      actual_fill_price: reviewForm.actual_fill_price,
      actual_shares: reviewForm.actual_shares,
      pnl_pct: reviewForm.pnl_pct,
      rule_adherence: reviewForm.rule_adherence,
      buy_logic_check: reviewForm.buy_logic_check || undefined,
      exit_emotion_or_rule: reviewForm.exit_emotion_or_rule || undefined,
      what_went_right: reviewForm.what_went_right || undefined,
      biggest_mistake: reviewForm.biggest_mistake || undefined,
      weekly_focus_weakness: reviewForm.weekly_focus_weakness || undefined,
    })
    reviewForm.buy_logic_check = ''
    reviewForm.exit_emotion_or_rule = ''
    reviewForm.what_went_right = ''
    reviewForm.biggest_mistake = ''
    reviewForm.weekly_focus_weakness = ''
    ElMessage.success('三本账复盘已入账')
    showReviewDialog.value = false
    await loadPlans()
  } finally {
    reviewing.value = false
  }
}
</script>
