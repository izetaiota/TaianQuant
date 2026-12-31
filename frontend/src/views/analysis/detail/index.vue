<template>
  <div class="analysis-detail-page">
    <!-- 顶部导航 -->
    <div class="page-nav">
      <el-button text @click="$router.push('/analysis/tasks')">
        <el-icon><i class="ri-arrow-left-line" /></el-icon> 返回记录
      </el-button>
      <el-breadcrumb separator="/">
        <el-breadcrumb-item :to="{ path: '/analysis/stock' }">AI 分析</el-breadcrumb-item>
        <el-breadcrumb-item>{{ task?.stock_name || '—' }}（{{ task?.ts_code || '—' }}）</el-breadcrumb-item>
      </el-breadcrumb>
    </div>

    <!-- 空状态 / 任务不存在 -->
    <el-card v-if="notFound" shadow="never" class="status-card">
      <el-empty :description="notFoundReason" :image-size="90">
        <el-button type="primary" @click="$router.push('/analysis/stock')">发起股票分析</el-button>
        <el-button @click="$router.push('/analysis/tasks')">查看分析记录</el-button>
      </el-empty>
    </el-card>

    <!-- 任务状态卡 -->
    <el-card v-else shadow="never" class="status-card" v-loading="pageLoading && !task">
      <div class="status-header">
        <div class="stock-info">
          <span class="stock-name">{{ task?.stock_name || '加载中...' }}</span>
          <span class="stock-code">{{ task?.ts_code }}</span>
          <el-tag :type="statusTagType(task?.status)" size="default">
            <el-icon v-if="task?.status === 'running'" class="rotating"><Loading /></el-icon>
            {{ statusLabel(task?.status) }}
          </el-tag>
        </div>
        <div class="meta-info">
          <el-tag type="info" size="small">{{ depthLabel(task?.analysis_depth) }}分析</el-tag>
          <span class="time">提交于 {{ fmtDt(task?.created_at) }}</span>
          <template v-if="task?.status === 'success' && task?.result">
            <el-button size="small" @click="downloadMd"><el-icon><i class="ri-markdown-line" /></el-icon>&nbsp;MD</el-button>
            <el-button size="small" :loading="htmlExporting" @click="downloadHtml"><el-icon><i class="ri-html5-line" /></el-icon>&nbsp;HTML</el-button>
            <el-button size="small" type="primary" @click="downloadPdf"><el-icon><i class="ri-file-pdf-line" /></el-icon>&nbsp;PDF</el-button>
          </template>
        </div>
      </div>

      <!-- 进度条 -->
      <div class="progress-section" v-if="task?.status !== 'success'">
        <el-progress
          :percentage="currentProgress"
          :status="task?.status === 'failed' ? 'exception' : task?.status === 'success' ? 'success' : undefined"
          :stroke-width="10"
          striped
          :striped-flow="task?.status === 'running'"
          :duration="20"
        />
        <div class="step-indicators">
          <div
            v-for="step in analysisSteps"
            :key="step.key"
            class="step-item"
            :class="{
              active: currentStep === step.key,
              done: stepDone(step.key),
              error: task?.status === 'failed' && currentStep === step.key,
            }"
          >
            <el-icon class="step-icon">
              <SuccessFilled v-if="stepDone(step.key)" />
              <CircleCloseFilled v-else-if="task?.status === 'failed' && currentStep === step.key" />
              <Loading v-else-if="currentStep === step.key" class="rotating" />
              <i v-else :class="step.icon" />
            </el-icon>
            <span>{{ step.label }}</span>
          </div>
        </div>
        <div class="step-message" v-if="progressMessage">
          <el-icon><i class="ri-information-line" /></el-icon>
          {{ progressMessage }}
        </div>
      </div>

      <!-- 错误提示 -->
      <el-alert
        v-if="task?.status === 'failed'"
        type="error"
        :closable="false"
        :title="task?.error_msg || '分析失败，请重试'"
        style="margin-top: 12px;"
      />
    </el-card>

    <!-- 报告区域 (仅 success 后显示) -->
    <template v-if="task?.status === 'success' && task?.result">
      <!-- 最终结论卡 -->
      <el-card shadow="never" class="conclusion-card">
        <template #header>
          <div class="card-header">
            <el-icon color="var(--el-color-primary)" size="18"><i class="ri-trophy-line" /></el-icon>
            <span>研究总监综合结论</span>
          </div>
        </template>
        <div class="conclusion-body">
          <div class="recommendation-badge" :class="recClass(task.result.recommendation)">
            {{ task.result.recommendation || '—' }}
          </div>
          <div class="final-report markdown-body" v-html="renderMarkdown(task.result.final_report)" />
        </div>
      </el-card>

      <!-- 各分析师报告 Tabs -->
      <el-card shadow="never" class="reports-card">
        <template #header>
          <span>各分析师详细报告</span>
        </template>
        <el-tabs v-model="activeTab">
          <el-tab-pane label="📈 技术面" name="market">
            <div class="report-content markdown-body" v-html="renderMarkdown(task.agent_reports?.market)" />
          </el-tab-pane>
          <el-tab-pane label="📊 基本面" name="fundamentals">
            <div class="report-content markdown-body" v-html="renderMarkdown(task.agent_reports?.fundamentals)" />
          </el-tab-pane>
          <el-tab-pane label="📰 消息面" name="news">
            <div class="report-content markdown-body" v-html="renderMarkdown(task.agent_reports?.news)" />
          </el-tab-pane>
          <el-tab-pane v-if="task.agent_reports?.cross_exam" label="⚔️ 交叉质证" name="cross_exam">
            <div class="report-content markdown-body" v-html="renderMarkdown(task.agent_reports?.cross_exam)" />
          </el-tab-pane>
        </el-tabs>
      </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Loading, SuccessFilled, CircleCloseFilled } from '@element-plus/icons-vue'
import { fetchAnalysisTaskDetail, fetchAnalysisTasks, pollTaskProgress, exportAnalysisHtml, AnalysisTaskDetail } from '@/api/analysis'

const route = useRoute()
const router = useRouter()
const rawTaskId = String(route.params.taskId || '')
const activeTaskId = ref(rawTaskId === ':taskId' ? '' : rawTaskId)

const task = ref<AnalysisTaskDetail | null>(null)
const pageLoading = ref(false)
const notFound = ref(false)
const notFoundReason = ref('未找到该分析报告（任务不存在或尚未创建）')
const activeTab = ref('market')
const currentProgress = ref(0)
const currentStep = ref('')
const progressMessage = ref('')
let pollTimer: ReturnType<typeof setInterval> | null = null

const analysisSteps = [
  { key: 'init', label: '初始化', icon: 'ri-settings-3-line' },
  { key: 'data_fetch', label: '数据采集', icon: 'ri-database-2-line' },
  { key: 'market', label: '技术面分析', icon: 'ri-line-chart-line' },
  { key: 'fundamentals', label: '基本面分析', icon: 'ri-funds-box-line' },
  { key: 'news', label: '消息面分析', icon: 'ri-newspaper-line' },
  { key: 'research_manager', label: '综合研判', icon: 'ri-lightbulb-line' },
  { key: 'done', label: '完成', icon: 'ri-check-line' },
]

const stepOrder = analysisSteps.map(s => s.key)

function stepDone(key: string): boolean {
  if (!currentStep.value) return false
  const cur = stepOrder.indexOf(currentStep.value)
  const target = stepOrder.indexOf(key)
  return cur > target && task.value?.status !== 'failed'
}

function fmtDt(s?: string | null) {
  if (!s) return ''
  const utc = s.endsWith('Z') || /[+-]\d{2}:?\d{2}$/.test(s) ? s : s + 'Z'
  return new Date(utc).toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

function statusLabel(s?: string | null) {
  return { pending: '等待中', running: '分析中', success: '已完成', failed: '失败' }[s || ''] || s || ''
}

function statusTagType(s?: string | null): 'info' | 'warning' | 'success' | 'danger' | 'primary' | undefined {
  const m: Record<string, 'info' | 'warning' | 'success' | 'danger'> = { pending: 'info', running: 'warning', success: 'success', failed: 'danger' }
  return m[s || ''] ?? 'info'
}

function depthLabel(d?: string | null) {
  return { quick: '快速', standard: '标准', deep: '深度' }[d || ''] || d || ''
}

function recClass(rec?: string) {
  if (!rec) return ''
  if (/买入|增持/.test(rec)) return 'rec-buy'
  if (/卖出|减仓/.test(rec)) return 'rec-sell'
  return 'rec-hold'
}

/** 把报告 Markdown 渲染成 HTML。报告内容来自模型输出，必须先转义再放进页面或打印窗口。
 *  只支持标题、粗体、斜体、「- 」列表与段落；相邻的列表项归入同一个列表。 */
function markdownToHtml(content?: string | null): string {
  if (!content) return ''
  const escape = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const inline = (s: string) => escape(s)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')

  const blocks: string[] = []
  let list: string[] = []
  const closeList = () => {
    if (list.length) {
      blocks.push(`<ul>${list.join('')}</ul>`)
      list = []
    }
  }
  for (const line of content.split(/\n/)) {
    const heading = line.match(/^(#{1,3}) (.+)$/)
    if (heading) {
      closeList()
      const level = heading[1].length
      blocks.push(`<h${level}>${inline(heading[2])}</h${level}>`)
      continue
    }
    const item = line.match(/^- (.*)$/)
    if (item) {
      list.push(`<li>${inline(item[1])}</li>`)
      continue
    }
    closeList()
    if (line.trim()) blocks.push(`<p>${inline(line)}</p>`)
  }
  closeList()
  return blocks.join('')
}

function renderMarkdown(content?: string | null): string {
  return markdownToHtml(content) || '<p style="color: var(--el-text-color-secondary)">暂无内容</p>'
}

async function loadTask() {
  pageLoading.value = true
  notFound.value = false
  try {
    let targetId = activeTaskId.value
    if (!targetId) {
      const listRes = await fetchAnalysisTasks({ page: 1, page_size: 1 })
      const firstId = listRes?.items?.[0]?.task_id
      if (!firstId) {
        notFound.value = true
        notFoundReason.value = '尚无 AI 股票分析记录，请先发起一次股票分析'
        return
      }
      targetId = firstId
      activeTaskId.value = firstId
      router.replace(`/analysis/detail/${firstId}`)
    }
    const data = await fetchAnalysisTaskDetail(targetId, false)
    task.value = data || null
    if (!task.value) {
      notFound.value = true
      return
    }
    currentProgress.value = task.value.progress
    currentStep.value = task.value.current_step || ''
  } catch (e: any) {
    console.error('加载任务失败', e)
    notFound.value = true
    notFoundReason.value = e?.message || '未找到该分析报告（任务不存在或已被清理）'
  } finally {
    pageLoading.value = false
  }
}

async function pollProgress() {
  if (!task.value || !activeTaskId.value || task.value.status === 'success' || task.value.status === 'failed') {
    stopPolling()
    return
  }
  try {
    const data = await pollTaskProgress(activeTaskId.value)
    if (!data) return

    task.value.status = data.status
    task.value.progress = data.progress
    task.value.current_step = data.current_step

    const rp = data.redis_progress
    if (rp) {
      currentProgress.value = rp.progress || data.progress
      currentStep.value = rp.step || data.current_step || ''
      progressMessage.value = rp.message || ''
    }

    if (data.status === 'success') {
      task.value.result = data.result
      task.value.agent_reports = data.agent_reports
      stopPolling()
      // 重新加载完整任务数据
      await loadTask()
    } else if (data.status === 'failed') {
      task.value.error_msg = data.error_msg
      stopPolling()
    }
  } catch (e) {
    console.error('进度查询失败', e)
  }
}

function startPolling() {
  stopPolling()
  pollTimer = setInterval(pollProgress, 2000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

onMounted(async () => {
  await loadTask()
  if (task.value && (task.value.status === 'pending' || task.value.status === 'running')) {
    startPolling()
  }
})

onUnmounted(stopPolling)

// ── 下载功能 ──────────────────────────────────────────────────

function buildMarkdown(): string {
  const t = task.value!
  const depth = { quick: '快速', standard: '标准', deep: '深度' }[t.analysis_depth] || t.analysis_depth
  const recs = t.result?.recommendation || '—'
  let md = `# ${t.stock_name}（${t.ts_code}）AI 智能分析报告\n\n`
  md += `> 分析深度：${depth} | 提交时间：${fmtDt(t.created_at)} | 完成时间：${fmtDt(t.finished_at)}\n\n`
  md += `---\n\n`
  md += `## 研究总监综合结论\n\n**投资建议：${recs}**\n\n`
  md += (t.result?.final_report || '') + '\n\n---\n\n'
  md += `## 技术面分析报告\n\n` + (t.agent_reports?.market || '') + '\n\n---\n\n'
  md += `## 基本面分析报告\n\n` + (t.agent_reports?.fundamentals || '') + '\n\n---\n\n'
  md += `## 消息面分析报告\n\n` + (t.agent_reports?.news || '') + '\n'
  return md
}

const htmlExporting = ref(false)

async function downloadHtml() {
  const t = task.value
  if (!t) return
  htmlExporting.value = true
  try {
    const res = await exportAnalysisHtml(t.task_id)
    const blob = new Blob([res.html], { type: 'text/html;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = res.filename || `${t.stock_name}_${t.ts_code}_研究报告.html`
    document.body.appendChild(a); a.click(); document.body.removeChild(a)
    URL.revokeObjectURL(url)
  } finally {
    htmlExporting.value = false
  }
}

function downloadMd() {
  const t = task.value!
  const blob = new Blob([buildMarkdown()], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${t.stock_name}_${t.ts_code}_分析报告_${new Date().toISOString().slice(0, 10)}.md`
  document.body.appendChild(a); a.click(); document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

function downloadPdf() {
  const t = task.value!
  const depth = { quick: '快速', standard: '标准', deep: '深度' }[t.analysis_depth] || t.analysis_depth
  const mdToHtml = markdownToHtml
  const rec = t.result?.recommendation || '—'
  const recColor = /买入|增持/.test(rec) ? '#166534' : /卖出|减仓/.test(rec) ? '#991b1b' : '#92400e'
  const recBg   = /买入|增持/.test(rec) ? '#dcfce7' : /卖出|减仓/.test(rec) ? '#fee2e2' : '#fef3c7'
  const html = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>${t.stock_name}（${t.ts_code}）AI分析报告</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'PingFang SC','Microsoft YaHei',sans-serif;font-size:14px;color:#111;padding:40px;max-width:960px;margin:0 auto;line-height:1.8}
  h1{font-size:22px;font-weight:700;border-bottom:3px solid #3b82f6;padding-bottom:10px;margin-bottom:6px}
  h2{font-size:17px;font-weight:600;color:#1d4ed8;margin:28px 0 10px;border-left:4px solid #3b82f6;padding-left:10px}
  h3{font-size:15px;font-weight:600;margin:16px 0 6px}
  p{margin:6px 0}
  ul{margin:6px 0 6px 20px}
  li{margin:3px 0}
  strong{font-weight:600}
  .meta{color:#555;font-size:12px;margin:6px 0 20px}
  .rec{display:inline-block;padding:6px 22px;border-radius:20px;font-size:17px;font-weight:700;margin:10px 0 16px;background:${recBg};color:${recColor}}
  .section{border-top:1px solid #e5e7eb;margin-top:28px;padding-top:10px}
  @media print{body{padding:20px} h2{break-before:avoid} .section{break-before:page}}
</style></head><body>
<h1>${t.stock_name}（${t.ts_code}）AI 智能分析报告</h1>
<p class="meta">分析深度：${depth} &nbsp;|&nbsp; 提交时间：${fmtDt(t.created_at)} &nbsp;|&nbsp; 完成时间：${fmtDt(t.finished_at)}</p>
<h2>研究总监综合结论</h2>
<div class="rec">${rec}</div>
<div>${mdToHtml(t.result?.final_report || '')}</div>
<div class="section"><h2>技术面分析报告</h2><div>${mdToHtml(t.agent_reports?.market || '')}</div></div>
<div class="section"><h2>基本面分析报告</h2><div>${mdToHtml(t.agent_reports?.fundamentals || '')}</div></div>
<div class="section"><h2>消息面分析报告</h2><div>${mdToHtml(t.agent_reports?.news || '')}</div></div>
</body></html>`
  const win = window.open('', '_blank')
  if (!win) return
  win.document.write(html)
  win.document.close()
  win.focus()
  setTimeout(() => { win.print() }, 400)
}
</script>

<style scoped>
.analysis-detail-page {
  padding: 20px;
  max-width: 1200px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-nav {
  display: flex;
  align-items: center;
  gap: 12px;
}

.status-card .status-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.stock-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.stock-name {
  font-size: 20px;
  font-weight: 700;
}

.stock-code {
  font-size: 14px;
  color: var(--el-text-color-secondary);
}

.meta-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.time {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.progress-section {
  margin-top: 8px;
}

.step-indicators {
  display: flex;
  gap: 4px;
  margin-top: 16px;
  flex-wrap: wrap;
}

.step-item {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 16px;
  font-size: 12px;
  background: var(--el-fill-color-light);
  color: var(--el-text-color-secondary);
  border: 1px solid transparent;
  transition: all 0.3s;
}

.step-item.active {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  border-color: var(--el-color-primary-light-5);
}

.step-item.done {
  background: var(--el-color-success-light-9);
  color: var(--el-color-success);
}

.step-item.error {
  background: var(--el-color-danger-light-9);
  color: var(--el-color-danger);
}

.step-message {
  margin-top: 10px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  display: flex;
  align-items: center;
  gap: 6px;
}

.card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.conclusion-body {
  display: flex;
  gap: 20px;
  align-items: flex-start;
}

.recommendation-badge {
  flex-shrink: 0;
  width: 80px;
  height: 80px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  font-weight: 700;
  text-align: center;
  line-height: 1.2;
}

.rec-buy {
  background: #f0fdf4;
  color: #16a34a;
  border: 2px solid #86efac;
}

.rec-sell {
  background: #fff1f2;
  color: #e11d48;
  border: 2px solid #fda4af;
}

.rec-hold {
  background: #fffbeb;
  color: #d97706;
  border: 2px solid #fcd34d;
}

.final-report,
.report-content {
  flex: 1;
  line-height: 1.8;
  font-size: 14px;
}

.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3) {
  font-weight: 600;
  margin: 16px 0 8px;
  color: var(--el-text-color-primary);
}

.markdown-body :deep(h2) { font-size: 16px; }
.markdown-body :deep(h3) { font-size: 14px; }

.markdown-body :deep(strong) { color: var(--el-color-primary); }

.markdown-body :deep(ul) {
  padding-left: 20px;
  margin: 8px 0;
}

.markdown-body :deep(li) {
  margin: 4px 0;
}

.markdown-body :deep(p) {
  margin: 8px 0;
}

.rotating {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
