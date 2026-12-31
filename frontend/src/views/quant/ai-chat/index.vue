<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { ElMessage } from 'element-plus'
import {
  deleteChatSession,
  fetchChatSessionDetail,
  fetchChatSessions,
  fetchConfiguredLlmProviders,
  fetchLlmConfig,
  sendLlmChat,
  type ConfiguredLlmProvider,
  type LlmChatSessionItem,
} from '@/api/llm'
import aiAvatar from '@/assets/images/avatar/avatar10.webp'
import defaultAvatar from '@imgs/user/avatar.webp'
import { useUserStore } from '@/store/modules/user'
import { renderMd } from './utils/markdown'
import ChatSidebar from './modules/ChatSidebar.vue'
import ChatWelcome from './modules/ChatWelcome.vue'
import ChatComposer, { type AttachedStock, type ComposerModelOption } from './modules/ChatComposer.vue'
import CustomModelDialog from './modules/CustomModelDialog.vue'
import ResearchWorkspace from './modules/ResearchWorkspace.vue'

defineOptions({ name: 'AiChat' })

type ChatMessage = {
  id: string
  role: 'user' | 'assistant'
  message: string
  reasoning?: string | null
  stockTag?: string
  loading?: boolean
}

type ChatSession = {
  id: number
  title: string
  updatedAt: number
  messages: ChatMessage[]
}

const PRESET_PROVIDERS: {
  key: string
  label: string
  icon?: string
  logoImg?: string
  defaultSub?: string
}[] = [
  { key: 'deepseek', label: 'DeepSeek', logoImg: '/icons/deepseek.svg', defaultSub: 'deepseek-flash' },
  { key: 'glm', label: 'GLM 智谱', logoImg: '/icons/zhipu.svg', defaultSub: 'glm-5.4' },
  { key: 'kimi', label: 'Kimi', logoImg: '/icons/kimi.svg', defaultSub: 'kimi-k3.1-pro' },
  { key: 'qwen', label: '千问 Qwen', logoImg: '/icons/qwen.svg', defaultSub: 'qwen4-max' },
  { key: 'doubao', label: '豆包', logoImg: '/icons/doubao.svg', defaultSub: 'doubao-seed-2.1-pro' },
  { key: 'minimax', label: 'MiniMax', logoImg: '/icons/minimax.svg', defaultSub: 'MiniMax-M4' },
  { key: 'openai', label: 'GPT', logoImg: '/icons/openai.svg', defaultSub: 'gpt-6.2-sol' },
  { key: 'claude', label: 'Claude', logoImg: '/icons/claude.svg', defaultSub: 'claude-sonnet-5.6' },
  { key: 'gemini', label: 'Gemini', logoImg: '/icons/gemini.svg', defaultSub: 'gemini-4-neon' },
  { key: 'xai', label: 'Grok', logoImg: '/icons/grok.svg', defaultSub: 'grok-4.7' },
  { key: 'siliconflow', label: '硅基流动', logoImg: '/icons/siliconcloud.svg' },
  { key: 'openrouter', label: 'OpenRouter', logoImg: '/icons/openrouter.svg' },
]

const userStore = useUserStore()
const currentUserAvatar = computed(() => String(userStore.getUserInfo.avatar || defaultAvatar))

const sidebarOpen = ref(true)
const welcomeVisible = ref(true)
const senderLoading = ref(false)
const llmConfigLoaded = ref(false)
const inputText = ref('')
const attachedStock = ref<AttachedStock | null>(null)
const customModelDialogOpen = ref(false)
const workspaceOpen = ref(false)

watch(attachedStock, (val) => {
  if (val) workspaceOpen.value = true
})

function handleFillWorkspacePrompt(prompt: string) {
  inputText.value = prompt
}

const chatMessages = ref<ChatMessage[]>([])
const chatSessions = ref<ChatSession[]>([])
const currentSessionId = ref<number | null>(null)
const activeHistoryId = ref<number | null>(null)
const bubbleScrollRef = ref<HTMLElement | null>(null)

const configuredProviders = ref<ConfiguredLlmProvider[]>([])
const activeModel = ref('deepseek')

const customModels = computed(() => configuredProviders.value.filter((p) => p.isCustom))

const composerModels = computed<ComposerModelOption[]>(() => {
  const configuredMap = new Map(configuredProviders.value.map((p) => [p.id, p]))
  const list: ComposerModelOption[] = []

  // 1) 自定义模型置前展示，突出自主添加的模型
  for (const cm of customModels.value) {
    list.push({
      key: cm.id,
      label: cm.name || cm.model,
      subLabel: cm.model,
      icon: 'ri:sparkling-2-fill',
      badge: cm.thinkingMode ? '自定义 · 思考' : '自定义',
      badgeTone: cm.thinkingMode ? 'indigo' : 'emerald',
      configured: true,
      isCustom: true,
      thinkingMode: cm.thinkingMode,
      isActive: cm.isActive,
    })
  }

  // 2) 已配置的平台服务商紧随其后
  for (const preset of PRESET_PROVIDERS) {
    const cfg = configuredMap.get(preset.key)
    if (cfg) {
      list.push({
        key: preset.key,
        label: preset.label,
        subLabel: cfg.model,
        icon: preset.icon,
        logoImg: preset.logoImg,
        badge: cfg.isActive ? '默认' : '已配置',
        badgeTone: cfg.isActive ? 'rose' : 'emerald',
        configured: true,
        thinkingMode: cfg.thinkingMode,
        isActive: cfg.isActive,
      })
    }
  }

  // 3) 未配置的预设服务商收在尾部作为可选参考
  for (const preset of PRESET_PROVIDERS) {
    if (!configuredMap.has(preset.key)) {
      list.push({
        key: preset.key,
        label: preset.label,
        subLabel: preset.defaultSub || '未配置',
        icon: preset.icon,
        logoImg: preset.logoImg,
        badge: '未配置',
        badgeTone: 'neutral',
        configured: false,
      })
    }
  }

  return list
})

const activeModelMeta = computed(
  () => composerModels.value.find((m) => m.key === activeModel.value) ?? composerModels.value[0]
)

async function loadLlmSettings(preferredId?: string) {
  try {
    const [providers, cfg] = await Promise.all([
      fetchConfiguredLlmProviders().catch(() => [] as ConfiguredLlmProvider[]),
      fetchLlmConfig().catch(() => null),
    ])
    configuredProviders.value = Array.isArray(providers) ? providers : []

    if (preferredId && configuredProviders.value.some((p) => p.id === preferredId)) {
      activeModel.value = preferredId
    } else {
      const def = configuredProviders.value.find((p) => p.isActive)
      if (def) activeModel.value = def.id
      else if (cfg?.active) activeModel.value = cfg.active
      else if (configuredProviders.value.length) activeModel.value = configuredProviders.value[0].id
    }
  } finally {
    llmConfigLoaded.value = true
  }
}

function selectModel(key: string) {
  const target = composerModels.value.find((m) => m.key === key)
  if (target && !target.configured) {
    ElMessage.info(`${target.label} 尚未配置密钥，可在此直接添加自定义网关或前往配置中心填写`)
    customModelDialogOpen.value = true
    return
  }
  activeModel.value = key
}

function mapSessionItem(item: LlmChatSessionItem): ChatSession {
  return {
    id: item.id,
    title: item.title || '新对话',
    updatedAt: item.updatedAt ? new Date(item.updatedAt).getTime() : Date.now(),
    messages: [],
  }
}

async function loadChatSessions() {
  try {
    const sessions = await fetchChatSessions()
    chatSessions.value = Array.isArray(sessions) ? sessions.map(mapSessionItem) : []
  } catch {
    chatSessions.value = []
  }
}

function startOfDay(ts: number) {
  const d = new Date(ts)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

const historyGroups = computed(() => {
  const now = Date.now()
  const todayStart = startOfDay(now)
  const yesterdayStart = todayStart - 24 * 60 * 60 * 1000
  const weekStart = todayStart - 7 * 24 * 60 * 60 * 1000
  const buckets = [
    { label: '今天', items: [] as ChatSession[] },
    { label: '昨天', items: [] as ChatSession[] },
    { label: '上周', items: [] as ChatSession[] },
    { label: '更早', items: [] as ChatSession[] },
  ]
  chatSessions.value
    .slice()
    .sort((a, b) => b.updatedAt - a.updatedAt)
    .forEach((session) => {
      if (session.updatedAt >= todayStart) buckets[0].items.push(session)
      else if (session.updatedAt >= yesterdayStart) buckets[1].items.push(session)
      else if (session.updatedAt >= weekStart) buckets[2].items.push(session)
      else buckets[3].items.push(session)
    })
  return buckets.filter((g) => g.items.length > 0)
})

function scrollToBottom() {
  nextTick(() => {
    if (bubbleScrollRef.value) {
      bubbleScrollRef.value.scrollTop = bubbleScrollRef.value.scrollHeight
    }
  })
}

let typingTimer: ReturnType<typeof setInterval> | null = null

async function handleSend(rawText?: string) {
  const text = (rawText ?? inputText.value).trim()
  if (!text || senderLoading.value) return
  if (!llmConfigLoaded.value) {
    ElMessage.warning('模型配置加载中，请稍候')
    return
  }

  if (!rawText) inputText.value = ''
  welcomeVisible.value = false

  const stockCtx = attachedStock.value
  chatMessages.value.push({
    id: `user_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    role: 'user',
    message: text,
    stockTag: stockCtx ? `${stockCtx.name} (${stockCtx.ts_code})` : undefined,
  })
  const assistantId = `ast_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`
  chatMessages.value.push({
    id: assistantId,
    role: 'assistant',
    message: '',
    loading: true,
  })
  scrollToBottom()

  senderLoading.value = true
  try {
    const result = await sendLlmChat({
      message: text,
      provider: activeModel.value,
      session_id: currentSessionId.value ?? undefined,
      context_ts_code: stockCtx?.ts_code,
    })
    const target = chatMessages.value.find((m) => m.id === assistantId)
    if (!target) return
    if (!result?.content) {
      target.message = result?.message || '模型返回为空，请检查接口配置'
      target.loading = false
      ElMessage.error(target.message)
      return
    }

    target.reasoning = result.reasoning || null
    const reply = result.content
    await new Promise<void>((resolve) => {
      if (typingTimer) clearInterval(typingTimer)
      typingTimer = setInterval(() => {
        target.message = reply.slice(0, target.message.length + 6)
        scrollToBottom()
        if (target.message === reply) {
          target.loading = false
          if (typingTimer) {
            clearInterval(typingTimer)
            typingTimer = null
          }
          resolve()
        }
      }, 20)
    })

    if (result.sessionId) {
      currentSessionId.value = result.sessionId
      activeHistoryId.value = result.sessionId
    }
    await loadChatSessions()
  } catch (err: any) {
    const target = chatMessages.value.find((m) => m.id === assistantId)
    const msg = err?.message || '模型接口调用失败，请检查配置'
    if (target) {
      target.message = msg
      target.loading = false
    }
    ElMessage.error(msg)
  } finally {
    senderLoading.value = false
  }
}

function handleWelcomePrompt(prompt: string) {
  if (prompt.endsWith('：')) {
    inputText.value = prompt
    return
  }
  handleSend(prompt)
}

function startNewChat() {
  welcomeVisible.value = true
  activeHistoryId.value = null
  currentSessionId.value = null
  chatMessages.value = []
}

async function loadHistory(id: number) {
  try {
    const detail = await fetchChatSessionDetail(id)
    if ((detail as any)?.success === false) {
      ElMessage.warning((detail as any)?.message || '会话不存在')
      return
    }
    activeHistoryId.value = id
    currentSessionId.value = id
    welcomeVisible.value = false
    chatMessages.value = (detail.messages || []).map((item) => ({
      id: String(item.id),
      role: item.role === 'assistant' ? 'assistant' : 'user',
      message: item.message,
      loading: false,
    }))
    scrollToBottom()
  } catch {
    ElMessage.error('读取聊天历史失败')
  }
}

async function handleDeleteHistory(id: number) {
  try {
    await deleteChatSession(id)
    chatSessions.value = chatSessions.value.filter((s) => s.id !== id)
    if (currentSessionId.value === id) startNewChat()
    ElMessage.success('会话已删除')
  } catch {
    ElMessage.error('删除会话失败')
  }
}

async function copyReply(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制回答内容')
  } catch {
    ElMessage.error('复制失败')
  }
}

onUnmounted(() => {
  if (typingTimer) {
    clearInterval(typingTimer)
    typingTimer = null
  }
})

onMounted(() => {
  loadChatSessions()
  loadLlmSettings()
})
</script>

<template>
  <div class="chat-root">
    <ChatSidebar
      :open="sidebarOpen"
      :history-groups="historyGroups"
      :active-history-id="activeHistoryId"
      :active-model-label="activeModelMeta?.label"
      :model-configured="Boolean(activeModelMeta?.configured)"
      @new-chat="startNewChat"
      @select-history="loadHistory"
      @delete-history="handleDeleteHistory"
      @toggle-sidebar="sidebarOpen = !sidebarOpen"
      @open-custom-model="customModelDialogOpen = true"
    />

    <div class="chat-main">
      <!-- 侧栏收起时的左上角轻量展开按钮 -->
      <button
        v-if="!sidebarOpen && welcomeVisible"
        class="floating-expand-btn"
        title="展开会话侧栏"
        @click="sidebarOpen = true"
      >
        <Icon icon="ri:sidebar-unfold-line" />
      </button>

      <!-- 欢迎态右上角研判工作区开关 -->
      <button
        v-if="welcomeVisible"
        class="floating-workspace-btn"
        :class="{ active: workspaceOpen }"
        title="展开/收起 K线因果工作区"
        @click="workspaceOpen = !workspaceOpen"
      >
        <Icon icon="ri:candlestick-chart-line" />
        <span>K线研判区</span>
      </button>

      <!-- 活跃对话时的极简顶部栏（欢迎态不占位、不堆叠重复胶囊） -->
      <div v-if="!welcomeVisible" class="chat-topbar">
        <button
          v-if="!sidebarOpen"
          class="topbar-btn"
          title="展开会话侧栏"
          @click="sidebarOpen = true"
        >
          <Icon icon="ri:sidebar-unfold-line" />
        </button>
        <div class="topbar-title">
          <span v-if="activeModelMeta" class="topbar-model-chip">{{ activeModelMeta.label }}</span>
        </div>
        <div class="topbar-actions">
          <button
            class="topbar-cfg-btn"
            :class="{ active: workspaceOpen }"
            @click="workspaceOpen = !workspaceOpen"
          >
            <Icon icon="ri:candlestick-chart-line" />
            <span>K线研判区</span>
          </button>
          <button class="topbar-cfg-btn" @click="customModelDialogOpen = true">
            <Icon icon="ri:equalizer-line" />
            <span>自定义模型</span>
          </button>
        </div>
      </div>

      <!-- WorkBuddy 风格欢迎页（含内置居中大输入框） -->
      <ChatWelcome v-if="welcomeVisible" @select-prompt="handleWelcomePrompt">
        <template #composer>
          <ChatComposer
            v-model="inputText"
            v-model:attached-stock="attachedStock"
            :loading="senderLoading"
            :active-model-key="activeModel"
            :models="composerModels"
            @submit="handleSend()"
            @select-model="selectModel"
            @open-custom-model="customModelDialogOpen = true"
          />
        </template>
      </ChatWelcome>

      <!-- 活跃对话流 -->
      <template v-else>
        <div ref="bubbleScrollRef" class="bubble-scroll">
          <div class="bubble-list">
            <div
              v-for="m in chatMessages"
              :key="m.id"
              class="bubble-row"
              :class="m.role === 'user' ? 'is-user' : 'is-assistant'"
            >
              <img
                v-if="m.role === 'user'"
                :src="currentUserAvatar"
                alt="user"
                class="bubble-avatar"
              >
              <img
                v-else
                :src="aiAvatar"
                alt="AI"
                class="bubble-avatar is-ai"
              >

              <div class="bubble-wrap" :class="m.role">
                <div v-if="m.stockTag" class="msg-stock-tag">
                  <Icon icon="ri:stock-line" />
                  <span>{{ m.stockTag }}</span>
                </div>

                <details v-if="m.reasoning" class="reasoning-box">
                  <summary>
                    <Icon icon="ri:lightbulb-flash-line" />
                    <span>思考过程</span>
                  </summary>
                  <div class="reasoning-text">{{ m.reasoning }}</div>
                </details>

                <div class="bubble-card" :class="m.role === 'user' ? 'is-user' : 'is-assistant'">
                  <div v-if="m.loading && !m.message" class="bubble-loading">
                    <Icon icon="ri:loader-4-line" class="spin" />
                    <span>正在分析推演...</span>
                  </div>
                  <div
                    v-else-if="m.role !== 'user'"
                    class="md-body"
                    v-html="renderMd(m.message)"
                  />
                  <div v-else class="user-text">{{ m.message }}</div>
                </div>

                <div v-if="m.role === 'assistant' && !m.loading && m.message" class="msg-actions">
                  <button class="msg-act-btn" @click="copyReply(m.message)">
                    <Icon icon="ri:file-copy-line" />
                    <span>复制</span>
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="chat-footer">
          <ChatComposer
            v-model="inputText"
            v-model:attached-stock="attachedStock"
            :loading="senderLoading"
            :active-model-key="activeModel"
            :models="composerModels"
            compact
            @submit="handleSend()"
            @select-model="selectModel"
            @open-custom-model="customModelDialogOpen = true"
          />
          <p class="footer-disclaimer">AI 生成内容仅供参考，不构成任何投资建议</p>
        </div>
      </template>
    </div>

    <ResearchWorkspace
      :visible="workspaceOpen"
      :stock="attachedStock"
      @close="workspaceOpen = false"
      @fill-prompt="handleFillWorkspacePrompt"
    />

    <!-- WorkBuddy 风格添加 / 编辑自定义模型弹窗 -->
    <CustomModelDialog
      v-model:visible="customModelDialogOpen"
      :custom-models="customModels"
      @saved="(id) => loadLlmSettings(id)"
      @deleted="() => loadLlmSettings()"
    />
  </div>
</template>

<style lang="scss" scoped>
.chat-root {
  display: flex;
  min-height: calc(100vh - 138px);
  height: calc(100vh - 138px);
  overflow: hidden;
  background: #fff;
}

.chat-main {
  position: relative;
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: radial-gradient(circle at 50% 0%, #f8fafc 0%, #ffffff 55%);
}

.floating-expand-btn {
  position: absolute;
  top: 14px;
  left: 14px;
  z-index: 10;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  border: 1px solid #e5e7eb;
  background: rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(6px);
  color: #64748b;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  cursor: pointer;
  transition: all 0.15s;

  &:hover {
    background: #fff;
    border-color: #cbd5e1;
    color: #111827;
  }
}

.floating-workspace-btn {
  position: absolute;
  top: 14px;
  right: 16px;
  z-index: 10;
  height: 32px;
  padding: 0 11px;
  border-radius: 10px;
  border: 1px solid #e5e7eb;
  background: rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(6px);
  color: #475569;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;

  &:hover,
  &.active {
    background: #eef2ff;
    border-color: #c7d2fe;
    color: #4338ca;
  }
}

.chat-topbar {
  display: flex;
  align-items: center;
  padding: 0 20px;
  height: 46px;
  border-bottom: 1px solid #f1f5f9;
  flex-shrink: 0;
  gap: 10px;
}

.topbar-btn {
  width: 32px;
  height: 32px;
  border: none;
  background: transparent;
  border-radius: 8px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #64748b;
  font-size: 16px;

  &:hover { background: #f1f5f9; color: #0f172a; }
}

.topbar-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: #111827;
  flex: 1;
}

.topbar-model-chip {
  font-size: 11.5px;
  font-weight: 500;
  padding: 2px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.topbar-cfg-btn {
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid #e5e7eb;
  background: #fff;
  color: #374151;
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  transition: all 0.15s;

  &:hover { background: #f8fafc; border-color: #cbd5e1; }
}

.bubble-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 24px 20px;

  &::-webkit-scrollbar { width: 5px; }
  &::-webkit-scrollbar-thumb { border-radius: 3px; background: #e2e8f0; }
}

.bubble-list {
  max-width: 780px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.bubble-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;

  &.is-user { flex-direction: row-reverse; }
}

.bubble-avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  object-fit: cover;
  flex-shrink: 0;
  border: 1px solid #e5e7eb;

  &.is-ai { background: #f8fafc; }
}

.bubble-wrap {
  max-width: 78%;
  display: flex;
  flex-direction: column;
  gap: 5px;

  &.user { align-items: flex-end; }
  &.assistant { align-items: flex-start; }
}

.msg-stock-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #eff6ff;
  color: #1d4ed8;
}

.reasoning-box {
  width: 100%;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 6px 10px;
  font-size: 12px;
  color: #475569;

  summary {
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-weight: 500;
  }

  .reasoning-text {
    margin-top: 6px;
    white-space: pre-wrap;
    line-height: 1.55;
    color: #64748b;
  }
}

.bubble-card {
  border-radius: 14px;
  padding: 11px 15px;
  font-size: 13.5px;
  line-height: 1.65;

  &.is-user {
    background: #18181b;
    color: #fff;
    border-top-right-radius: 4px;
  }

  &.is-assistant {
    background: #f8fafc;
    border: 1px solid #eef0f3;
    color: #111827;
    border-top-left-radius: 4px;
  }
}

.user-text {
  white-space: pre-wrap;
  word-break: break-word;
}

.bubble-loading {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #64748b;
  font-size: 13px;
}

.msg-actions {
  display: flex;
  gap: 6px;
}

.msg-act-btn {
  border: none;
  background: transparent;
  padding: 2px 6px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  color: #6b7280;
  cursor: pointer;

  &:hover { background: #f3f4f6; color: #111827; }
}

.chat-footer {
  padding: 10px 20px 12px;
  border-top: 1px solid #f1f5f9;
  background: #fff;
  flex-shrink: 0;
}

.footer-disclaimer {
  margin: 6px 0 0;
  text-align: center;
  font-size: 11px;
  color: #9ca3af;
}

.md-body :deep(p) { margin: 0 0 8px; &:last-child { margin-bottom: 0; } }
.md-body :deep(ul), .md-body :deep(ol) { margin: 4px 0 8px; padding-left: 18px; }
.md-body :deep(pre) {
  background: #0f172a;
  color: #f8fafc;
  padding: 10px 12px;
  border-radius: 8px;
  overflow-x: auto;
  font-size: 12px;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
.spin { animation: spin 1s linear infinite; }
</style>
