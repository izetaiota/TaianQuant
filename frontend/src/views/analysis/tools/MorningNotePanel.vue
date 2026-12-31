<template>
  <div class="space-y-4">
    <div class="art-card-sm !px-5 !py-4 flex flex-wrap items-center gap-3">
      <el-date-picker
        v-model="tradeDate"
        type="date"
        value-format="YYYYMMDD"
        placeholder="基准交易日（默认最新）"
        clearable
        style="width: 190px"
      />
      <el-checkbox v-model="withAi">调用大模型生成导语</el-checkbox>
      <el-select
        v-if="withAi"
        v-model="provider"
        placeholder="选择模型"
        style="width: 160px"
        clearable
      >
        <el-option v-for="p in providers" :key="p.id" :label="`${p.id} (${p.model})`" :value="p.id" />
      </el-select>
      <el-button type="primary" :loading="loading" @click="loadNote">生成晨会纪要</el-button>
      <el-button v-if="note" plain @click="copyMarkdown">复制 Markdown 纪要</el-button>
    </div>

    <el-alert v-if="loadError" type="error" :closable="false" show-icon :title="loadError">
      <template #default>
        <div class="flex items-center gap-3 mt-1">
          <span class="text-[12px]">可检查数据源同步状态或点击重试重新生成。</span>
          <el-button size="small" type="danger" plain :loading="loading" @click="loadNote">重试</el-button>
        </div>
      </template>
    </el-alert>

    <div v-if="note" class="space-y-4">
      <!-- AI 导语或降级提示 -->
      <el-alert v-if="note.ai_brief" type="success" :closable="false" title="AI 晨会核心导语">
        <div class="text-[13px] leading-relaxed">{{ note.ai_brief }}</div>
      </el-alert>
      <el-alert v-else-if="note.ai_note" type="info" :closable="false" :title="note.ai_note" />

      <!-- A 股作战环境评分卡与防守闸门 -->
      <div v-if="note.environment_score" class="art-card-sm !px-5 !py-4 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2.5">
            <span class="text-[14px] font-semibold text-g-900">A 股作战环境评分</span>
            <el-tag
              :type="note.environment_score.stance_level === 'strong' ? 'danger' : note.environment_score.stance_level === 'defense' ? 'info' : 'warning'"
              effect="dark"
              size="small"
            >
              {{ note.environment_score.total_score }} / {{ note.environment_score.max_score }} 分 · {{ note.environment_score.stance }}
            </el-tag>
            <el-tag
              v-if="note.environment_score.triggered_gate_count > 0"
              type="warning"
              effect="plain"
              size="small"
            >
              已触发 {{ note.environment_score.triggered_gate_count }} 项防守闸门
            </el-tag>
            <el-tag v-else type="success" effect="plain" size="small">防守闸门全通过</el-tag>
          </div>
          <span v-if="note.environment_score.market_amount_ratio != null" class="text-[12px] text-g-500">
            两市成交 {{ note.environment_score.market_amount_yi }} 亿（20日均 {{ note.environment_score.market_amount_ma20_yi }} 亿 · {{ note.environment_score.market_amount_ratio.toFixed(2) }}x）
          </span>
        </div>

        <div class="text-[12px] text-g-600">{{ note.environment_score.action_hint }}</div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          <div
            v-for="d in note.environment_score.dimensions"
            :key="d.key"
            class="rounded-md border border-g-200 px-3 py-2 bg-g-50/60"
          >
            <div class="flex items-center justify-between text-[11px] text-g-500">
              <span>{{ d.label }}</span>
              <span
                class="font-semibold"
                :class="d.status === 'good' ? 'text-red-500' : d.status === 'weak' ? 'text-emerald-600' : 'text-amber-600'"
              >
                {{ d.score != null ? `${d.score}/${d.max}` : '—' }}
              </span>
            </div>
            <div class="text-[12px] font-medium text-g-800 mt-1 truncate" :title="d.value_text">{{ d.value_text }}</div>
          </div>
        </div>

        <div class="flex flex-wrap gap-2 pt-1">
          <el-tag
            v-for="g in note.environment_score.defense_gates"
            :key="g.key"
            :type="g.triggered ? 'danger' : 'info'"
            :effect="g.triggered ? 'light' : 'plain'"
            size="small"
          >
            {{ g.triggered ? '⚠ ' : '✓ ' }}{{ g.label }}（{{ g.detail }}）
          </el-tag>
        </div>
      </div>

      <!-- 情绪 + 资金概览 -->
      <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div class="art-card-sm !px-4 !py-3.5 space-y-1">
          <div class="text-[12px] text-g-400">
            市场情绪定位（{{ note.emotion?.trade_date || '暂缺' }}）
          </div>
          <div v-if="note.emotion" class="text-[16px] font-bold text-g-900">
            {{ note.emotion.score }} 分 · {{ note.emotion.phase }}
            <el-tag size="small" class="ml-1">{{ note.emotion.confidence }}</el-tag>
          </div>
          <div v-if="note.emotion" class="text-[12px] text-g-600">
            涨停 {{ note.emotion.up_count }} / 跌停 {{ note.emotion.down_count }} / 炸板 {{ note.emotion.broken_count }} · 最高 {{ note.emotion.max_board }} 板
          </div>
          <div v-else class="text-[12px] text-g-400">暂无情绪快照</div>
        </div>

        <div class="art-card-sm !px-4 !py-3.5 space-y-1">
          <div class="text-[12px] text-g-400">
            沪深港通（{{ note.funds.hsgt_date || '暂缺' }}）
          </div>
          <div v-if="note.funds.north_money_m != null" class="text-[16px] font-bold text-g-900">
            北向 {{ note.funds.north_money_m }} 百万
          </div>
          <div class="text-[12px] text-g-600">
            南向：{{ note.funds.south_money_m != null ? `${note.funds.south_money_m} 百万` : '—' }}
          </div>
        </div>

        <div class="art-card-sm !px-4 !py-3.5 space-y-1">
          <div class="text-[12px] text-g-400">
            宽基/行业 ETF 估算净申赎（{{ note.funds.etf_date || '暂缺' }}）
          </div>
          <div
            v-if="note.funds.etf_est_net_yi != null"
            class="text-[16px] font-bold"
            :class="note.funds.etf_est_net_yi >= 0 ? 'text-red-500' : 'text-emerald-600'"
          >
            {{ note.funds.etf_est_net_yi >= 0 ? '+' : '' }}{{ note.funds.etf_est_net_yi }} 亿元
          </div>
          <div v-else class="text-[12px] text-g-400">暂无 ETF 份额估算</div>
        </div>
      </div>

      <!-- 指数 & 热点题材 -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div class="art-card-sm !px-4 !py-3.5 space-y-2">
          <div class="text-[13px] font-semibold text-g-800">核心指数表现（{{ note.data_dates.index || '暂缺' }}）</div>
          <el-table :data="note.indices" size="small" border>
            <el-table-column prop="name" label="指数" />
            <el-table-column prop="close" label="收盘" align="right" />
            <el-table-column label="涨跌幅" align="right">
              <template #default="{ row }">
                <span :class="(row.pct_chg ?? 0) >= 0 ? 'text-red-500' : 'text-emerald-600'">
                  {{ row.pct_chg != null ? `${row.pct_chg > 0 ? '+' : ''}${row.pct_chg}%` : '—' }}
                </span>
              </template>
            </el-table-column>
            <el-table-column prop="amount_yi" label="成交额(亿)" align="right" />
          </el-table>
        </div>

        <div class="art-card-sm !px-4 !py-3.5 space-y-2">
          <div class="text-[13px] font-semibold text-g-800">热点题材与龙虎榜</div>
          <div v-if="note.top_themes.length" class="flex flex-wrap gap-1.5">
            <el-tag v-for="t in note.top_themes" :key="t.theme" size="small" effect="plain">
              {{ t.theme }} ({{ t.count }})
            </el-tag>
          </div>
          <div v-else class="text-[12px] text-g-400">暂无热门题材统计</div>
          <div v-if="note.lhb_top.length" class="text-[12px] text-g-600 space-y-1 pt-1">
            <div v-for="x in note.lhb_top" :key="x.ts_code" class="flex justify-between">
              <span>{{ x.name }} ({{ x.ts_code }})</span>
              <span>净买 {{ x.net_amount_wan ?? '—' }} 万</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Markdown 原文预览 -->
      <div class="art-card-sm !px-5 !py-4 space-y-2">
        <div class="text-[13px] font-semibold text-g-800">标准化 Markdown 纪要（含分板块交易日与口径标注）</div>
        <pre class="md-preview">{{ note.markdown }}</pre>
      </div>
    </div>

    <div v-else-if="!loading && !loadError" class="art-card-sm !px-5 !py-8 text-center">
      <el-empty description="点击上方「生成晨会纪要」加载最新交易日纪要" :image-size="72" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchConfiguredProviders,
  fetchMorningNote,
  generateMorningNote,
  type ConfiguredProvider,
  type MorningNoteResult,
} from '@/api/analysis'

const props = withDefaults(defineProps<{ active?: boolean }>(), { active: true })

const tradeDate = ref('')
const withAi = ref(false)
const provider = ref<string | null>(null)
const providers = ref<ConfiguredProvider[]>([])
const loading = ref(false)
const note = ref<MorningNoteResult | null>(null)
const loadError = ref('')
const initialized = ref(false)

async function loadNote() {
  loading.value = true
  loadError.value = ''
  try {
    note.value = withAi.value
      ? await generateMorningNote({ trade_date: tradeDate.value || null, with_ai: true, provider: provider.value })
      : await fetchMorningNote(tradeDate.value || undefined)
    initialized.value = true
  } catch (err: any) {
    loadError.value = err?.message || '晨会纪要加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

async function copyMarkdown() {
  if (!note.value?.markdown) return
  try {
    await navigator.clipboard.writeText(note.value.markdown)
    ElMessage.success('已复制晨会纪要 Markdown')
  } catch {
    ElMessage.error('复制失败，请手动选中复制')
  }
}

watch(
  () => props.active,
  (isActive) => {
    if (isActive && !initialized.value && !loading.value) {
      loadNote()
    }
  }
)

onMounted(async () => {
  try {
    const list = await fetchConfiguredProviders()
    providers.value = Array.isArray(list) ? list : []
    provider.value = providers.value.find((p) => p.isActive)?.id ?? providers.value[0]?.id ?? null
  } catch {
    providers.value = []
  }
  if (props.active) {
    loadNote()
  }
})
</script>

<style scoped>
.md-preview {
  white-space: pre-wrap;
  word-break: break-word;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
  padding: 12px;
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-regular);
  max-height: 360px;
  overflow-y: auto;
}
</style>
