<template>
  <div class="px-3 py-4 space-y-3.5 md:px-4 md:py-4">
    <!-- 顶部标题栏 -->
    <div class="art-card-sm !px-4 !py-3.5 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="text-[15px] font-semibold text-g-800 leading-none">策略配置</h2>
        <p class="text-[12px] text-g-400 mt-1">
          统一设定回测默认撮合与费率口径、策略验收质量门槛，并集中管理策略与自定义信号资产
        </p>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <ElTag round effect="plain" class="!h-7 !px-2.5 !text-[11px]">
          {{ form.adjust_mode === 'qfq' ? '前复权 QFQ' : '不复权 RAW' }} ·
          {{ form.fill_mode === 'next_open' ? '次日开盘撮合 (T+1)' : '当日收盘撮合' }}
        </ElTag>
        <ElButton size="small" @click="resetDefaults">
          <ArtSvgIcon icon="ri:refresh-line" class="mr-1" />恢复默认
        </ElButton>
        <ElButton type="primary" size="small" :loading="saving" @click="save">
          <ArtSvgIcon icon="ri:save-line" class="mr-1" />保存配置
        </ElButton>
      </div>
    </div>

    <div class="grid grid-cols-1 xl:grid-cols-12 gap-3.5 items-start">
      <!-- 左栏：默认交易口径 & 质量验收门槛 -->
      <div class="xl:col-span-7 space-y-3.5">
        <!-- 1. 默认回测撮合与费率 -->
        <div class="art-card-sm !px-4 !py-4">
          <div class="flex items-center justify-between mb-3.5">
            <div>
              <h3 class="text-[14px] font-semibold text-g-800">默认回测基准与 A 股费用口径</h3>
              <p class="text-[11px] text-g-400 mt-0.5">
                提交单标的/组合回测且策略未单独覆写时自动采用以下默认值
              </p>
            </div>
            <ElButton size="small" plain @click="applyAsharePreset">套用 A 股标准费率</ElButton>
          </div>

          <ElForm label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-3.5">
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-x-4">
              <ElFormItem label="默认复权口径">
                <ElSelect v-model="form.adjust_mode" class="w-full">
                  <ElOption label="前复权 QFQ（推荐）" value="qfq" />
                  <ElOption label="不复权 RAW" value="raw" />
                </ElSelect>
              </ElFormItem>
              <ElFormItem label="默认撮合时点">
                <ElSelect v-model="form.fill_mode" class="w-full">
                  <ElOption label="次日开盘撮合 (T+1)" value="next_open" />
                  <ElOption label="当日收盘撮合" value="close" />
                </ElSelect>
              </ElFormItem>
              <ElFormItem label="默认初始资金（元）">
                <ElInputNumber
                  v-model="form.initial_capital"
                  :min="10000"
                  :max="100000000"
                  :step="10000"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>

              <ElFormItem label="双边佣金率（万2.5 = 0.00025）">
                <ElInputNumber
                  v-model="form.commission_rate"
                  :min="0"
                  :max="0.01"
                  :step="0.00005"
                  :precision="5"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>
              <ElFormItem label="最低单笔佣金（元）">
                <ElInputNumber
                  v-model="form.min_commission"
                  :min="0"
                  :max="50"
                  :step="1"
                  :precision="1"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>
              <ElFormItem label="卖出印花税（万5 = 0.0005）">
                <ElInputNumber
                  v-model="form.stamp_duty_rate"
                  :min="0"
                  :max="0.01"
                  :step="0.0001"
                  :precision="5"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>

              <ElFormItem label="过户费（万0.1 = 0.00001）">
                <ElInputNumber
                  v-model="form.transfer_fee_rate"
                  :min="0"
                  :max="0.001"
                  :step="0.00001"
                  :precision="6"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>
              <ElFormItem label="默认单边滑点（千1 = 0.001）">
                <ElInputNumber
                  v-model="form.slippage"
                  :min="0"
                  :max="0.02"
                  :step="0.0005"
                  :precision="4"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>
            </div>
          </ElForm>
        </div>

        <!-- 2. 策略质量验收门槛与结构/AI 参数 -->
        <div class="art-card-sm !px-4 !py-4">
          <div class="mb-3.5">
            <h3 class="text-[14px] font-semibold text-g-800">策略质量验收门槛与结构参数</h3>
            <p class="text-[11px] text-g-400 mt-0.5">
              控制研究日志（ResearchLog）通过门槛、因果分形确认窗口与 AI 有界迭代上限
            </p>
          </div>

          <ElForm label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-3">
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-x-4">
              <ElFormItem label="最少统计成交笔数">
                <ElInputNumber v-model="form.min_trades" :min="5" :max="500" :step="5" controls-position="right" class="w-full" />
              </ElFormItem>
              <ElFormItem label="最低 Newey-West t 值">
                <ElInputNumber
                  v-model="form.min_t_stat"
                  :min="0"
                  :max="5"
                  :step="0.2"
                  :precision="1"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>
              <ElFormItem label="最低验收夏普比率">
                <ElInputNumber
                  v-model="form.min_sharpe"
                  :min="0"
                  :max="5"
                  :step="0.1"
                  :precision="2"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>

              <ElFormItem label="最大允许回撤上限">
                <ElInputNumber
                  v-model="form.max_drawdown_limit"
                  :min="0.05"
                  :max="0.8"
                  :step="0.05"
                  :precision="2"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>
              <ElFormItem label="样本外留出比例 (OOS)">
                <ElInputNumber
                  v-model="form.oos_ratio"
                  :min="0.05"
                  :max="0.5"
                  :step="0.05"
                  :precision="2"
                  controls-position="right"
                  class="w-full"
                />
              </ElFormItem>
              <ElFormItem label="AI 迭代最大轮次（上限 4 轮）">
                <ElInputNumber v-model="form.ai_max_rounds" :min="1" :max="4" controls-position="right" class="w-full" />
              </ElFormItem>

              <ElFormItem label="因果分形左窗口 (Left Bars)">
                <ElInputNumber v-model="form.fractal_left" :min="1" :max="10" controls-position="right" class="w-full" />
              </ElFormItem>
              <ElFormItem label="因果分形右确认窗口 (Right)">
                <ElInputNumber v-model="form.fractal_right" :min="1" :max="5" controls-position="right" class="w-full" />
              </ElFormItem>
            </div>
          </ElForm>
        </div>
      </div>

      <!-- 右栏：策略与自定义信号资产总览 -->
      <div class="xl:col-span-5 space-y-3.5">
        <div class="art-card-sm !px-4 !py-4">
          <div class="flex items-center justify-between mb-3">
            <div>
              <h3 class="text-[14px] font-semibold text-g-800">策略库资产（{{ strategies.length }}）</h3>
              <p class="text-[11px] text-g-400 mt-0.5">来自 backtest 策略表，支持快速新建与归档</p>
            </div>
            <div class="flex items-center gap-1.5">
              <ElButton size="small" plain @click="newStrategyOpen = true">新建策略</ElButton>
              <ElButton size="small" type="primary" plain @click="router.push('/quant/backtest')">去回测 →</ElButton>
            </div>
          </div>

          <ElTable :data="strategies" v-loading="loadingAssets" size="small" border max-height="260" style="width: 100%">
            <ElTableColumn prop="name" label="策略名称" min-width="110" show-overflow-tooltip />
            <ElTableColumn prop="strategy_type" label="类型" width="84" align="center">
              <template #default="{ row }">
                <ElTag size="small" effect="plain">{{ TYPE_LABELS[row.strategy_type] || row.strategy_type }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn prop="status" label="状态" width="76" align="center">
              <template #default="{ row }">
                <ElTag size="small" :type="row.status === 'active' ? 'success' : 'info'">
                  {{ row.status === 'active' ? '启用' : row.status }}
                </ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="72" align="center">
              <template #default="{ row }">
                <ElButton
                  v-if="row.status !== 'archived'"
                  link
                  type="danger"
                  size="small"
                  @click="handleArchiveStrategy(row)"
                >
                  归档
                </ElButton>
                <span v-else class="text-[11px] text-g-400">—</span>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>

        <div class="art-card-sm !px-4 !py-4">
          <div class="flex items-center justify-between mb-3">
            <div>
              <h3 class="text-[14px] font-semibold text-g-800">自定义信号规则（{{ signals.length }}）</h3>
              <p class="text-[11px] text-g-400 mt-0.5">选股器 / 回测 / 收盘监控共用白名单规则</p>
            </div>
            <ElButton size="small" type="primary" plain @click="router.push('/quant/screener')">管理信号 →</ElButton>
          </div>

          <ElTable :data="signals" v-loading="loadingAssets" size="small" border max-height="230" style="width: 100%">
            <ElTableColumn prop="name" label="信号名称" min-width="120" show-overflow-tooltip />
            <ElTableColumn prop="logic" label="组合" width="66" align="center" />
            <ElTableColumn label="条件数" width="70" align="center">
              <template #default="{ row }">{{ row.conditions?.length || 0 }}</template>
            </ElTableColumn>
            <ElTableColumn label="状态" width="70" align="center">
              <template #default="{ row }">
                <ElTag size="small" :type="row.enabled ? 'success' : 'info'">
                  {{ row.enabled ? '启用' : '停用' }}
                </ElTag>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
      </div>
    </div>

    <!-- 新建快速策略弹窗 -->
    <ElDialog v-model="newStrategyOpen" title="新建基础策略模板" width="440px">
      <ElForm label-position="top">
        <ElFormItem label="策略名称" required>
          <ElInput v-model="newStrategy.name" placeholder="例如：双均线趋势 T+1" />
        </ElFormItem>
        <ElFormItem label="策略类型">
          <ElSelect v-model="newStrategy.strategy_type" class="w-full">
            <ElOption label="均线交叉 (ma_cross)" value="ma_cross" />
            <ElOption label="RSI 超买超卖 (rsi)" value="rsi" />
            <ElOption label="MACD 金叉死叉 (macd)" value="macd" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="参数摘要（JSON）">
          <ElInput v-model="newStrategy.paramsText" type="textarea" :rows="3" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="newStrategyOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="creatingStrategy" @click="submitNewStrategy">创建</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import request from '@/utils/http'
import { createStrategy, fetchCustomSignals, fetchStrategies, type CustomSignal, type Strategy } from '@/api/quant'

defineOptions({ name: 'ConfigStrategy' })

const router = useRouter()

const TYPE_LABELS: Record<string, string> = {
  ma_cross: '双均线',
  rsi: 'RSI',
  macd: 'MACD',
  custom: '自定义信号',
}

const DEFAULTS = {
  adjust_mode: 'qfq',
  fill_mode: 'next_open',
  initial_capital: 1000000,
  commission_rate: 0.00025,
  min_commission: 5.0,
  stamp_duty_rate: 0.0005,
  transfer_fee_rate: 0.00001,
  slippage: 0.001,
  min_trades: 30,
  min_t_stat: 2.0,
  min_sharpe: 0.8,
  max_drawdown_limit: 0.25,
  oos_ratio: 0.2,
  fractal_left: 3,
  fractal_right: 2,
  ai_max_rounds: 4,
}

const form = reactive({ ...DEFAULTS })
const saving = ref(false)
const loadingAssets = ref(false)
const strategies = ref<Strategy[]>([])
const signals = ref<CustomSignal[]>([])

const newStrategyOpen = ref(false)
const creatingStrategy = ref(false)
const newStrategy = reactive({
  name: '',
  strategy_type: 'ma_cross',
  paramsText: '{"fast": 5, "slow": 20}',
})

function applyAsharePreset() {
  form.commission_rate = 0.00025
  form.min_commission = 5.0
  form.stamp_duty_rate = 0.0005
  form.transfer_fee_rate = 0.00001
  form.slippage = 0.001
  ElMessage.success('已填入 A 股现行标准费率（记得点击保存配置）')
}

async function loadAll() {
  loadingAssets.value = true
  try {
    const [cfg, sList, sigList] = await Promise.allSettled([
      request.get<typeof DEFAULTS>({ url: '/api/config/strategy', showErrorMessage: false }),
      fetchStrategies(),
      fetchCustomSignals(false),
    ])
    if (cfg.status === 'fulfilled' && cfg.value) Object.assign(form, cfg.value)
    if (sList.status === 'fulfilled' && Array.isArray(sList.value)) strategies.value = sList.value
    if (sigList.status === 'fulfilled' && Array.isArray(sigList.value)) signals.value = sigList.value
  } finally {
    loadingAssets.value = false
  }
}

async function save() {
  saving.value = true
  try {
    await request.put({ url: '/api/config/strategy', data: { ...form } })
    ElMessage.success('策略配置已保存')
  } finally {
    saving.value = false
  }
}

async function resetDefaults() {
  await ElMessageBox.confirm('将恢复默认回测口径与验收门槛并保存，确定继续？', '恢复默认', { type: 'warning' })
  Object.assign(form, DEFAULTS)
  await save()
}

async function handleArchiveStrategy(row: Strategy) {
  await ElMessageBox.confirm(`确定归档策略「${row.name}」吗？`, '归档策略', { type: 'warning' })
  await request.del({ url: `/api/v1/backtest/strategies/${row.id}` })
  ElMessage.success('策略已归档')
  strategies.value = await fetchStrategies()
}

async function submitNewStrategy() {
  if (!newStrategy.name.trim()) {
    ElMessage.warning('请填写策略名称')
    return
  }
  let parsedParams: Record<string, unknown> = {}
  try {
    parsedParams = JSON.parse(newStrategy.paramsText || '{}')
  } catch {
    ElMessage.error('参数不是合法 JSON')
    return
  }
  creatingStrategy.value = true
  try {
    await createStrategy({
      name: newStrategy.name.trim(),
      strategy_type: newStrategy.strategy_type,
      params: { ...parsedParams, fill_mode: form.fill_mode },
    })
    ElMessage.success('策略创建成功')
    newStrategyOpen.value = false
    newStrategy.name = ''
    strategies.value = await fetchStrategies()
  } finally {
    creatingStrategy.value = false
  }
}

onMounted(loadAll)
</script>
