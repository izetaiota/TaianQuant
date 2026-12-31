<template>
  <div class="px-5 py-4 max-w-[1280px] mx-auto space-y-4">

    <!-- 顶部标题条（极简对齐，不与上方系统页签重复导航按钮） -->
    <div class="art-card-sm !px-5 !py-3.5 flex items-center justify-between gap-4 flex-wrap">
      <div class="flex items-center gap-3 min-w-0">
        <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0 bg-indigo-50 text-indigo-600">
          <Icon icon="ri:robot-2-line" class="text-[20px]" />
        </div>
        <div class="min-w-0">
          <div class="flex items-center gap-2 flex-wrap">
            <h2 class="text-[15px] font-semibold text-slate-900 leading-none">AI 股票智能分析</h2>
            <span class="badge-pill">沪深北 A 股</span>
            <span class="badge-pill is-muted">证据编号校验</span>
          </div>
          <p class="text-[12px] text-slate-500 mt-1">
            多智能体并行分析技术面、基本面与消息面；Deep 模式自动启用阶段隔离交叉质证
          </p>
        </div>
      </div>
    </div>

    <!-- 主体双栏：左侧参数配置 + 右侧等底对齐发射台 -->
    <div class="flex flex-col lg:flex-row gap-4 items-stretch">
      <!-- 左侧配置列 -->
      <div class="flex-1 w-full space-y-4 min-w-0">

        <!-- 1. 分析标的 -->
        <div class="art-card-sm !px-5 !py-4">
          <div class="flex items-center justify-between gap-2 mb-3">
            <div class="section-title">分析标的</div>
            <el-button
              v-if="form.ts_code"
              link
              type="primary"
              size="small"
              @click="router.push({ path: '/analysis/tools', query: { tab: 'tear-sheet', ts_code: form.ts_code } })"
            >
              公司一页纸 →
            </el-button>
          </div>

          <el-form ref="formRef" :model="form" :rules="rules" class="grid grid-cols-1 sm:grid-cols-2 gap-3" size="default">
            <el-form-item prop="ts_code" style="margin-bottom:0">
              <el-autocomplete
                v-model="form.ts_code"
                :fetch-suggestions="searchStock"
                placeholder="输入代码或简称，如 600519 / 贵州茅台"
                style="width:100%"
                :trigger-on-focus="false"
                clearable
                @select="onStockSelect"
              >
                <template #default="{ item }">
                  <div class="flex items-center gap-2 py-0.5">
                    <span class="font-semibold text-[13px] min-w-[90px] text-primary">{{ item.ts_code }}</span>
                    <span class="flex-1 text-[13px]">{{ item.name }}</span>
                    <el-tag size="small" type="info">{{ item.market }}</el-tag>
                  </div>
                </template>
              </el-autocomplete>
            </el-form-item>
            <el-form-item prop="stock_name" style="margin-bottom:0">
              <el-input v-model="form.stock_name" placeholder="股票名称（选定后自动填入）" clearable />
            </el-form-item>
          </el-form>

          <div class="mt-2.5 flex items-center gap-1.5 flex-wrap">
            <span class="text-[11px] text-slate-400 mr-0.5">常用：</span>
            <button
              v-for="s in QUICK_STOCKS"
              :key="s.ts_code"
              type="button"
              class="quick-chip"
              :class="{ active: form.ts_code === s.ts_code }"
              @click="onStockSelect(s)"
            >
              {{ s.name }} <span>{{ s.ts_code.slice(0, 6) }}</span>
            </button>
          </div>

          <!-- 选中股票后自动展示紧凑的数据就绪条 -->
          <div v-if="form.ts_code" class="quality-strip mt-3">
            <div class="flex items-center gap-2 flex-wrap">
              <span class="text-[12px] font-medium text-slate-700">数据就绪检查</span>
              <el-tag v-if="quality" size="small" effect="plain" type="info">
                {{ quality.market_board }} ±{{ quality.limit_pct }}%
              </el-tag>
              <el-tag
                v-if="quality"
                size="small"
                :type="quality.overall_status === 'ok' ? 'success' : quality.overall_status === 'blocked' ? 'danger' : 'warning'"
              >
                {{ quality.overall_status === 'ok' ? '数据就绪' : quality.overall_status === 'blocked' ? '存在阻断缺失' : '存在提醒项' }}
              </el-tag>
              <div class="ml-auto flex items-center gap-2">
                <el-button
                  v-if="quality && quality.overall_status !== 'ok'"
                  size="small"
                  type="primary"
                  plain
                  :loading="syncingStock"
                  @click="handleSyncStock"
                >
                  补齐数据
                </el-button>
                <el-button size="small" link :loading="loadingQuality" @click="runQualityCheck(true)">
                  重新自检
                </el-button>
              </div>
            </div>
            <div v-if="loadingQuality" class="mt-1.5 text-[11px] text-slate-400">正在校验本地行情与财报完整性...</div>
            <div v-else-if="quality" class="mt-2 space-y-1.5">
              <div class="flex flex-wrap gap-1.5">
                <el-tag
                  v-for="chk in quality.checks"
                  :key="chk.module"
                  size="small"
                  :type="chk.status === 'ok' ? 'success' : chk.blocking ? 'danger' : 'warning'"
                  effect="light"
                >
                  {{ chk.label }}{{ chk.data_date ? ` (${chk.data_date})` : '' }}
                </el-tag>
              </div>
              <div v-if="qualityIssues.length" class="text-[11px] text-slate-500 space-y-0.5 leading-relaxed">
                <div v-for="(msg, idx) in qualityIssues" :key="idx">• {{ msg }}</div>
              </div>
            </div>
          </div>
        </div>

        <!-- 2. 模型配置（单一简洁操作栏，无重复按钮） -->
        <div class="art-card-sm !px-5 !py-4">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <div class="flex items-center gap-2">
              <span class="section-title">模型选择</span>
              <span class="text-[11.5px] text-slate-400">分析师与研究总监可分别指定模型</span>
            </div>
            <div class="flex items-center gap-2">
              <el-button size="small" plain @click="customModelDialogOpen = true">
                <Icon icon="ri:add-line" class="mr-0.5" />自定义模型
              </el-button>
              <el-button link type="primary" size="small" @click="router.push('/config/model')">
                大模型配置 →
              </el-button>
              <el-tooltip content="刷新模型列表" placement="top">
                <el-icon
                  class="cursor-pointer text-slate-400 hover:text-primary"
                  :class="{ rotating: loadingProviders }"
                  style="font-size:14px"
                  @click="loadProviders()"
                ><RefreshRight /></el-icon>
              </el-tooltip>
            </div>
          </div>

          <div v-if="loadingProviders" class="mt-3 text-slate-400 text-[12.5px] flex items-center gap-2">
            <el-icon class="rotating"><Loading /></el-icon> 加载可用模型中...
          </div>

          <div v-else-if="providers.length === 0" class="empty-model-notice mt-3">
            <Icon icon="ri:information-line" class="text-slate-500 text-[16px] flex-shrink-0" />
            <span class="text-[12.5px] text-slate-600">
              尚未检测到已配置的大模型 API Key，请点击右上角 <b>自定义模型</b> 或前往 <b>大模型配置</b> 填写。
            </span>
          </div>

          <div v-else class="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3.5">
            <!-- 分析师模型 -->
            <div class="model-role-box">
              <div class="flex items-center justify-between mb-2">
                <span class="text-[12px] font-semibold text-slate-700">分析师模型</span>
                <span class="text-[11px] text-slate-400">并行解读 · 速度优先</span>
              </div>
              <div class="grid grid-cols-2 gap-2">
                <div
                  v-for="p in providers" :key="'fast-' + p.id"
                  class="select-tile"
                  :class="{ selected: form.provider === p.id }"
                  @click="form.provider = p.id"
                >
                  <div class="flex items-center gap-1.5 min-w-0">
                    <img v-if="getProviderMeta(p.id).logoImg" :src="getProviderMeta(p.id).logoImg" class="w-4 h-4 object-contain flex-shrink-0" />
                    <Icon v-else :icon="getProviderMeta(p.id).icon" class="text-[14px] text-slate-600 flex-shrink-0" />
                    <span class="text-[12px] font-semibold text-slate-800 truncate">{{ p.name || getProviderMeta(p.id).name }}</span>
                  </div>
                  <div class="text-[10.5px] text-slate-400 truncate mt-0.5">{{ p.model }}</div>
                </div>
              </div>
            </div>

            <!-- 研究总监模型 -->
            <div class="model-role-box">
              <div class="flex items-center justify-between mb-2">
                <span class="text-[12px] font-semibold text-slate-700">研究总监 / 质证模型</span>
                <span class="text-[11px] text-slate-400">
                  {{ form.deep_provider === form.provider || !form.deep_provider ? '同分析师' : getProviderLabel(form.deep_provider) }}
                </span>
              </div>
              <div class="grid grid-cols-2 gap-2">
                <div
                  v-for="p in providers" :key="'deep-' + p.id"
                  class="select-tile"
                  :class="{ selected: form.deep_provider === p.id }"
                  @click="form.deep_provider = p.id"
                >
                  <div class="flex items-center gap-1.5 min-w-0">
                    <img v-if="getProviderMeta(p.id).logoImg" :src="getProviderMeta(p.id).logoImg" class="w-4 h-4 object-contain flex-shrink-0" />
                    <Icon v-else :icon="getProviderMeta(p.id).icon" class="text-[14px] text-slate-600 flex-shrink-0" />
                    <span class="text-[12px] font-semibold text-slate-800 truncate">{{ p.name || getProviderMeta(p.id).name }}</span>
                  </div>
                  <div class="text-[10.5px] text-slate-400 truncate mt-0.5">{{ p.model }}</div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- 3. 分析深度（横向 3 等分紧凑卡片，克制统一单主色） -->
        <div class="art-card-sm !px-5 !py-4">
          <div class="section-title mb-3">分析深度</div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <div
              v-for="d in depthOptions"
              :key="d.value"
              class="horiz-tile"
              :class="{ selected: form.analysis_depth === d.value }"
              @click="form.analysis_depth = d.value as 'quick' | 'standard' | 'deep'"
            >
              <div class="tile-icon">
                <Icon :icon="d.icon" class="text-[16px]" />
              </div>
              <div class="min-w-0 flex-1">
                <div class="flex items-center justify-between gap-1">
                  <span class="text-[13px] font-semibold text-slate-800">{{ d.label }}</span>
                  <span class="text-[11px] text-slate-400">{{ d.time }}</span>
                </div>
                <div class="text-[11px] text-slate-500 mt-0.5 truncate">{{ d.desc }}</div>
              </div>
            </div>
          </div>
        </div>

        <!-- 4. 分析师团队（横向 3 等分紧凑卡片，统一克制高亮） -->
        <div class="art-card-sm !px-5 !py-4">
          <div class="flex items-center justify-between mb-3">
            <span class="section-title">分析师团队</span>
            <span class="text-[11.5px] text-slate-400">已选 {{ form.analyst_types.length }} / 3 维度</span>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <div
              v-for="a in analystOptions"
              :key="a.value"
              class="horiz-tile"
              :class="{ selected: form.analyst_types.includes(a.value) }"
              @click="toggleAnalyst(a.value)"
            >
              <div class="tile-icon">
                <Icon :icon="a.icon" class="text-[16px]" />
              </div>
              <div class="min-w-0 flex-1">
                <div class="flex items-center justify-between gap-1">
                  <span class="text-[13px] font-semibold text-slate-800">{{ a.label }}</span>
                  <Icon
                    :icon="form.analyst_types.includes(a.value) ? 'ri:checkbox-circle-fill' : 'ri:checkbox-blank-circle-line'"
                    class="text-[15px] flex-shrink-0"
                    :class="form.analyst_types.includes(a.value) ? 'text-primary' : 'text-slate-300'"
                  />
                </div>
                <div class="text-[11px] text-slate-500 mt-0.5 truncate">{{ a.desc }}</div>
              </div>
            </div>
          </div>
        </div>

      </div>

      <!-- 右侧发射台（与左侧对齐收口，无多余堆积或悬空） -->
      <div class="w-full lg:w-[310px] flex-shrink-0 flex flex-col gap-4">

        <!-- 发射台摘要 & 主 CTA -->
        <div class="art-card-sm !px-4 !py-4">
          <div class="flex items-center justify-between mb-3">
            <span class="section-title">任务确认</span>
            <el-tag v-if="form.analysis_depth === 'deep'" size="small" type="primary" effect="light">含交叉质证</el-tag>
          </div>

          <div class="summary-rows">
            <div class="summary-row">
              <span>分析标的</span>
              <b>{{ form.ts_code ? `${form.stock_name || ''} (${form.ts_code})` : '待选择 A 股' }}</b>
            </div>
            <div class="summary-row">
              <span>执行模型</span>
              <b>{{ activeModelLabel }}</b>
            </div>
            <div class="summary-row">
              <span>深度与维度</span>
              <b>{{ selectedDepthMeta.label }} · {{ form.analyst_types.length }} 维度{{ form.analysis_depth === 'deep' ? ' + 质证' : '' }}</b>
            </div>
            <div v-if="quality" class="summary-row">
              <span>数据检查</span>
              <b :class="quality.overall_status === 'ok' ? 'text-emerald-600' : 'text-amber-600'">
                {{ quality.overall_status === 'ok' ? '就绪' : '建议先补齐' }}
              </b>
            </div>
          </div>

          <el-button
            type="primary"
            size="large"
            class="mt-3.5"
            :loading="submitting"
            :disabled="form.analyst_types.length === 0 || !form.ts_code || providers.length === 0"
            @click="handleSubmit"
            style="width:100%;height:42px;font-size:14px;font-weight:600;border-radius:9px"
          >
            <Icon v-if="!submitting" icon="ri:send-plane-line" class="mr-1.5 text-[15px]" />
            {{ submitBtnText }}
          </el-button>

          <p class="mt-2.5 text-[11px] text-slate-400 leading-relaxed">
            所有事实与价位均以本地结构化证据为准，不构成投资建议。
          </p>
        </div>

        <!-- 协作流程 -->
        <div class="art-card-sm !px-4 !py-4 flex-1 flex flex-col justify-between">
          <div>
            <div class="section-title mb-3">分析流程</div>
            <div class="space-y-3">
              <div v-for="info in analysisInfo" :key="info.title" class="flex gap-2.5 items-start">
                <div class="w-6 h-6 rounded-md flex items-center justify-center flex-shrink-0 bg-slate-100 text-slate-600 mt-0.5">
                  <Icon :icon="info.icon" class="text-[13.5px]" />
                </div>
                <div>
                  <div class="text-[12px] font-semibold text-slate-700 leading-tight">{{ info.title }}</div>
                  <div class="text-[11px] text-slate-400 leading-snug mt-0.5">{{ info.desc }}</div>
                </div>
              </div>
            </div>
          </div>

          <!-- 紧凑最近记录链接 -->
          <div class="pt-3 mt-4 border-t border-slate-100">
            <div class="flex items-center justify-between mb-1.5">
              <span class="text-[12px] font-semibold text-slate-700">最近分析</span>
              <el-button link type="primary" size="small" @click="router.push('/analysis/tasks')">全部 →</el-button>
            </div>
            <div v-if="recentTasks.length === 0" class="text-[11px] text-slate-400">
              暂无历史分析任务
            </div>
            <div v-else class="space-y-1.5">
              <div
                v-for="t in recentTasks"
                :key="t.task_id"
                class="recent-task-item"
                @click="router.push(`/analysis/detail/${t.task_id}`)"
              >
                <span class="text-[12px] text-slate-700 truncate">{{ t.stock_name }} ({{ t.ts_code }})</span>
                <el-tag size="small" :type="t.status === 'success' ? 'success' : t.status === 'failed' ? 'danger' : 'info'">
                  {{ t.status === 'success' ? '完成' : t.status === 'failed' ? '失败' : '进行中' }}
                </el-tag>
              </div>
            </div>
          </div>
        </div>

      </div>
    </div>

    <!-- WorkBuddy 风格添加 / 编辑自定义模型弹窗 -->
    <CustomModelDialog
      v-model:visible="customModelDialogOpen"
      :custom-models="customModels"
      @saved="(id) => loadProviders(false, id)"
      @deleted="() => loadProviders(true)"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, FormInstance } from 'element-plus'
import { Loading, RefreshRight } from '@element-plus/icons-vue'
import { Icon } from '@iconify/vue'
import request from '@/utils/http'
import {
  fetchAnalysisTasks,
  fetchStockDataQuality,
  submitStockAnalysis,
  type AnalysisListItem,
  type StockDataQualityResult,
} from '@/api/analysis'
import { fetchConfiguredLlmProviders, type ConfiguredLlmProvider } from '@/api/llm'
import CustomModelDialog from '@/views/quant/ai-chat/modules/CustomModelDialog.vue'

const router = useRouter()
const route = useRoute()
const formRef = ref<FormInstance>()
const submitting = ref(false)
const loadingProviders = ref(true)
const providers = ref<ConfiguredLlmProvider[]>([])
const customModelDialogOpen = ref(false)
const loadingQuality = ref(false)
const syncingStock = ref(false)
const quality = ref<StockDataQualityResult | null>(null)
const recentTasks = ref<AnalysisListItem[]>([])

const qualityIssues = computed(() =>
  (quality.value?.checks || []).flatMap((c) => c.issues.map((i) => `[${c.label}] ${i}`))
)

const customModels = computed(() => providers.value.filter((p) => p.isCustom))

const QUICK_STOCKS = [
  { ts_code: '600519.SH', name: '贵州茅台' },
  { ts_code: '000001.SZ', name: '平安银行' },
  { ts_code: '300750.SZ', name: '宁德时代' },
  { ts_code: '601318.SH', name: '中国平安' },
  { ts_code: '002594.SZ', name: '比亚迪' },
]

const form = ref({
  ts_code: '',
  stock_name: '',
  market_type: 'A',
  analysis_depth: 'standard' as 'quick' | 'standard' | 'deep',
  analyst_types: ['market', 'fundamentals', 'news'] as string[],
  provider: null as string | null,
  deep_provider: null as string | null,
})

const rules = {
  ts_code: [{ required: true, message: '请输入股票代码', trigger: 'blur' }],
  stock_name: [{ required: true, message: '请输入股票名称', trigger: 'blur' }],
}

const PROVIDER_META: Record<string, { name: string; icon: string; logoImg: string }> = {
  gpt:         { name: 'GPT',        icon: 'simple-icons:openai',       logoImg: '/icons/openai.svg' },
  openai:      { name: 'GPT',        icon: 'simple-icons:openai',       logoImg: '/icons/openai.svg' },
  claude:      { name: 'Claude',     icon: 'simple-icons:anthropic',    logoImg: '/icons/claude.svg' },
  gemini:      { name: 'Gemini',     icon: 'simple-icons:googlegemini', logoImg: '/icons/gemini.svg' },
  xai:         { name: 'Grok',       icon: 'simple-icons:x',            logoImg: '/icons/grok.svg' },
  deepseek:    { name: 'DeepSeek',   icon: 'simple-icons:deepseek',     logoImg: '/icons/deepseek.svg' },
  glm:         { name: 'GLM 智谱',   icon: 'simple-icons:zhipuai',      logoImg: '/icons/zhipu.svg' },
  kimi:        { name: 'Kimi',       icon: 'ri:moon-line',              logoImg: '/icons/kimi.svg' },
  doubao:      { name: '豆包',       icon: 'ri:chat-smile-3-line',      logoImg: '/icons/doubao.svg' },
  qwen:        { name: '千问 Qwen',  icon: 'simple-icons:alibabacloud', logoImg: '/icons/qwen.svg' },
  minimax:     { name: 'MiniMax',    icon: 'ri:robot-line',             logoImg: '/icons/minimax.svg' },
  siliconflow: { name: '硅基流动',   icon: 'ri:cpu-line',               logoImg: '/icons/siliconcloud.svg' },
  openrouter:  { name: 'OpenRouter', icon: 'ri:shuffle-line',           logoImg: '/icons/openrouter.svg' },
}

function getProviderMeta(id: string) {
  return PROVIDER_META[id] ?? { name: id, icon: 'ri:robot-line', logoImg: '' }
}

function getProviderLabel(id: string | null) {
  if (!id) return '未选择'
  const hit = providers.value.find((p) => p.id === id)
  return hit?.name || getProviderMeta(id).name
}

const depthOptions = [
  { value: 'quick',    icon: 'ri:flashlight-line', label: '快速', time: '约 1 分钟', desc: '快速扫描核心面' },
  { value: 'standard', icon: 'ri:compass-3-line',  label: '标准', time: '约 3 分钟', desc: '日常投研推荐' },
  { value: 'deep',     icon: 'ri:microscope-line', label: '深度', time: '约 5 分钟', desc: '含阶段隔离质证' },
]

const analystOptions = [
  { value: 'market',       icon: 'ri:line-chart-line',  label: '技术面', desc: '因果结构 · CYQ · 指标' },
  { value: 'fundamentals', icon: 'ri:file-list-3-line', label: '基本面', desc: 'PE分位 · 利润 · 现金流' },
  { value: 'news',         icon: 'ri:newspaper-line',   label: '消息面', desc: '公告正文 · 大宗 · 舆情' },
]

const analysisInfo = [
  { icon: 'ri:line-chart-line', title: '1. 三维度并行取证', desc: '技术、基本面、消息面基于冻结证据编号并行输出论断' },
  { icon: 'ri:sword-line',      title: '2. 交叉质证（Deep）', desc: '禁用外部工具，拆解多空分歧并给出可验证的证伪条件' },
  { icon: 'ri:award-line',      title: '3. 总监裁决与校验', desc: '生成 7 要素锚点方案，程序逐条校验引用与数字' },
]

const selectedDepthMeta = computed(() => depthOptions.find((d) => d.value === form.value.analysis_depth) || depthOptions[1])
const activeModelLabel = computed(() => {
  if (providers.value.length === 0) return '待配置模型'
  return form.value.provider ? getProviderLabel(form.value.provider) : '待选择'
})
const submitBtnText = computed(() => {
  if (submitting.value) return '正在提交分析任务...'
  if (!form.value.ts_code) return '请先选择 A 股标的'
  if (providers.value.length === 0) return '请先配置可用大模型'
  if (form.value.analyst_types.length === 0) return '请至少保留 1 位分析师'
  return '开始 AI 智能分析'
})

function toggleAnalyst(val: string) {
  const idx = form.value.analyst_types.indexOf(val)
  if (idx >= 0) {
    form.value.analyst_types.splice(idx, 1)
  } else {
    form.value.analyst_types.push(val)
  }
}

function searchStock(query: string, cb: (suggestions: any[]) => void): void {
  if (!query || query.length < 1) { cb([]); return }
  request.get<any[]>({
    url: '/api/v1/market/stock/search',
    params: { q: query, limit: 10 },
    showErrorMessage: false,
  }).then((items) => {
    cb(Array.isArray(items) ? items.map((s: any) => ({ ...s, value: s.ts_code })) : [])
  }).catch(() => cb([]))
}

async function runQualityCheck(force = false) {
  const code = form.value.ts_code.trim().toUpperCase()
  if (!code || code.length < 6) {
    quality.value = null
    return
  }
  if (!force && quality.value?.ts_code?.toUpperCase() === code) {
    return
  }
  loadingQuality.value = true
  try {
    quality.value = await fetchStockDataQuality(code)
  } catch {
    quality.value = null
  } finally {
    loadingQuality.value = false
  }
}

async function handleSyncStock() {
  const code = form.value.ts_code.trim()
  if (!code) return
  syncingStock.value = true
  try {
    await request.post({ url: `/api/v1/market/sync-stock/${encodeURIComponent(code)}` })
    ElMessage.success('个股行情已同步，正在重新自检')
    await runQualityCheck(true)
  } catch {
    ElMessage.error('同步失败，请稍后重试')
  } finally {
    syncingStock.value = false
  }
}

function onStockSelect(item: any) {
  form.value.ts_code = item.ts_code
  form.value.stock_name = item.name || item.stock_name || ''
}

watch(
  () => form.value.ts_code,
  (val) => {
    const clean = (val || '').trim()
    if (/^\d{6}(\.(SH|SZ|BJ))?$/i.test(clean)) {
      runQualityCheck()
    } else if (!clean) {
      quality.value = null
    }
  }
)

async function loadProviders(resetSelection = false, preferId?: string) {
  loadingProviders.value = true
  try {
    const list = await fetchConfiguredLlmProviders()
    providers.value = Array.isArray(list) ? list : []
    if (preferId && providers.value.some((p) => p.id === preferId)) {
      form.value.provider = preferId
      form.value.deep_provider = preferId
      return
    }
    const currentStillValid = providers.value.some((p) => p.id === form.value.provider)
    if (resetSelection || !currentStillValid) {
      const active = providers.value.find((p) => p.isActive)
      const first = providers.value[0]
      form.value.provider = active?.id ?? first?.id ?? null
      form.value.deep_provider = form.value.provider
    } else {
      const deepStillValid = providers.value.some((p) => p.id === form.value.deep_provider)
      if (!deepStillValid) form.value.deep_provider = form.value.provider
    }
  } catch {
    providers.value = []
  } finally {
    loadingProviders.value = false
  }
}

async function loadRecentTasks() {
  try {
    const res = await fetchAnalysisTasks({ page: 1, page_size: 3 })
    recentTasks.value = res?.items || []
  } catch {
    recentTasks.value = []
  }
}

async function handleSubmit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  if (!form.value.provider) { ElMessage.warning('请先选择分析模型'); return }

  submitting.value = true
  try {
    const data = await submitStockAnalysis({
      ts_code: form.value.ts_code,
      stock_name: form.value.stock_name,
      market_type: 'A',
      analysis_depth: form.value.analysis_depth,
      analyst_types: form.value.analyst_types,
      provider: form.value.provider,
      deep_provider: form.value.deep_provider === form.value.provider ? null : form.value.deep_provider,
    })
    const taskId = data?.task_id
    if (taskId) {
      ElMessage.success('分析任务已提交，正在跳转...')
      router.push(`/analysis/detail/${taskId}`)
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '提交失败，请重试')
  } finally {
    submitting.value = false
  }
}

function onVisibilityChange() {
  if (document.visibilityState === 'visible') loadProviders()
}

onMounted(() => {
  loadProviders(true)
  loadRecentTasks()
  document.addEventListener('visibilitychange', onVisibilityChange)
  if (route.query.ts_code) {
    form.value.ts_code = String(route.query.ts_code)
    runQualityCheck()
  }
  if (route.query.stock_name) form.value.stock_name = String(route.query.stock_name)
})

onUnmounted(() => {
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<style scoped>
.section-title {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.badge-pill {
  font-size: 11px;
  font-weight: 500;
  padding: 2px 8px;
  border-radius: 6px;
  background: #eff6ff;
  color: #2563eb;
}
.badge-pill.is-muted {
  background: #f1f5f9;
  color: #475569;
}

.quick-chip {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #334155;
  font-size: 11.5px;
  padding: 3px 9px;
  border-radius: 7px;
  cursor: pointer;
  transition: all 0.15s;
}
.quick-chip span {
  color: #94a3b8;
  font-size: 10.5px;
  margin-left: 2px;
}
.quick-chip:hover {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}
.quick-chip.active {
  border-color: var(--el-color-primary);
  background: #eff6ff;
  color: var(--el-color-primary);
  font-weight: 600;
}

.quality-strip {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  padding: 10px 12px;
}

.empty-model-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  padding: 10px 14px;
}

.model-role-box {
  background: #f8fafc;
  border: 1px solid #eef2f6;
  border-radius: 9px;
  padding: 10px 12px;
}

.select-tile {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  cursor: pointer;
  transition: all 0.15s;
  background: #fff;
}
.select-tile:hover {
  border-color: #93c5fd;
}
.select-tile.selected {
  border-color: var(--el-color-primary);
  background: #eff6ff;
}

.horiz-tile {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 12px;
  border-radius: 9px;
  border: 1px solid #e2e8f0;
  background: #fff;
  cursor: pointer;
  transition: all 0.15s;
}
.horiz-tile:hover {
  border-color: #93c5fd;
  background: #fafcff;
}
.horiz-tile.selected {
  border-color: var(--el-color-primary);
  background: #f5f9ff;
}
.horiz-tile .tile-icon {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: #f1f5f9;
  color: #475569;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: all 0.15s;
}
.horiz-tile.selected .tile-icon {
  background: #dbeafe;
  color: #2563eb;
}

.summary-rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: #f8fafc;
  border: 1px solid #eef2f6;
  border-radius: 9px;
  padding: 10px 12px;
}
.summary-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
}
.summary-row span {
  color: #64748b;
  flex-shrink: 0;
}
.summary-row b {
  color: #0f172a;
  font-weight: 600;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recent-task-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 7px;
  border: 1px solid #f1f5f9;
  cursor: pointer;
  transition: all 0.15s;
}
.recent-task-item:hover {
  background: #f8fafc;
  border-color: #cbd5e1;
}

.rotating {
  animation: spin 1s linear infinite;
}
@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
