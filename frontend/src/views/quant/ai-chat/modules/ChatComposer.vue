<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { Icon } from '@iconify/vue'
import request from '@/utils/http'

export interface ComposerModelOption {
  key: string
  label: string
  subLabel?: string
  icon?: string
  logoImg?: string
  badge?: string
  badgeTone?: 'rose' | 'emerald' | 'indigo' | 'amber' | 'neutral'
  configured: boolean
  isCustom?: boolean
  thinkingMode?: boolean
  isActive?: boolean
}

export interface AttachedStock {
  ts_code: string
  name: string
}

const props = defineProps<{
  modelValue: string
  loading: boolean
  activeModelKey: string
  models: ComposerModelOption[]
  attachedStock: AttachedStock | null
  compact?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: string): void
  (e: 'update:attachedStock', v: AttachedStock | null): void
  (e: 'submit'): void
  (e: 'select-model', key: string): void
  (e: 'open-custom-model'): void
}>()

const rootRef = ref<HTMLElement | null>(null)
const textareaRef = ref<HTMLTextAreaElement | null>(null)
const modelMenuOpen = ref(false)
const stockMenuOpen = ref(false)
const slashMenuOpen = ref(false)
const stockQuery = ref('')
const stockResults = ref<{ ts_code: string; name: string; market?: string }[]>([])
const stockActiveIdx = ref(0)
const inlineAtRange = ref<{ start: number; end: number } | null>(null)

const slashCommands = [
  { cmd: '/plan-7 交易计划7要素审查', prompt: '请按「大盘与板块、结构理由、触发与追高上限 P_max、失效止损位、第一观察阻力、双独立提前离场线、浮盈保护上移」7要素逐项审查当前标的是否值得开仓：' },
  { cmd: '/space-risk 空间风险与仓位速算', prompt: '请根据当前支撑/阻力窄带与最近阻力下沿，按 Space/Risk >= 2.0 反算最高可追买价 P_max 与整手建议仓位 Q_max：' },
  { cmd: '/blind-review 去成本盲测复盘', prompt: '请遮住持仓成本与浮盈，仅根据当前价位结构（推进低点、前反弹高点、走势五态与反证条件）评估现在是持有、退出还是观望：' },
  { cmd: '/一页纸财务诊断', prompt: '请结合最新财报与估值分位，帮我做一份公司一页纸核心看点与风险提示' },
  { cmd: '/技术面与量价', prompt: '请帮我解读近期均线趋势、MACD/RSI/KDJ 信号以及关键支撑压力位' },
  { cmd: '/策略回测检查', prompt: '请从过拟合、交易成本、Newey-West t值和样本外衰减角度检查这个策略思路' },
  { cmd: '/今日复盘主线', prompt: '请梳理当前市场情绪阶段、领涨题材主线与资金流向观察重点' },
  { cmd: '/反向质疑', prompt: '请基于当前 A 股个股已获取的财报、现金流、估值与股东增减持证据，站在机构反向/空头审视视角列出最核心的 3 个质疑角度及对应的可证伪观察指标（不得编造未获取数据）：' },
  { cmd: '/财务排雷', prompt: '请逐项排查这只 A 股的财务粉饰风险（应收账款、存货、在建工程、商誉与经营现金流匹配度）、大股东近一年净增减持及是否存在单一客户/供应商依赖：' },
  { cmd: '/壁垒与MD&A', prompt: '请梳理公司近三年收入结构变化最大项、3 个最难复制的竞争壁垒（技术/品牌/渠道）以及 5 年历史 PE 所处分位区间：' },
]

const currentModel = computed(
  () => props.models.find((m) => m.key === props.activeModelKey) ?? props.models[0] ?? null
)

function handleInput(e: Event) {
  const el = e.target as HTMLTextAreaElement
  const val = el.value
  emit('update:modelValue', val)
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 160)}px`

  const cursor = el.selectionStart ?? val.length
  const before = val.slice(0, cursor)
  const atMatch = before.match(/(?:^|\s)@([^\s@]{0,20})$/) || (before.startsWith('@') ? before.match(/^@([^\s@]{0,20})$/) : null)
  if (atMatch) {
    const rawToken = `@${atMatch[1]}`
    const start = cursor - rawToken.length
    inlineAtRange.value = { start, end: cursor }
    stockMenuOpen.value = true
    modelMenuOpen.value = false
    slashMenuOpen.value = false
    stockQuery.value = atMatch[1]
    onStockQueryChange()
    return
  }

  if (inlineAtRange.value !== null) {
    inlineAtRange.value = null
    stockMenuOpen.value = false
  }
  if (val.startsWith('/') && !val.includes(' ') && !val.includes('\n')) {
    slashMenuOpen.value = true
    stockMenuOpen.value = false
    modelMenuOpen.value = false
  } else if (slashMenuOpen.value && !val.startsWith('/')) {
    slashMenuOpen.value = false
  }
}

function handleKeydown(e: KeyboardEvent) {
  if (stockMenuOpen.value) {
    if (e.key === 'Escape') {
      e.preventDefault()
      stockMenuOpen.value = false
      inlineAtRange.value = null
      return
    }
    if (stockResults.value.length > 0) {
      if (e.key === 'ArrowDown') {
        e.preventDefault()
        stockActiveIdx.value = (stockActiveIdx.value + 1) % stockResults.value.length
        return
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault()
        stockActiveIdx.value = (stockActiveIdx.value - 1 + stockResults.value.length) % stockResults.value.length
        return
      }
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        pickStock(stockResults.value[stockActiveIdx.value] || stockResults.value[0])
        return
      }
    }
  }
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    if (!props.loading && props.modelValue.trim()) {
      emit('submit')
    }
  }
}

let searchTimer: ReturnType<typeof setTimeout> | null = null
function onStockQueryChange() {
  if (searchTimer) clearTimeout(searchTimer)
  const q = stockQuery.value.trim()
  if (!q) {
    stockResults.value = []
    stockActiveIdx.value = 0
    return
  }
  searchTimer = setTimeout(async () => {
    try {
      const res = await request.get<any[]>({
        url: '/api/v1/market/stock/search',
        params: { q, limit: 8 },
        showErrorMessage: false,
      })
      stockResults.value = Array.isArray(res) ? res : []
      stockActiveIdx.value = 0
    } catch {
      stockResults.value = []
      stockActiveIdx.value = 0
    }
  }, 150)
}

function pickStock(item: { ts_code: string; name: string }) {
  emit('update:attachedStock', { ts_code: item.ts_code, name: item.name })
  if (inlineAtRange.value !== null) {
    const { start, end } = inlineAtRange.value
    const cur = props.modelValue || ''
    const cleaned = (cur.slice(0, start) + cur.slice(end)).replace(/^\s+/, '')
    emit('update:modelValue', cleaned)
    inlineAtRange.value = null
  }
  stockMenuOpen.value = false
  stockQuery.value = ''
  nextTick(() => textareaRef.value?.focus())
}

function applySlash(prompt: string) {
  const prefix = props.attachedStock ? `针对 ${props.attachedStock.name}(${props.attachedStock.ts_code})：` : ''
  emit('update:modelValue', prefix + prompt)
  slashMenuOpen.value = false
}

function toggleModelMenu() {
  modelMenuOpen.value = !modelMenuOpen.value
  if (modelMenuOpen.value) {
    stockMenuOpen.value = false
    slashMenuOpen.value = false
  }
}

function onClickModel(key: string) {
  emit('select-model', key)
  modelMenuOpen.value = false
}

function onOpenCustomModal() {
  modelMenuOpen.value = false
  emit('open-custom-model')
}

function handleOutsideClick(ev: MouseEvent) {
  if (!rootRef.value) return
  if (!rootRef.value.contains(ev.target as Node)) {
    modelMenuOpen.value = false
    stockMenuOpen.value = false
    slashMenuOpen.value = false
  }
}

onMounted(() => document.addEventListener('mousedown', handleOutsideClick))
onUnmounted(() => document.removeEventListener('mousedown', handleOutsideClick))
</script>

<template>
  <div ref="rootRef" class="wb-composer-outer" :class="{ 'is-compact': compact }">
    <div class="wb-composer-card">
      <!-- 已关联上下文提示条 -->
      <div v-if="attachedStock || currentModel?.thinkingMode" class="ctx-chips">
        <span v-if="attachedStock" class="ctx-pill is-stock">
          <Icon icon="ri:stock-line" />
          <span>@ {{ attachedStock.name }} ({{ attachedStock.ts_code }})</span>
          <button class="ctx-clear" title="移除关联标的" @click="emit('update:attachedStock', null)">
            <Icon icon="ri:close-line" />
          </button>
        </span>
        <span v-if="currentModel?.thinkingMode" class="ctx-pill is-think">
          <Icon icon="ri:lightbulb-flash-line" />
          <span>思考模型已就绪</span>
        </span>
      </div>

      <!-- 多行输入区 -->
      <textarea
        ref="textareaRef"
        :value="modelValue"
        class="wb-textarea"
        :rows="compact ? 1 : 2"
        placeholder="今天帮你看哪只票或分析什么？支持 @ 关联股票行情，/ 调用投研指令"
        :disabled="loading"
        @input="handleInput"
        @keydown="handleKeydown"
      />

      <!-- 卡片底部工具栏 -->
      <div class="wb-toolbar">
        <div class="toolbar-left">
          <!-- @ 关联股票 -->
          <div class="pop-anchor">
            <button
              class="tool-icon-btn"
              title="关联 A 股行情与财报上下文"
              @click="stockMenuOpen = !stockMenuOpen; modelMenuOpen = false; slashMenuOpen = false"
            >
              <Icon icon="ri:add-line" />
            </button>
            <div v-if="stockMenuOpen" class="wb-popover wb-stock-pop">
              <div class="pop-title">@ 关联股票实时摘要</div>
              <el-input
                v-model="stockQuery"
                size="small"
                placeholder="输入代码或名称，如 600519"
                clearable
                @input="onStockQueryChange"
              />
              <div v-if="stockResults.length" class="stock-list">
                <button
                  v-for="(s, idx) in stockResults"
                  :key="s.ts_code"
                  class="stock-item"
                  :class="{ active: idx === stockActiveIdx }"
                  @click="pickStock(s)"
                >
                  <span class="s-code">{{ s.ts_code }}</span>
                  <span class="s-name">{{ s.name }}</span>
                </button>
              </div>
              <div v-else class="pop-empty">输入股票代码/简称以注入本地最新价格与财报背景（↑↓选择、Enter确认）</div>
            </div>
          </div>

          <!-- / 投研快捷指令 -->
          <div class="pop-anchor">
            <button
              class="tool-pill-btn"
              @click="slashMenuOpen = !slashMenuOpen; modelMenuOpen = false; stockMenuOpen = false"
            >
              <Icon icon="ri:slash-commands-2" />
              <span>指令</span>
            </button>
            <div v-if="slashMenuOpen" class="wb-popover wb-slash-pop">
              <div class="pop-title">快捷投研指令</div>
              <button
                v-for="item in slashCommands"
                :key="item.cmd"
                class="slash-item"
                @click="applySlash(item.prompt)"
              >
                <span class="sl-cmd">{{ item.cmd }}</span>
                <span class="sl-desc">{{ item.prompt }}</span>
              </button>
            </div>
          </div>
        </div>

        <div class="toolbar-right">
          <!-- WorkBuddy 模型选择器（下拉弹出 + 底部「配置自定义模型」） -->
          <div class="pop-anchor">
            <el-tooltip
              :disabled="Boolean(currentModel?.configured)"
              content="该模型尚未配置 API Key，点击切换或配置模型"
              placement="top"
            >
              <button
                class="model-pill"
                :class="{ open: modelMenuOpen }"
                :title="currentModel?.configured ? undefined : '该模型尚未配置 API Key，点击切换或配置模型'"
                @click="toggleModelMenu"
              >
                <img v-if="currentModel?.logoImg" :src="currentModel.logoImg" class="m-logo" alt="">
                <Icon v-else :icon="currentModel?.icon || 'ri:sparkling-2-fill'" class="m-icon" />
                <span class="m-label">{{ currentModel?.label || '选择模型' }}</span>
                <span v-if="!currentModel?.configured" class="m-dot-warn" />
                <Icon icon="ri:arrow-down-s-line" class="m-arrow" />
              </button>
            </el-tooltip>

            <div v-if="modelMenuOpen" class="wb-popover wb-model-pop">
              <div class="model-scroll">
                <button
                  v-for="m in models"
                  :key="m.key"
                  class="model-row"
                  :class="{ active: m.key === activeModelKey, unconfigured: !m.configured }"
                  @click="onClickModel(m.key)"
                >
                  <div class="row-left">
                    <img v-if="m.logoImg" :src="m.logoImg" class="m-logo" alt="">
                    <Icon v-else :icon="m.icon || 'ri:robot-2-line'" class="m-icon" />
                    <span class="row-name">{{ m.label }}</span>
                    <span v-if="m.badge" class="row-badge" :class="`tone-${m.badgeTone || 'neutral'}`">
                      {{ m.badge }}
                    </span>
                  </div>
                  <div class="row-right">
                    <span v-if="m.subLabel" class="row-sub">{{ m.subLabel }}</span>
                    <Icon v-if="m.key === activeModelKey" icon="ri:check-line" class="row-check" />
                  </div>
                </button>
              </div>
              <div class="model-pop-divider" />
              <button class="model-config-entry" @click="onOpenCustomModal">
                <Icon icon="ri:edit-line" />
                <span>配置自定义模型</span>
              </button>
            </div>
          </div>

          <!-- 发送按钮 -->
          <button
            class="send-circle-btn"
            :class="{ ready: modelValue.trim() && !loading }"
            :disabled="!modelValue.trim() || loading"
            title="发送 (Enter)"
            @click="emit('submit')"
          >
            <Icon v-if="loading" icon="ri:loader-4-line" class="spin" />
            <Icon v-else icon="ri:arrow-up-line" />
          </button>
        </div>
      </div>
    </div>

    <!-- 卡片下方辅助状态栏（轻量化操作入口） -->
    <div v-if="!compact" class="wb-subbar">
      <button
        class="subbar-link"
        @click="stockMenuOpen = !stockMenuOpen; modelMenuOpen = false; slashMenuOpen = false"
      >
        <Icon icon="ri:folder-line" />
        <span>{{ attachedStock ? `上下文：${attachedStock.name} (${attachedStock.ts_code})` : '关联个股上下文' }}</span>
      </button>
      <button class="subbar-link" @click="onOpenCustomModal">
        <Icon icon="ri:equalizer-line" />
        <span>{{ currentModel?.configured ? `自定义模型配置 · ${currentModel.label}` : '配置自定义模型与 API Key' }}</span>
      </button>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.wb-composer-outer {
  width: 100%;
  max-width: 680px;
  margin: 0 auto;

  &.is-compact {
    max-width: 780px;
  }
}

.wb-composer-card {
  position: relative;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 18px;
  padding: 14px 16px 10px;
  box-shadow: 0 8px 28px rgba(15, 23, 42, 0.05);
  transition: border-color 0.2s, box-shadow 0.2s;

  &:focus-within {
    border-color: #cbd5e1;
    box-shadow: 0 10px 32px rgba(15, 23, 42, 0.08);
  }
}

.ctx-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 8px;
}

.ctx-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11.5px;

  &.is-stock {
    background: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #dbeafe;
  }
  &.is-think {
    background: #f5f3ff;
    color: #6d28d9;
    border: 1px solid #ede9fe;
  }
}

.ctx-clear {
  border: none;
  background: transparent;
  padding: 0;
  color: inherit;
  cursor: pointer;
  display: inline-flex;
  opacity: 0.7;
  &:hover { opacity: 1; }
}

.wb-textarea {
  width: 100%;
  border: none;
  outline: none;
  resize: none;
  background: transparent;
  font-size: 14px;
  line-height: 1.6;
  color: #111827;
  font-family: inherit;
  min-height: 24px;
  max-height: 160px;

  &::placeholder { color: #9ca3af; }
}

.wb-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
  gap: 8px;
}

.toolbar-left,
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 6px;
}

.pop-anchor {
  position: relative;
}

.tool-icon-btn {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  border: 1px solid transparent;
  background: transparent;
  color: #4b5563;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  cursor: pointer;
  transition: background 0.15s;

  &:hover { background: #f3f4f6; }
}

.tool-pill-btn {
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid #e5e7eb;
  background: #f9fafb;
  color: #4b5563;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;

  &:hover { background: #f3f4f6; border-color: #d1d5db; }
}

.model-pill {
  height: 30px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid #e5e7eb;
  background: #fff;
  color: #1f2937;
  font-size: 12.5px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  transition: all 0.15s;

  &:hover, &.open {
    background: #f8fafc;
    border-color: #cbd5e1;
  }
}

.m-logo {
  width: 15px;
  height: 15px;
  object-fit: contain;
  flex-shrink: 0;
}

.m-icon {
  font-size: 14px;
  color: #334155;
  flex-shrink: 0;
}

.m-label {
  max-width: 170px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.m-dot-warn {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #f59e0b;
}

.m-arrow {
  font-size: 14px;
  color: #9ca3af;
}

.send-circle-btn {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  border: none;
  background: #e5e7eb;
  color: #fff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  cursor: not-allowed;
  transition: all 0.18s;

  &.ready {
    background: #18181b;
    cursor: pointer;

    &:hover { background: #27272a; transform: translateY(-1px); }
  }
}

.wb-popover {
  position: absolute;
  bottom: calc(100% + 10px);
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  box-shadow: 0 14px 36px rgba(15, 23, 42, 0.12);
  z-index: 60;
}

.wb-model-pop {
  right: 0;
  width: 320px;
  padding: 6px;
}

.model-scroll {
  max-height: 320px;
  overflow-y: auto;

  &::-webkit-scrollbar { width: 4px; }
  &::-webkit-scrollbar-thumb { border-radius: 2px; background: #e5e7eb; }
}

.model-row {
  width: 100%;
  border: none;
  background: transparent;
  padding: 8px 10px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  cursor: pointer;
  text-align: left;
  transition: background 0.12s;

  &:hover { background: #f8fafc; }
  &.active { background: #f1f5f9; }
  &.unconfigured { opacity: 0.72; }
}

.row-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.row-name {
  font-size: 13px;
  color: #111827;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-badge {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 999px;
  white-space: nowrap;

  &.tone-rose { background: #fef2f2; color: #ef4444; }
  &.tone-emerald { background: #ecfdf5; color: #10b981; }
  &.tone-indigo { background: #eef2ff; color: #6366f1; }
  &.tone-amber { background: #fffbeb; color: #d97706; }
  &.tone-neutral { background: #f3f4f6; color: #6b7280; }
}

.row-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.row-sub {
  font-size: 11px;
  color: #9ca3af;
  max-width: 85px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-check {
  font-size: 15px;
  color: #10b981;
}

.model-pop-divider {
  height: 1px;
  background: #f1f5f9;
  margin: 4px 6px;
}

.model-config-entry {
  width: 100%;
  border: none;
  background: transparent;
  padding: 9px 10px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 500;
  color: #1f2937;
  cursor: pointer;

  &:hover { background: #f8fafc; }
}

.wb-stock-pop {
  left: 0;
  width: 270px;
  padding: 10px;
}

.wb-slash-pop {
  left: 0;
  width: 320px;
  padding: 8px;
}

.pop-title {
  font-size: 11.5px;
  font-weight: 600;
  color: #6b7280;
  margin-bottom: 8px;
}

.stock-list {
  margin-top: 6px;
  max-height: 200px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.stock-item {
  border: none;
  background: transparent;
  padding: 6px 8px;
  border-radius: 7px;
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-size: 12.5px;

  &:hover, &.active { background: #f3f4f6; }
  .s-code { font-weight: 600; color: #2563eb; }
  .s-name { color: #1f2937; }
}

.pop-empty {
  font-size: 11.5px;
  color: #9ca3af;
  padding: 8px 2px 2px;
}

.slash-item {
  width: 100%;
  border: none;
  background: transparent;
  padding: 7px 8px;
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  text-align: left;
  cursor: pointer;

  &:hover { background: #f8fafc; }
  .sl-cmd { font-size: 12.5px; font-weight: 600; color: #111827; }
  .sl-desc { font-size: 11px; color: #6b7280; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
}

.wb-subbar {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 8px 8px 0;
}

.subbar-link {
  border: none;
  background: transparent;
  padding: 2px 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #6b7280;
  cursor: pointer;

  &:hover { color: #111827; }
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
.spin { animation: spin 1s linear infinite; }
</style>
