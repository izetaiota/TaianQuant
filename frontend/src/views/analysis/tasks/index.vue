<template>
  <div class="analysis-tasks-page">
    <el-card shadow="never">
      <template #header>
        <div class="page-header">
          <span>分析记录</span>
          <el-button type="primary" @click="$router.push('/analysis/stock')">
            <el-icon><i class="ri-add-line" /></el-icon> 新建分析
          </el-button>
        </div>
      </template>

      <el-table v-loading="loading" :data="tasks" stripe style="width: 100%">
        <template #empty>
          <el-empty description="暂无分析记录" :image-size="76" />
        </template>
        <el-table-column prop="ts_code" label="股票代码" min-width="110" />
        <el-table-column prop="stock_name" label="股票名称" min-width="120" />
        <el-table-column prop="analysis_depth" label="深度" min-width="85">
          <template #default="{ row }">
            <el-tag :type="depthTagType(row.analysis_depth)" size="small">{{ depthLabel(row.analysis_depth) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">
              <el-icon v-if="row.status === 'running'"><Loading /></el-icon>
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="progress" label="进度" width="140">
          <template #default="{ row }">
            <el-progress
              :percentage="row.progress"
              :status="row.status === 'success' ? 'success' : row.status === 'failed' ? 'exception' : undefined"
              :stroke-width="6"
            />
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="提交时间" width="170">
          <template #default="{ row }">{{ fmtDt(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="finished_at" label="完成时间" width="170">
          <template #default="{ row }">{{ row.finished_at ? fmtDt(row.finished_at) : '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" fixed="right" width="100">
          <template #default="{ row }">
            <el-button type="primary" link @click="$router.push(`/analysis/detail/${row.task_id}`)">
              查看报告
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="total > 0" class="pagination-wrapper">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="prev, pager, next"
          @current-change="() => loadTasks()"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from 'vue'
import { Loading } from '@element-plus/icons-vue'
import { fetchAnalysisTasks, AnalysisListItem } from '@/api/analysis'

const loading = ref(false)
const tasks = ref<AnalysisListItem[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

function fmtDt(s: string) {
  if (!s) return ''
  const utc = s.endsWith('Z') || /[+-]\d{2}:?\d{2}$/.test(s) ? s : s + 'Z'
  return new Date(utc).toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

function depthLabel(d: string) {
  return { quick: '快速', standard: '标准', deep: '深度' }[d] || d
}

function depthTagType(d: string): 'info' | 'warning' | 'success' | 'danger' | 'primary' | undefined {
  const m: Record<string, 'info' | 'warning' | undefined> = { quick: 'info', standard: undefined, deep: 'warning' }
  return m[d] ?? 'info'
}

function statusLabel(s: string) {
  return ({ pending: '等待中', running: '分析中', success: '已完成', failed: '失败' } as Record<string, string>)[s] || s
}

function statusTagType(s: string): 'info' | 'warning' | 'success' | 'danger' | 'primary' | undefined {
  const m: Record<string, 'info' | 'warning' | 'success' | 'danger'> = { pending: 'info', running: 'warning', success: 'success', failed: 'danger' }
  return m[s] ?? 'info'
}

const hasRunning = computed(() => tasks.value.some(t => t.status === 'running' || t.status === 'pending'))
let pollTimer: ReturnType<typeof setInterval> | null = null

async function loadTasks(silent = false) {
  if (!silent) loading.value = true
  try {
    const data = await fetchAnalysisTasks({ page: page.value, page_size: pageSize.value })
    tasks.value = data?.items || []
    total.value = (data as any)?.total || tasks.value.length
  } catch (e) {
    console.error(e)
  } finally {
    if (!silent) loading.value = false
  }
  schedulePoll()
}

function schedulePoll() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null }
  if (hasRunning.value) {
    pollTimer = setInterval(() => loadTasks(true), 3000)
  }
}

onMounted(() => loadTasks())
onUnmounted(() => { if (pollTimer) clearInterval(pollTimer) })
</script>

<style scoped>
.analysis-tasks-page {
  padding: 20px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.pagination-wrapper {
  display: flex;
  justify-content: center;
  margin-top: 16px;
}
</style>
