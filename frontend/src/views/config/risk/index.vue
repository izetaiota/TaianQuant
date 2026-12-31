<template>
  <div class="px-3 py-4 space-y-3.5 md:px-4 md:py-4">
    <!-- 顶部标题栏 -->
    <div class="art-card-sm !px-4 !py-3.5 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="text-[15px] font-semibold text-g-800 leading-none">风控配置</h2>
        <p class="text-[12px] text-g-400 mt-1">
          管理单笔以损定量预算、一票否决（Veto）闸门、持仓巡检集中度红线与回撤静默通知规则
        </p>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <ElTag round effect="plain" type="warning" class="!h-7 !px-2.5 !text-[11px]">
          风格：{{ PROFILE_META[form.default_profile]?.label || form.default_profile }} · 单笔风险
          {{ form.risk_budget_pct }}%
        </ElTag>
        <ElButton size="small" @click="resetToPreset">
          <ArtSvgIcon icon="ri:refresh-line" class="mr-1" />重置为当前风格默认
        </ElButton>
        <ElButton type="primary" size="small" :loading="saving" @click="save">
          <ArtSvgIcon icon="ri:save-line" class="mr-1" />保存配置
        </ElButton>
      </div>
    </div>

    <!-- 1. 三套风控风格预设卡片 -->
    <div class="art-card-sm !px-4 !py-4">
      <div class="flex items-center justify-between mb-3">
        <div>
          <h3 class="text-[14px] font-semibold text-g-800">账户默认风控风格档位</h3>
          <p class="text-[11px] text-g-400 mt-0.5">
            点击切换即可载入对应集中度与止损预算预设，再在下方按需微调（直接作用于持仓巡检引擎）
          </p>
        </div>
      </div>
      <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
        <button
          v-for="(meta, key) in PROFILE_META"
          :key="key"
          type="button"
          class="text-left rounded-xl p-3.5 border-2 transition-all cursor-pointer"
          :class="
            form.default_profile === key
              ? 'border-primary bg-primary/5 shadow-xs'
              : 'border-g-200 hover:border-g-300 bg-white'
          "
          @click="selectProfile(key as ProfileKey)"
        >
          <div class="flex items-center justify-between mb-1.5">
            <div class="flex items-center gap-2">
              <Icon :icon="meta.icon" class="text-[17px]" :style="{ color: meta.color }" />
              <span class="text-[13px] font-semibold text-g-800">{{ meta.label }}</span>
            </div>
            <ElTag v-if="form.default_profile === key" size="small" type="primary" round>当前使用</ElTag>
          </div>
          <p class="text-[11px] text-g-500 leading-relaxed">{{ meta.desc }}</p>
        </button>
      </div>
    </div>

    <div class="grid grid-cols-1 xl:grid-cols-12 gap-3.5 items-start">
      <!-- 2. 单笔交易定仓 & 一票否决闸门 -->
      <div class="art-card-sm !px-4 !py-4 xl:col-span-6 space-y-4">
        <div>
          <h3 class="text-[14px] font-semibold text-g-800">单笔交易以损定量与 Veto 闸门</h3>
          <p class="text-[11px] text-g-400 mt-0.5">
            控制开仓建议上限股数（Q_max）、Space/Risk 门槛及结构信号否决开关
          </p>
        </div>

        <ElForm label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-3">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-x-4">
            <ElFormItem label="单笔风险预算占总资产（%）">
              <ElInputNumber
                v-model="form.risk_budget_pct"
                :min="0.1"
                :max="5.0"
                :step="0.25"
                :precision="2"
                controls-position="right"
                class="w-full"
              />
            </ElFormItem>
            <ElFormItem label="默认参考止损幅度（%）">
              <ElInputNumber
                v-model="form.default_stop_loss_pct"
                :min="1"
                :max="30"
                :step="1"
                :precision="1"
                controls-position="right"
                class="w-full"
              />
            </ElFormItem>
            <ElFormItem label="最低空间风险比 Space/Risk">
              <ElInputNumber
                v-model="form.min_space_risk_ratio"
                :min="0.5"
                :max="5"
                :step="0.1"
                :precision="2"
                controls-position="right"
                class="w-full"
              />
            </ElFormItem>
            <ElFormItem label="最大追高偏离幅度（%）">
              <ElInputNumber
                v-model="form.max_chase_premium_pct"
                :min="0"
                :max="15"
                :step="0.5"
                :precision="1"
                controls-position="right"
                class="w-full"
              />
            </ElFormItem>
          </div>
        </ElForm>

        <div class="rounded-lg border border-g-200 bg-g-50/60 p-3 space-y-2.5">
          <div class="text-[12px] font-medium text-g-700">一票否决（Veto Gates）与仓位护栏</div>
          <div class="flex items-center justify-between text-[12px]">
            <span class="text-g-600">高开假阴线（gap_open_fade）入场预警拦截</span>
            <ElSwitch v-model="form.veto_gap_open_fade" />
          </div>
          <div class="flex items-center justify-between text-[12px]">
            <span class="text-g-600">一字涨跌停 / 停牌流动性拒单校验</span>
            <ElSwitch v-model="form.veto_limit_or_halt" />
          </div>
          <div class="flex items-center justify-between text-[12px]">
            <span class="text-g-600">解禁 / 减持 / 问询风险事件警示拦截</span>
            <ElSwitch v-model="form.veto_event_risk" />
          </div>
          <div class="flex items-center justify-between text-[12px]">
            <span class="text-g-600">情绪退潮或冰点期建议仓位折半</span>
            <ElSwitch v-model="form.halve_in_downturn" />
          </div>
        </div>
      </div>

      <!-- 3. 组合持仓巡检集中度与回撤熔断 -->
      <div class="art-card-sm !px-4 !py-4 xl:col-span-6 space-y-4">
        <div>
          <h3 class="text-[14px] font-semibold text-g-800">持仓巡检集中度与回撤熔断红线</h3>
          <p class="text-[11px] text-g-400 mt-0.5">
            覆盖四维持仓巡检（状态 / 抗风险 / 分散度 / 风格匹配）参考上限与告警静默规则
          </p>
        </div>

        <ElForm label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-3">
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-x-4">
            <ElFormItem label="单只持仓上限（%）">
              <ElInputNumber v-model="form.max_single_pct" :min="5" :max="100" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>
            <ElFormItem label="前三大持仓上限（%）">
              <ElInputNumber v-model="form.max_top3_pct" :min="15" :max="100" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>
            <ElFormItem label="最低现金下限（%）">
              <ElInputNumber v-model="form.min_cash_pct" :min="0" :max="90" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>

            <ElFormItem label="单一题材上限（%）">
              <ElInputNumber v-model="form.theme_limit_pct" :min="10" :max="100" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>
            <ElFormItem label="高风险仓位上限（%）">
              <ElInputNumber v-model="form.max_high_risk_pct" :min="5" :max="100" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>
            <ElFormItem label="短线题材上限（%）">
              <ElInputNumber v-model="form.max_short_term_pct" :min="5" :max="100" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>

            <ElFormItem label="总止损敞口上限（%）">
              <ElInputNumber v-model="form.max_stop_risk_pct" :min="1" :max="30" :step="1" controls-position="right" class="w-full" />
            </ElFormItem>
            <ElFormItem label="高波动年化阈值（%）">
              <ElInputNumber v-model="form.high_vol_threshold" :min="20" :max="150" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>
            <ElFormItem label="抱团高相关阈值">
              <ElInputNumber
                v-model="form.high_corr_threshold"
                :min="0.4"
                :max="0.95"
                :step="0.05"
                :precision="2"
                controls-position="right"
                class="w-full"
              />
            </ElFormItem>

            <ElFormItem label="个股深亏预警（%）">
              <ElInputNumber v-model="form.deep_loss_threshold" :min="-50" :max="-5" :step="5" controls-position="right" class="w-full" />
            </ElFormItem>
            <ElFormItem label="单日回撤警示（%）">
              <ElInputNumber
                v-model="form.daily_drawdown_warn_pct"
                :min="0.5"
                :max="10"
                :step="0.5"
                :precision="1"
                controls-position="right"
                class="w-full"
              />
            </ElFormItem>
            <ElFormItem label="阶段回撤停手线（%）">
              <ElInputNumber
                v-model="form.total_drawdown_halt_pct"
                :min="5"
                :max="50"
                :step="1"
                :precision="1"
                controls-position="right"
                class="w-full"
              />
            </ElFormItem>
          </div>
        </ElForm>

        <div class="rounded-lg border border-g-200 bg-g-50/60 p-3 space-y-2.5">
          <div class="flex items-center justify-between text-[12px]">
            <span class="font-medium text-g-700">风控推送夜间静默时段</span>
            <ElSwitch v-model="form.quiet_hours_enabled" />
          </div>
          <div v-if="form.quiet_hours_enabled" class="grid grid-cols-2 gap-3">
            <ElInput v-model="form.quiet_start" size="small" placeholder="23:00">
              <template #prepend>开始</template>
            </ElInput>
            <ElInput v-model="form.quiet_end" size="small" placeholder="08:30">
              <template #prepend>结束</template>
            </ElInput>
          </div>
          <div class="flex items-center justify-between text-[12px]">
            <span class="text-g-600">严重告警（破止损位 / 超回撤红线）突破静默立即推送</span>
            <ElSwitch v-model="form.urgent_bypass_quiet" />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { Icon } from '@iconify/vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import request from '@/utils/http'

defineOptions({ name: 'ConfigRisk' })

type ProfileKey = 'steady' | 'balanced' | 'aggressive'

const PROFILE_META: Record<ProfileKey, { label: string; icon: string; color: string; desc: string }> = {
  steady: {
    label: '保守型',
    icon: 'ri:shield-check-line',
    color: '#10b981',
    desc: '单只上限 20%、最低现金 40%、单笔风险 0.5%、最低 Space/Risk 2.0，优先保本控回撤。',
  },
  balanced: {
    label: '稳健型',
    icon: 'ri:scales-3-line',
    color: '#3b82f6',
    desc: '单只上限 30%、最低现金 20%、单笔风险 1.0%、最低 Space/Risk 1.5，均衡收益与防守。',
  },
  aggressive: {
    label: '进取型',
    icon: 'ri:rocket-line',
    color: '#f59e0b',
    desc: '单只上限 40%、最低现金 5%、单笔风险 1.5%、最低 Space/Risk 1.2，适合高胜率主线进攻。',
  },
}

const form = reactive({
  default_profile: 'balanced' as ProfileKey,
  risk_budget_pct: 1.0,
  default_stop_loss_pct: 8.0,
  min_space_risk_ratio: 1.5,
  max_chase_premium_pct: 5.0,
  veto_gap_open_fade: true,
  veto_limit_or_halt: true,
  veto_event_risk: true,
  halve_in_downturn: true,
  max_single_pct: 30.0,
  max_top3_pct: 70.0,
  min_cash_pct: 20.0,
  theme_limit_pct: 50.0,
  max_high_risk_pct: 40.0,
  max_short_term_pct: 40.0,
  max_stop_risk_pct: 8.0,
  high_vol_threshold: 60.0,
  high_corr_threshold: 0.7,
  deep_loss_threshold: -20.0,
  daily_drawdown_warn_pct: 2.5,
  total_drawdown_halt_pct: 15.0,
  quiet_hours_enabled: true,
  quiet_start: '23:00',
  quiet_end: '08:30',
  urgent_bypass_quiet: true,
})

const presets = ref<Record<string, Record<string, number>>>({})
const saving = ref(false)

function selectProfile(key: ProfileKey) {
  form.default_profile = key
  const p = presets.value[key]
  if (p) {
    Object.assign(form, p)
  }
  ElMessage.info(`已切换至「${PROFILE_META[key].label}」预设参数（可微调后保存）`)
}

async function loadConfig() {
  try {
    const res = await request.get<{ config: any; presets: any }>({
      url: '/api/config/risk',
      showErrorMessage: false,
    })
    if (res?.presets) presets.value = res.presets
    if (res?.config) Object.assign(form, res.config)
  } catch {
    /* ignore */
  }
}

async function save() {
  if (form.max_top3_pct < form.max_single_pct) {
    ElMessage.warning('前三大持仓上限不能低于单只持仓上限')
    return
  }
  saving.value = true
  try {
    await request.put({ url: '/api/config/risk', data: { ...form } })
    ElMessage.success('风控配置已保存')
  } finally {
    saving.value = false
  }
}

async function resetToPreset() {
  await ElMessageBox.confirm('将恢复当前风控档位的系统默认值并保存，确定继续？', '重置参数', { type: 'warning' })
  selectProfile(form.default_profile)
  await save()
}

onMounted(loadConfig)
</script>
