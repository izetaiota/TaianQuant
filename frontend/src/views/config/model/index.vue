<template>
  <div class="px-3 py-4 space-y-3.5 md:px-4 md:py-4">
    <!-- 顶部标题与全局操作栏 -->
    <div class="art-card-sm !px-4 !py-3.5 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="text-[15px] font-semibold text-g-800 leading-none">大模型配置</h2>
        <p class="text-[12px] text-g-400 mt-1">
          统一管理预设服务商、自定义 OpenAI 兼容模型、单模型能力标记及多场景默认路由
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2 shrink-0">
        <ElTag v-if="activeDisplay" round effect="plain" class="!h-7 !px-2.5 !text-[11px] !font-medium">
          默认：{{ activeDisplay.name }} · {{ activeDisplay.model || '未选模型' }}
        </ElTag>
        <ElButton size="small" plain @click="customDialogOpen = true">
          <Icon icon="ri:add-line" class="mr-1" />添加自定义模型
        </ElButton>
        <ElButton size="small" @click="resetAll">
          <ArtSvgIcon icon="ri:refresh-line" class="mr-1" />恢复默认
        </ElButton>
        <ElButton type="primary" size="small" :loading="saving" @click="save">
          <ArtSvgIcon icon="ri:save-line" class="mr-1" />保存配置
        </ElButton>
      </div>
    </div>

    <!-- 主体：左侧服务商与自定义模型目录 + 右侧详情与场景路由 -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-3.5 items-start">
      <!-- 左侧导航列表 -->
      <div class="art-card-sm !p-3 lg:col-span-4 xl:col-span-3 space-y-3">
        <div class="flex items-center gap-2">
          <ElInput
            v-model="searchKeyword"
            size="small"
            placeholder="搜索服务商或模型..."
            clearable
            class="flex-1"
          >
            <template #prefix><Icon icon="ri:search-line" class="text-g-400" /></template>
          </ElInput>
          <ElTooltip content="只看已配置 API Key 的服务商" placement="top">
            <ElSwitch
              v-model="onlyConfigured"
              size="small"
              :width="52"
              inline-prompt
              active-text="已配"
              inactive-text="全部"
              style="--el-switch-off-color: #64748b"
            />
          </ElTooltip>
        </div>

        <div class="max-h-[640px] overflow-y-auto space-y-3 pr-0.5">
          <div v-for="section in groupedNav" :key="section.key">
            <div class="flex items-center justify-between px-1.5 mb-1.5">
              <div class="flex items-center gap-1.5">
                <span class="w-1 h-3 rounded-full" :style="{ background: section.dotColor }" />
                <span class="text-[11px] font-semibold text-g-500">{{ section.title }}</span>
              </div>
              <span class="text-[10px] text-g-400">{{ section.items.length }}</span>
            </div>
            <div class="space-y-1">
              <button
                v-for="item in section.items"
                :key="item.id"
                type="button"
                class="w-full text-left rounded-lg px-2.5 py-2 transition-all border flex items-center gap-2.5"
                :class="
                  selectedId === item.id
                    ? 'border-primary bg-primary/5 shadow-xs'
                    : 'border-transparent hover:bg-g-50'
                "
                @click="selectedId = item.id"
              >
                <div
                  class="w-7 h-7 rounded-md flex items-center justify-center shrink-0"
                  :style="{ background: item.tagBg, color: item.color }"
                >
                  <img v-if="item.logoImg" :src="item.logoImg" class="w-4 h-4 object-contain" />
                  <Icon v-else :icon="item.icon" class="text-[15px]" />
                </div>
                <div class="min-w-0 flex-1">
                  <div class="flex items-center justify-between gap-1">
                    <span class="text-[12px] font-semibold text-g-800 truncate">{{ item.name }}</span>
                    <div class="flex items-center gap-1 shrink-0">
                      <span
                        v-if="activeProviderId === item.id"
                        class="text-[10px] px-1.5 py-0.5 rounded bg-primary/10 text-primary font-medium leading-none"
                      >
                        默认
                      </span>
                      <span
                        class="w-2 h-2 rounded-full"
                        :class="configs[item.id]?.apiKey ? 'bg-green-500' : 'bg-g-300'"
                        :title="configs[item.id]?.apiKey ? '已配置密钥' : '未配置密钥'"
                      />
                    </div>
                  </div>
                  <div class="text-[11px] text-g-400 truncate mt-0.5">
                    {{ configs[item.id]?.model || item.defaultModel || '未指定模型' }}
                  </div>
                </div>
              </button>
            </div>
          </div>

          <div v-if="!groupedNav.length" class="py-8 text-center text-[12px] text-g-400">
            没有匹配的服务商或模型
          </div>
        </div>
      </div>

      <!-- 右侧配置面板 -->
      <div class="lg:col-span-8 xl:col-span-9 space-y-3.5">
        <!-- 1. 当前选中服务商 / 自定义模型详情 -->
        <div v-if="selectedItem && currentCfg" class="art-card-sm !px-4 !py-4">
          <div class="flex flex-wrap items-center justify-between gap-3 mb-4 pb-3 border-b border-g-100">
            <div class="flex items-center gap-2.5">
              <div
                class="w-9 h-9 rounded-lg flex items-center justify-center shrink-0"
                :style="{ background: selectedItem.tagBg, color: selectedItem.color }"
              >
                <img v-if="selectedItem.logoImg" :src="selectedItem.logoImg" class="w-5 h-5 object-contain" />
                <Icon v-else :icon="selectedItem.icon" class="text-[18px]" />
              </div>
              <div>
                <div class="flex items-center gap-2">
                  <h3 class="text-[14px] font-semibold text-g-800">{{ selectedItem.name }}</h3>
                  <ElTag v-if="selectedItem.isCustom" size="small" type="warning" effect="plain">自定义</ElTag>
                  <ElTag v-else size="small" type="info" effect="plain">{{ selectedItem.company }}</ElTag>
                  <ElTag v-if="activeProviderId === selectedItem.id" type="success" size="small" round>当前默认</ElTag>
                </div>
                <p class="text-[11px] text-g-400 mt-0.5">{{ selectedItem.desc }}</p>
              </div>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <ElButton
                v-if="activeProviderId !== selectedItem.id"
                size="small"
                type="primary"
                plain
                @click="setAsDefault"
              >
                设为默认
              </ElButton>
              <ElButton size="small" :loading="fetchingModels" @click="pullRemoteModels">
                <Icon icon="ri:download-cloud-2-line" class="mr-1" />拉取模型列表
              </ElButton>
              <ElButton size="small" :loading="testing" @click="testApi(false)">
                <ArtSvgIcon icon="ri:wifi-line" class="mr-1" />测试连通
              </ElButton>
              <ElButton size="small" type="primary" plain :loading="testing" @click="testApi(true)">
                <Icon icon="ri:chat-check-line" class="mr-1" />对话实测
              </ElButton>
              <ElButton
                v-if="selectedItem.isCustom"
                size="small"
                type="danger"
                plain
                @click="removeCustomModel(selectedItem.id)"
              >
                删除
              </ElButton>
            </div>
          </div>

          <ElForm label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-3.5">
            <div class="grid grid-cols-1 md:grid-cols-2 gap-x-5">
              <!-- 自定义模型展示名称 -->
              <ElFormItem v-if="selectedItem.isCustom" label="显示名称">
                <ElInput v-model="currentCfg.name" placeholder="例如：DeepSeek-R1 推理节点" clearable />
              </ElFormItem>
              <ElFormItem v-if="selectedItem.isCustom" label="归属厂商标识">
                <ElInput v-model="currentCfg.vendor" placeholder="custom / deepseek / openrouter..." clearable />
              </ElFormItem>

              <!-- API Key -->
              <ElFormItem required>
                <template #label>
                  <span>API Key</span>
                  <a
                    v-if="selectedItem.apiKeyLink"
                    :href="selectedItem.apiKeyLink"
                    target="_blank"
                    class="ml-1.5 text-primary text-[11px] hover:underline"
                  >
                    获取密钥 →
                  </a>
                </template>
                <ElInput
                  v-model="currentCfg.apiKey"
                  :placeholder="selectedItem.apiKeyPlaceholder"
                  show-password
                  clearable
                >
                  <template #prefix><ArtSvgIcon icon="ri:key-2-line" /></template>
                </ElInput>
              </ElFormItem>

              <!-- 模型选择（可搜可自填 + 拉取列表合并） -->
              <ElFormItem label="默认调用模型 ID（可搜索或直接输入）" required>
                <ElSelect
                  v-model="currentCfg.model"
                  class="w-full"
                  filterable
                  allow-create
                  default-first-option
                  placeholder="选择预设或输入任意模型 ID"
                >
                  <ElOption v-for="m in mergedModelOptions" :key="m.value" :label="m.label" :value="m.value">
                    <div class="flex items-center justify-between w-full">
                      <span>{{ m.label }}</span>
                      <span v-if="m.desc" class="text-g-400 text-[11px] ml-2">{{ m.desc }}</span>
                    </div>
                  </ElOption>
                </ElSelect>
              </ElFormItem>

              <!-- Base URL -->
              <ElFormItem label="API Base URL" class="md:col-span-2">
                <ElInput v-model="currentCfg.baseUrl" placeholder="例如：https://api.deepseek.com/v1">
                  <template #prefix><ArtSvgIcon icon="ri:links-line" /></template>
                  <template v-if="!selectedItem.isCustom" #append>
                    <ElButton @click="currentCfg.baseUrl = selectedItem.baseUrl">重置默认地址</ElButton>
                  </template>
                </ElInput>
                <div v-if="!selectedItem.isCustom" class="text-[11px] text-g-400 mt-1">
                  官方默认地址：{{ selectedItem.baseUrl }}
                </div>
              </ElFormItem>

              <!-- 单模型能力标记 & 独立上限 -->
              <ElFormItem label="模型能力声明（同步至 AI 助手与投研调用）" class="md:col-span-2">
                <div class="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-g-200 bg-g-50/60 px-3.5 py-2.5 w-full">
                  <label class="inline-flex items-center gap-2 text-[12px] text-g-700 cursor-pointer">
                    <ElCheckbox v-model="currentCfg.supportsTools" />
                    <span>工具调用 (Function Calling)</span>
                  </label>
                  <label class="inline-flex items-center gap-2 text-[12px] text-g-700 cursor-pointer">
                    <ElCheckbox v-model="currentCfg.supportsVision" />
                    <span>多模态识图 (Vision)</span>
                  </label>
                  <label class="inline-flex items-center gap-2 text-[12px] text-g-700 cursor-pointer">
                    <ElCheckbox v-model="currentCfg.thinkingMode" />
                    <span>深度思考模式 (Reasoning)</span>
                  </label>
                  <label class="inline-flex items-center gap-2 text-[12px] text-g-700 cursor-pointer">
                    <ElCheckbox v-model="currentCfg.customProtocol" />
                    <span>自定义兼容协议</span>
                  </label>
                </div>
              </ElFormItem>

              <ElFormItem label="单模型上下文上限（可选，留空不限制）">
                <ElInputNumber
                  v-model="currentCfg.maxInputTokens"
                  :min="1024"
                  :max="2000000"
                  :step="4096"
                  controls-position="right"
                  class="w-full"
                  placeholder="默认跟随服务端"
                />
              </ElFormItem>

              <ElFormItem label="单模型输出 Token 上限（可选，留空跟随全局）">
                <ElInputNumber
                  v-model="currentCfg.maxTokens"
                  :min="256"
                  :max="65536"
                  :step="512"
                  controls-position="right"
                  class="w-full"
                  placeholder="留空跟随全局"
                />
              </ElFormItem>
            </div>
          </ElForm>

          <ElAlert
            v-if="lastTestResult"
            :type="lastTestResult.ok ? 'success' : 'error'"
            :title="lastTestResult.msg"
            show-icon
            closable
            class="mt-1"
            @close="lastTestResult = null"
          />

          <ElAlert v-if="selectedItem.id === 'openrouter'" type="info" :closable="false" show-icon class="mt-2">
            <template #default>
              OpenRouter 支持 200+ 模型，可点上方「拉取模型列表」直接同步最新模型，或手填完整 ID（如
              <code class="bg-g-100 px-1 rounded text-[11px]">anthropic/claude-sonnet-5.6</code>）。
            </template>
          </ElAlert>
        </div>

        <!-- 2. 场景默认模型分工 + 全局生成参数 -->
        <div class="art-card-sm !px-4 !py-4">
          <div class="flex items-center justify-between mb-3">
            <div>
              <h3 class="text-[14px] font-semibold text-g-800">场景模型分工与全局参数</h3>
              <p class="text-[11px] text-g-400 mt-0.5">
                按任务轻重指派不同模型（未单独指定时自动回退至默认服务商）
              </p>
            </div>
          </div>

          <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
            <div v-for="slot in ROLE_SLOTS" :key="slot.key" class="rounded-lg border border-g-200 p-2.5 bg-g-50/40">
              <div class="text-[12px] font-medium text-g-700 mb-1 flex items-center gap-1.5">
                <Icon :icon="slot.icon" class="text-primary text-[14px]" />
                <span>{{ slot.label }}</span>
              </div>
              <ElSelect v-model="roleModels[slot.key]" size="small" class="w-full" clearable placeholder="跟随默认模型">
                <ElOption
                  v-for="opt in configuredRoleOptions"
                  :key="opt.id"
                  :label="`${opt.name} (${opt.model})`"
                  :value="opt.id"
                />
              </ElSelect>
              <div class="text-[10px] text-g-400 mt-1">{{ slot.desc }}</div>
            </div>
          </div>

          <ElForm label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-3">
            <div class="grid grid-cols-1 md:grid-cols-2 gap-x-5">
              <ElFormItem>
                <template #label>
                  <span>全局温度（Temperature）</span>
                  <ElTooltip content="值越高回复越有创意，值越低越严谨一致；投研建议 0.2～0.5" placement="top">
                    <ArtSvgIcon icon="ri:question-line" class="ml-1 text-g-400 cursor-help" />
                  </ElTooltip>
                </template>
                <div class="flex items-center gap-3 w-full">
                  <ElSlider v-model="globalParams.temperature" :min="0" :max="2" :step="0.05" class="flex-1" />
                  <span class="text-[13px] font-medium text-g-700 w-9 text-right shrink-0">{{ globalParams.temperature }}</span>
                </div>
              </ElFormItem>

              <ElFormItem label="全局默认输出上限（Max Tokens）">
                <ElInputNumber
                  v-model="globalParams.maxTokens"
                  :min="256"
                  :max="65536"
                  :step="256"
                  class="w-full"
                  controls-position="right"
                />
              </ElFormItem>

              <ElFormItem label="全局系统提示词（System Prompt）" class="md:col-span-2 !mb-0">
                <ElInput
                  v-model="globalParams.systemPrompt"
                  type="textarea"
                  :rows="3"
                  placeholder="设定泰安 AI 助手的角色、回答纪律和风格..."
                />
              </ElFormItem>
            </div>
          </ElForm>
        </div>
      </div>
    </div>

    <!-- 新增自定义模型弹窗（与 AI 助手完全同步） -->
    <CustomModelDialog
      v-model:visible="customDialogOpen"
      :custom-models="customProviderListForDialog"
      @saved="onCustomModelSaved"
      @deleted="onCustomModelDeleted"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Icon } from '@iconify/vue'
import {
  deleteCustomModel,
  fetchAvailableModels,
  fetchLlmConfig,
  saveLlmConfig,
  testLlmConfig,
  type ConfiguredLlmProvider,
  type ProviderConfig,
} from '@/api/llm'
import CustomModelDialog from '@/views/quant/ai-chat/modules/CustomModelDialog.vue'

defineOptions({ name: 'ConfigModel' })

interface PresetProvider {
  id: string
  group: 'intl' | 'domestic' | 'thirdparty'
  isCustom?: boolean
  name: string
  company: string
  icon: string
  logoImg?: string
  color: string
  tagBg: string
  baseUrl: string
  models: { value: string; label: string; desc?: string }[]
  defaultModel: string
  apiKeyPlaceholder: string
  apiKeyLink: string
  desc: string
}

const providers: PresetProvider[] = [
  {
    id: 'deepseek',
    group: 'domestic',
    name: 'DeepSeek',
    company: '深度求索',
    icon: 'simple-icons:deepseek',
    logoImg: '/icons/deepseek.svg',
    color: '#4D6BFE',
    tagBg: '#eef0ff',
    baseUrl: 'https://api.deepseek.com/v1',
    models: [
      { value: 'deepseek-flash', label: 'DeepSeek-V4.1-Flash', desc: '1M上下文 / 思考对话一体主力' },
      { value: 'deepseek-v4-pro', label: 'DeepSeek-V4-Pro', desc: '旗舰推理与复杂研究' },
    ],
    defaultModel: 'deepseek-flash',
    apiKeyPlaceholder: 'sk-xxxxxxxxxxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://platform.deepseek.com/api_keys',
    desc: '深度求索 V4 系列官方 API，原生思考与高性价比',
  },
  {
    id: 'glm',
    group: 'domestic',
    name: 'GLM 智谱',
    company: '智谱 AI / Z.ai',
    icon: 'simple-icons:zhipuai',
    logoImg: '/icons/zhipu.svg',
    color: '#3859FF',
    tagBg: '#eef2ff',
    baseUrl: 'https://open.bigmodel.cn/api/paas/v4',
    models: [
      { value: 'glm-5.4', label: 'GLM-5.4', desc: '新一代旗舰 / 1M 上下文' },
      { value: 'glm-5.3', label: 'GLM-5.3', desc: '代码与长程 Agent' },
      { value: 'glm-5.3-flash', label: 'GLM-5.3-Flash', desc: '高速轻量多模态' },
      { value: 'glm-5v-turbo', label: 'GLM-5V-Turbo', desc: '视觉多模态识图' },
    ],
    defaultModel: 'glm-5.4',
    apiKeyPlaceholder: 'xxxxxxxx.xxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://open.bigmodel.cn/usercenter/apikeys',
    desc: '智谱 GLM-5 大模型开放平台，中文投研与工具调用强',
  },
  {
    id: 'kimi',
    group: 'domestic',
    name: 'Kimi',
    company: '月之暗面',
    icon: 'ri:moon-line',
    logoImg: '/icons/kimi.svg',
    color: '#1783FF',
    tagBg: '#e0f2fe',
    baseUrl: 'https://api.moonshot.cn/v1',
    models: [
      { value: 'kimi-k3.1-pro', label: 'Kimi K3.1 Pro', desc: '多模态旗舰 / 1M 上下文' },
      { value: 'kimi-k3.1-pro-highspeed', label: 'Kimi K3.1 Pro Highspeed', desc: '2-3x 极速推理' },
      { value: 'kimi-k3', label: 'Kimi K3', desc: '3T 架构通用版' },
    ],
    defaultModel: 'kimi-k3.1-pro',
    apiKeyPlaceholder: 'sk-xxxxxxxxxxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://platform.moonshot.cn/console/api-keys',
    desc: '月之暗面 Kimi K3 系列，长研报与金融研究分析卓越',
  },
  {
    id: 'doubao',
    group: 'domestic',
    name: '豆包 / 火山方舟',
    company: '字节跳动',
    icon: 'ri:chat-smile-3-line',
    logoImg: '/icons/doubao.svg',
    color: '#1E37FC',
    tagBg: '#eef2ff',
    baseUrl: 'https://ark.cn-beijing.volces.com/api/v3',
    models: [
      { value: 'doubao-seed-2-1-pro-260915', label: 'Doubao Seed 2.1 Pro', desc: '全能与Agent旗舰' },
      { value: 'doubao-seed-2-1-turbo-260628', label: 'Doubao Seed 2.1 Turbo', desc: '高性价比主力' },
      { value: 'doubao-seed-2-1-lite-260915', label: 'Doubao Seed 2.1 Lite', desc: '极速轻量' },
      { value: 'doubao-seed-evolving', label: 'Doubao Seed Evolving', desc: '持续演进端点' },
    ],
    defaultModel: 'doubao-seed-2-1-pro-260915',
    apiKeyPlaceholder: '填入方舟 API Key（或手动输入 ep- 接入点）',
    apiKeyLink: 'https://console.volcengine.com/ark',
    desc: '字节火山方舟 Seed 2.1，国内稳定低延迟（支持 ep- 接入点 ID）',
  },
  {
    id: 'qwen',
    group: 'domestic',
    name: '千问 Qwen',
    company: '阿里云百炼',
    icon: 'simple-icons:alibabacloud',
    logoImg: '/icons/qwen.svg',
    color: '#082DFF',
    tagBg: '#eef2ff',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    models: [
      { value: 'qwen4-max', label: 'Qwen4-Max', desc: '旗舰推理与多模态' },
      { value: 'qwen-plus-latest', label: 'Qwen Plus Latest', desc: '滚动均衡主力' },
      { value: 'qwen-max-latest', label: 'Qwen Max Latest', desc: '滚动高阶旗舰' },
      { value: 'qwen3.8-flash', label: 'Qwen3.8-Flash', desc: '快速高性价比' },
      { value: 'qwen3.5-omni-plus', label: 'Qwen3.5-Omni-Plus', desc: '全模态理解' },
    ],
    defaultModel: 'qwen4-max',
    apiKeyPlaceholder: 'sk-xxxxxxxxxxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://bailian.console.aliyun.com/',
    desc: '通义千问 Qwen4 OpenAI 兼容模式，国内访问速度快',
  },
  {
    id: 'minimax',
    group: 'domestic',
    name: 'MiniMax',
    company: 'MiniMax',
    icon: 'ri:robot-line',
    logoImg: '/icons/minimax.svg',
    color: '#E2167E',
    tagBg: '#fdf2f8',
    baseUrl: 'https://api.minimax.chat/v1',
    models: [
      { value: 'MiniMax-M4', label: 'MiniMax-M4', desc: '原生多模态旗舰 / 1M 上下文' },
      { value: 'MiniMax-M4-Highspeed', label: 'MiniMax-M4-Highspeed', desc: '高吞吐极速版' },
      { value: 'MiniMax-M3.1-Flash', label: 'MiniMax-M3.1-Flash', desc: '轻量高并发 Agent' },
    ],
    defaultModel: 'MiniMax-M4',
    apiKeyPlaceholder: 'eyJhbGciOiJSUzI1NiIsInR...',
    apiKeyLink: 'https://platform.minimaxi.com/',
    desc: 'MiniMax M4 开放平台，超长窗口与 Agent 性能领先',
  },
  {
    id: 'openai',
    group: 'intl',
    name: 'GPT',
    company: 'OpenAI',
    icon: 'simple-icons:openai',
    logoImg: '/icons/openai.svg',
    color: '#10a37f',
    tagBg: '#e6f7f3',
    baseUrl: 'https://api.openai.com/v1',
    models: [
      { value: 'gpt-6.3-astra', label: 'GPT-6.3 Astra', desc: '顶级深度推理与研究' },
      { value: 'gpt-6.2-sol', label: 'GPT-6.2 Sol', desc: '全能主力旗舰' },
      { value: 'gpt-6.1-terra', label: 'GPT-6.1 Terra', desc: '视觉与高效工具调用' },
      { value: 'gpt-6-luna', label: 'GPT-6 Luna', desc: '极速高并发提取' },
    ],
    defaultModel: 'gpt-6.2-sol',
    apiKeyPlaceholder: 'sk-xxxxxxxxxxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://platform.openai.com/api-keys',
    desc: 'OpenAI GPT-6 官方接口（可改 Base URL 对接任意兼容网关）',
  },
  {
    id: 'claude',
    group: 'intl',
    name: 'Claude',
    company: 'Anthropic',
    icon: 'simple-icons:anthropic',
    logoImg: '/icons/claude.svg',
    color: '#D97757',
    tagBg: '#fdf2ec',
    baseUrl: 'https://api.anthropic.com/v1',
    models: [
      { value: 'claude-sonnet-5.6', label: 'Claude Sonnet 5.6', desc: '均衡主力旗舰' },
      { value: 'claude-opus-5.6', label: 'Claude Opus 5.6', desc: '高阶自主推理' },
      { value: 'claude-haiku-5.5', label: 'Claude Haiku 5.5', desc: '高速轻量' },
    ],
    defaultModel: 'claude-sonnet-5.6',
    apiKeyPlaceholder: 'sk-ant-api03-xxxxxxxx',
    apiKeyLink: 'https://console.anthropic.com/settings/keys',
    desc: 'Anthropic Claude 5 系列（建议配合兼容网关或原生协议使用）',
  },
  {
    id: 'gemini',
    group: 'intl',
    name: 'Gemini',
    company: 'Google',
    icon: 'simple-icons:googlegemini',
    logoImg: '/icons/gemini.svg',
    color: '#4285f4',
    tagBg: '#e8f0fe',
    baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai',
    models: [
      { value: 'gemini-4-neon', label: 'Gemini 4 Neon', desc: '全能高效旗舰' },
      { value: 'gemini-4-carbon', label: 'Gemini 4 Carbon', desc: '最强深度推理' },
      { value: 'gemini-helium', label: 'Gemini Helium', desc: '通用高性价比' },
      { value: 'gemini-3.8-flash', label: 'Gemini 3.8 Flash', desc: '高吞吐快速响应' },
    ],
    defaultModel: 'gemini-4-neon',
    apiKeyPlaceholder: 'AIzaSyxxxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://aistudio.google.com/app/apikey',
    desc: 'Google Gemini 4 OpenAI 兼容端点',
  },
  {
    id: 'xai',
    group: 'intl',
    name: 'Grok',
    company: 'xAI',
    icon: 'simple-icons:x',
    logoImg: '/icons/grok.svg',
    color: '#111827',
    tagBg: '#f3f4f6',
    baseUrl: 'https://api.x.ai/v1',
    models: [
      { value: 'grok-4.7', label: 'Grok 4.7', desc: '最新旗舰（500K 上下文）' },
      { value: 'grok-4.6', label: 'Grok 4.6', desc: '编码与实时联网主力' },
      { value: 'grok-4.3', label: 'Grok 4.3', desc: '1M 超长上下文' },
    ],
    defaultModel: 'grok-4.7',
    apiKeyPlaceholder: 'xai-xxxxxxxxxxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://console.x.ai/',
    desc: 'xAI Grok 4 官方 OpenAI 兼容接口',
  },
  {
    id: 'siliconflow',
    group: 'thirdparty',
    name: '硅基流动',
    company: 'SiliconFlow',
    icon: 'ri:cpu-line',
    logoImg: '/icons/siliconcloud.svg',
    color: '#6E29F6',
    tagBg: '#f3e8ff',
    baseUrl: 'https://api.siliconflow.cn/v1',
    models: [
      { value: 'deepseek-ai/DeepSeek-V4-Pro', label: 'DeepSeek-V4-Pro', desc: '旗舰推理推荐' },
      { value: 'deepseek-ai/DeepSeek-V4.1-Flash', label: 'DeepSeek-V4.1-Flash', desc: '高速多模态' },
      { value: 'zai-org/GLM-5.3', label: 'GLM-5.3', desc: '智谱长程代码' },
      { value: 'zai-org/GLM-5.3-Flash', label: 'GLM-5.3-Flash', desc: '智谱高速轻量' },
    ],
    defaultModel: 'deepseek-ai/DeepSeek-V4-Pro',
    apiKeyPlaceholder: 'sk-xxxxxxxxxxxxxxxxxxxxxxxx',
    apiKeyLink: 'https://cloud.siliconflow.cn/account/ak',
    desc: '国内高速聚合算力平台，可一键拉取全部模型',
  },
  {
    id: 'openrouter',
    group: 'thirdparty',
    name: 'OpenRouter',
    company: 'OpenRouter',
    icon: 'ri:shuffle-line',
    logoImg: '/icons/openrouter.svg',
    color: '#7c3aed',
    tagBg: '#f5f3ff',
    baseUrl: 'https://openrouter.ai/api/v1',
    models: [
      { value: 'anthropic/claude-sonnet-5.6', label: 'Claude Sonnet 5.6', desc: 'Anthropic' },
      { value: 'openai/gpt-6.2-sol', label: 'GPT-6.2 Sol', desc: 'OpenAI' },
      { value: 'google/gemini-4-carbon', label: 'Gemini 4 Carbon', desc: 'Google' },
      { value: 'deepseek/deepseek-v4-pro', label: 'DeepSeek-V4-Pro', desc: 'DeepSeek' },
    ],
    defaultModel: 'anthropic/claude-sonnet-5.6',
    apiKeyPlaceholder: 'sk-or-v1-xxxxxxxx',
    apiKeyLink: 'https://openrouter.ai/keys',
    desc: '统一接入 200+ 海外与开源最新模型',
  },
]

const ROLE_SLOTS = [
  { key: 'chat', label: 'AI 助手对话', icon: 'ri:chat-3-line', desc: '日常投研问答与 @股票 分析' },
  { key: 'fast', label: '快速批量任务', icon: 'ri:flashlight-line', desc: '快速档个股分析、新闻与早盘摘要' },
  { key: 'deep', label: '深度研判总监', icon: 'ri:brain-line', desc: '标准/深度档研究总监综合拍板' },
  { key: 'vision', label: '多模态识图', icon: 'ri:image-2-line', desc: '抖音/图片内容解析与截图识别' },
] as const

const selectedId = ref('deepseek')
const activeProviderId = ref('deepseek')
const searchKeyword = ref('')
const onlyConfigured = ref(false)
const saving = ref(false)
const testing = ref(false)
const fetchingModels = ref(false)
const customDialogOpen = ref(false)
const lastTestResult = ref<{ ok: boolean; msg: string } | null>(null)
const fetchedModelsMap = reactive<Record<string, string[]>>({})

const DEFAULT_SYS_PROMPT =
  '你是泰安量化 AI 助手，专注于 A 股市场分析。请用简洁专业的语言回答用户关于量化交易、技术指标、选股策略等方面的问题。'

const configs = reactive<Record<string, ProviderConfig>>(
  Object.fromEntries(
    providers.map((p) => [
      p.id,
      {
        apiKey: '',
        model: p.defaultModel,
        baseUrl: p.baseUrl,
        name: p.name,
        vendor: p.id,
        isCustom: false,
        supportsTools: true,
        supportsVision: p.id === 'openai' || p.id === 'gemini' || p.id === 'claude',
        thinkingMode: false,
        customProtocol: false,
        maxInputTokens: null,
        maxTokens: null,
      },
    ])
  )
)

const globalParams = reactive({
  temperature: 0.5,
  maxTokens: 2048,
  systemPrompt: DEFAULT_SYS_PROMPT,
})

const roleModels = reactive<Record<string, string>>({
  chat: '',
  fast: '',
  deep: '',
  vision: '',
})

const presetIds = new Set(providers.map((p) => p.id))

type NavItem = PresetProvider & { isCustom?: boolean }

const customNavItems = computed<NavItem[]>(() =>
  Object.entries(configs)
    .filter(([id, cfg]) => !presetIds.has(id) && (cfg.isCustom || id.startsWith('custom_')))
    .map(([id, cfg]) => ({
      id,
      group: 'thirdparty' as const,
      isCustom: true,
      name: cfg.name || cfg.model || id,
      company: cfg.vendor || '自定义',
      icon: 'ri:sparkling-2-line',
      color: '#f59e0b',
      tagBg: '#fef3c7',
      baseUrl: cfg.baseUrl || '',
      models: cfg.model ? [{ value: cfg.model, label: cfg.model, desc: '当前模型' }] : [],
      defaultModel: cfg.model || '',
      apiKeyPlaceholder: '填入自定义服务 API Key',
      apiKeyLink: '',
      desc: `自定义 OpenAI 兼容网关（${cfg.baseUrl || '未填地址'}）`,
    }))
)

const allNavItems = computed<NavItem[]>(() => [...customNavItems.value, ...providers])

const groupedNav = computed(() => {
  const kw = searchKeyword.value.trim().toLowerCase()
  const filterFn = (item: NavItem) => {
    const cfg = configs[item.id]
    if (onlyConfigured.value && !cfg?.apiKey) return false
    if (!kw) return true
    return (
      item.name.toLowerCase().includes(kw) ||
      item.company.toLowerCase().includes(kw) ||
      (cfg?.model || '').toLowerCase().includes(kw) ||
      item.id.toLowerCase().includes(kw)
    )
  }

  const sections = [
    { key: 'custom', title: '自定义模型', dotColor: '#f59e0b', items: customNavItems.value.filter(filterFn) },
    {
      key: 'domestic',
      title: '国内服务商',
      dotColor: '#ef4444',
      items: providers.filter((p) => p.group === 'domestic').filter(filterFn),
    },
    {
      key: 'intl',
      title: '国际服务商',
      dotColor: '#3b82f6',
      items: providers.filter((p) => p.group === 'intl').filter(filterFn),
    },
    {
      key: 'thirdparty',
      title: '第三方聚合',
      dotColor: '#a855f7',
      items: providers.filter((p) => p.group === 'thirdparty').filter(filterFn),
    },
  ]
  return sections.filter((s) => s.items.length > 0)
})

const selectedItem = computed(() => allNavItems.value.find((p) => p.id === selectedId.value) || providers[0])
const currentCfg = computed(() => configs[selectedItem.value.id])

const activeDisplay = computed(() => {
  const item = allNavItems.value.find((p) => p.id === activeProviderId.value)
  if (!item) return null
  const modelId = configs[item.id]?.model || item.defaultModel
  const modelLabel = item.models.find((m) => m.value === modelId)?.label || modelId
  return { name: item.name, model: modelLabel }
})

const mergedModelOptions = computed(() => {
  const item = selectedItem.value
  const map = new Map<string, { value: string; label: string; desc?: string }>()
  for (const m of item.models) map.set(m.value, m)
  const cur = currentCfg.value?.model
  if (cur && !map.has(cur)) map.set(cur, { value: cur, label: cur, desc: '当前选用' })
  for (const m of fetchedModelsMap[item.id] || []) {
    if (!map.has(m)) map.set(m, { value: m, label: m, desc: '接口同步' })
  }
  return Array.from(map.values())
})

const configuredRoleOptions = computed(() =>
  allNavItems.value
    .filter((item) => configs[item.id]?.apiKey && configs[item.id]?.model)
    .map((item) => ({
      id: item.id,
      name: item.name,
      model: configs[item.id].model,
    }))
)

const customProviderListForDialog = computed<ConfiguredLlmProvider[]>(() =>
  customNavItems.value.map((item) => {
    const cfg = configs[item.id]
    return {
      id: item.id,
      name: cfg.name || item.name,
      vendor: cfg.vendor || 'custom',
      model: cfg.model || '',
      baseUrl: cfg.baseUrl || '',
      isActive: activeProviderId.value === item.id,
      isCustom: true,
      supportsTools: Boolean(cfg.supportsTools ?? true),
      supportsVision: Boolean(cfg.supportsVision),
      thinkingMode: Boolean(cfg.thinkingMode),
      customProtocol: Boolean(cfg.customProtocol),
      maxInputTokens: cfg.maxInputTokens ?? null,
      maxTokens: cfg.maxTokens ?? null,
    }
  })
)

function setAsDefault() {
  if (!currentCfg.value?.apiKey) {
    ElMessage.warning('请先填写 API Key 再设为默认')
    return
  }
  activeProviderId.value = selectedItem.value.id
  ElMessage.success(`已将 ${selectedItem.value.name} 设为默认模型服务商（记得点击右上角保存）`)
}

async function pullRemoteModels() {
  const item = selectedItem.value
  const cfg = currentCfg.value
  if (!cfg?.apiKey) {
    ElMessage.warning('请先填写 API Key')
    return
  }
  fetchingModels.value = true
  try {
    const res = await fetchAvailableModels({
      provider: item.id,
      apiKey: cfg.apiKey,
      baseUrl: cfg.baseUrl || item.baseUrl,
    })
    if (res?.success && res.models?.length) {
      fetchedModelsMap[item.id] = res.models
      ElMessage.success(`已从接口拉取 ${res.models.length} 个可用模型，可在下拉框直接选择`)
    } else {
      ElMessage.warning(res?.message || '未能获取到模型列表，可直接手动输入模型 ID')
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '拉取模型列表失败')
  } finally {
    fetchingModels.value = false
  }
}

async function testApi(verifyChat: boolean) {
  const item = selectedItem.value
  const cfg = currentCfg.value
  if (!cfg?.apiKey) {
    ElMessage.warning('请先填写 API Key')
    return
  }
  testing.value = true
  lastTestResult.value = null
  try {
    const res = await testLlmConfig({
      provider: item.id,
      apiKey: cfg.apiKey,
      baseUrl: cfg.baseUrl || item.baseUrl,
      model: cfg.model || item.defaultModel,
      verifyChat,
    })
    lastTestResult.value = {
      ok: Boolean(res?.success),
      msg: res?.message || (res?.success ? '连接成功' : '连接失败'),
    }
    if (res?.success) ElMessage.success(lastTestResult.value.msg)
    else ElMessage.error(lastTestResult.value.msg)
  } catch (e: any) {
    const msg = `连接异常：${e?.message ?? '网络超时或地址不可达'}`
    lastTestResult.value = { ok: false, msg }
    ElMessage.error(msg)
  } finally {
    testing.value = false
  }
}

async function removeCustomModel(id: string) {
  await ElMessageBox.confirm('确定删除该自定义模型配置吗？', '删除自定义模型', { type: 'warning' })
  try {
    const res = await deleteCustomModel(id)
    delete configs[id]
    if (res?.active) activeProviderId.value = res.active
    if (selectedId.value === id) selectedId.value = activeProviderId.value || 'deepseek'
    ElMessage.success('已删除自定义模型')
  } catch (e: any) {
    ElMessage.error(e?.message || '删除失败')
  }
}

async function onCustomModelSaved(activeId: string) {
  await reloadConfig()
  if (activeId && configs[activeId]) selectedId.value = activeId
}

async function onCustomModelDeleted() {
  await reloadConfig()
}

async function save() {
  saving.value = true
  const cleanedRoles: Record<string, string> = {}
  for (const [k, v] of Object.entries(roleModels)) {
    if (v) cleanedRoles[k] = v
  }
  try {
    await saveLlmConfig({
      active: activeProviderId.value,
      configs: { ...configs },
      globalParams: { ...globalParams },
      roleModels: cleanedRoles,
    })
    localStorage.removeItem('llm_configs')
    ElMessage.success('模型配置已保存')
  } catch {
    ElMessage.error('保存失败，请检查网络或管理员权限')
  } finally {
    saving.value = false
  }
}

async function resetAll() {
  await ElMessageBox.confirm('将清除所有 API Key 并恢复默认参数（自定义模型列表会保留），确定继续？', '恢复默认', {
    type: 'warning',
    confirmButtonText: '确定重置',
    cancelButtonText: '取消',
  })
  providers.forEach((p) => {
    configs[p.id].apiKey = ''
    configs[p.id].model = p.defaultModel
    configs[p.id].baseUrl = p.baseUrl
    configs[p.id].supportsTools = true
    configs[p.id].supportsVision = p.id === 'openai' || p.id === 'gemini' || p.id === 'claude'
    configs[p.id].thinkingMode = false
    configs[p.id].customProtocol = false
    configs[p.id].maxInputTokens = null
    configs[p.id].maxTokens = null
  })
  globalParams.temperature = 0.5
  globalParams.maxTokens = 2048
  globalParams.systemPrompt = DEFAULT_SYS_PROMPT
  roleModels.chat = ''
  roleModels.fast = ''
  roleModels.deep = ''
  roleModels.vision = ''
  activeProviderId.value = 'deepseek'
  localStorage.removeItem('llm_configs')
  await save()
}

function _applyConfig(data: {
  active?: string
  configs?: Record<string, any>
  globalParams?: any
  roleModels?: Record<string, string>
}) {
  if (data.active) activeProviderId.value = data.active
  if (data.configs) {
    // 合并预设服务商
    providers.forEach((p) => {
      const c = data.configs![p.id]
      if (c) {
        configs[p.id].apiKey = c.apiKey ?? ''
        configs[p.id].model = c.model || p.defaultModel
        configs[p.id].baseUrl = c.baseUrl || p.baseUrl
        configs[p.id].supportsTools = c.supportsTools ?? true
        configs[p.id].supportsVision = c.supportsVision ?? (p.id === 'openai' || p.id === 'gemini' || p.id === 'claude')
        configs[p.id].thinkingMode = Boolean(c.thinkingMode)
        configs[p.id].customProtocol = Boolean(c.customProtocol)
        configs[p.id].maxInputTokens = c.maxInputTokens ?? null
        configs[p.id].maxTokens = c.maxTokens ?? null
      }
    })
    // 合并后端存的自定义模型（不再丢失）
    for (const [pid, c] of Object.entries(data.configs)) {
      if (!presetIds.has(pid) && (c?.isCustom || pid.startsWith('custom_'))) {
        configs[pid] = {
          apiKey: c.apiKey ?? '',
          model: c.model ?? '',
          baseUrl: c.baseUrl ?? '',
          name: c.name || c.model || pid,
          vendor: c.vendor || 'custom',
          isCustom: true,
          supportsTools: c.supportsTools ?? true,
          supportsVision: Boolean(c.supportsVision),
          thinkingMode: Boolean(c.thinkingMode),
          customProtocol: Boolean(c.customProtocol),
          maxInputTokens: c.maxInputTokens ?? null,
          maxTokens: c.maxTokens ?? null,
        }
      }
    }
  }
  if (data.globalParams) {
    globalParams.temperature = data.globalParams.temperature ?? 0.5
    globalParams.maxTokens = data.globalParams.maxTokens ?? 2048
    globalParams.systemPrompt = data.globalParams.systemPrompt ?? DEFAULT_SYS_PROMPT
  }
  if (data.roleModels) {
    roleModels.chat = data.roleModels.chat ?? ''
    roleModels.fast = data.roleModels.fast ?? ''
    roleModels.deep = data.roleModels.deep ?? ''
    roleModels.vision = data.roleModels.vision ?? ''
  }
  if (activeProviderId.value && configs[activeProviderId.value]) {
    selectedId.value = activeProviderId.value
  }
}

async function reloadConfig() {
  try {
    const data = await fetchLlmConfig()
    if (data && (data.active || Object.keys(data.configs ?? {}).length)) {
      _applyConfig(data)
    }
  } catch {
    /* ignore */
  }
}

onMounted(async () => {
  localStorage.removeItem('llm_configs')
  await reloadConfig()
})
</script>
