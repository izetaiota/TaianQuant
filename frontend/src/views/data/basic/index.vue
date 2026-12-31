<template>
  <div class="data-page">
    <!-- 任务列表卡片 -->
    <el-card shadow="never" class="task-card">
      <template #header>
        <div class="card-header">
          <span class="card-title">基础数据同步任务</span>
          <el-button size="small" :icon="RefreshRight" @click="loadSummary" :loading="summaryLoading">
            刷新
          </el-button>
        </div>
      </template>

      <el-table :data="taskList" v-loading="summaryLoading" border stripe>
        <el-table-column type="index" label="#" width="50" align="center" />
        <el-table-column label="任务名称" min-width="130">
          <template #default="{ row }">
            <span class="task-label">{{ row.label }}</span>
          </template>
        </el-table-column>
        <el-table-column label="最近执行" width="170">
          <template #default="{ row }">
            <span class="time-text">{{ row.last_started_at ?? '--' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="耗时" width="90" align="center">
          <template #default="{ row }">
            {{ row.last_duration_s != null ? formatDuration(row.last_duration_s) : '--' }}
          </template>
        </el-table-column>
        <el-table-column label="记录数" width="90" align="center">
          <template #default="{ row }">
            {{ row.last_records != null ? row.last_records.toLocaleString() : '--' }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <template v-if="runningTasks[row.task_key]">
              <el-tag type="warning" size="small">
                <el-icon class="spin-icon"><Loading /></el-icon> 执行中
              </el-tag>
            </template>
            <template v-else>
              <el-tag v-if="row.last_status === 'success'" type="success" size="small">成功</el-tag>
              <el-tag v-else-if="row.last_status === 'failed'" type="danger" size="small">失败</el-tag>
              <el-tag v-else-if="row.last_status === 'running'" type="warning" size="small">执行中</el-tag>
              <el-tag v-else type="info" size="small">未执行</el-tag>
            </template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="center">
          <template #default="{ row }">
            <el-button
              type="primary"
              size="small"
              :loading="!!runningTasks[row.task_key]"
              :disabled="!!runningTasks[row.task_key]"
              @click="handleExecute(row)"
            >
              执行
            </el-button>
            <el-button size="small" @click="openLogDrawer(row)">日志</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 日志 Drawer -->
    <el-drawer
      v-model="drawerVisible"
      :title="`${currentTask?.label ?? ''} — 执行日志`"
      size="60%"
      direction="rtl"
      destroy-on-close
    >
      <!-- 过滤栏 -->
      <div class="log-filter">
        <el-select v-model="logFilter.status" placeholder="全部状态" clearable size="small" style="width:120px">
          <el-option label="成功" value="success" />
          <el-option label="失败" value="failed" />
          <el-option label="执行中" value="running" />
        </el-select>
        <el-date-picker
          v-model="logFilter.dateRange"
          type="daterange"
          size="small"
          range-separator="~"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          value-format="YYYY-MM-DD"
          style="width:240px"
        />
        <el-button size="small" type="primary" @click="loadLogs(1)">查询</el-button>
      </div>

      <!-- 日志表格 -->
      <el-table
        :data="logList"
        v-loading="logLoading"
        border
        size="small"
        row-key="id"
      >
        <el-table-column label="开始时间" width="155" prop="started_at" />
        <el-table-column label="结束时间" width="155" prop="finished_at">
          <template #default="{ row }">{{ row.finished_at ?? '--' }}</template>
        </el-table-column>
        <el-table-column label="耗时" width="80" align="center">
          <template #default="{ row }">
            {{ row.duration_s != null ? formatDuration(row.duration_s) : '--' }}
          </template>
        </el-table-column>
        <el-table-column label="记录数" width="80" align="center">
          <template #default="{ row }">
            {{ row.records != null ? row.records.toLocaleString() : '--' }}
          </template>
        </el-table-column>
        <el-table-column label="重试" width="55" align="center" prop="retry_count" />
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="错误摘要" min-width="140">
          <template #default="{ row }">
            <span class="err-msg" :title="row.message ?? ''">{{ row.message ?? '--' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button
              v-if="row.status === 'failed'"
              size="small"
              type="warning"
              @click="handleRetry(row)"
            >重试</el-button>
            <el-button
              v-if="row.status === 'failed'"
              size="small"
              link
              @click="openDetail(row)"
            >详情</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="log-pagination">
        <el-pagination
          v-model:current-page="logPage"
          v-model:page-size="logPageSize"
          :total="logTotal"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          small
          @change="loadLogs(logPage)"
        />
      </div>
    </el-drawer>

    <!-- 错误详情 Dialog -->
    <el-dialog v-model="detailVisible" title="错误详情" width="700px" destroy-on-close>
      <div class="detail-meta">
        <span>任务：{{ detailLog?.task_name }}</span>
        <span>开始：{{ detailLog?.started_at }}</span>
        <span>结束：{{ detailLog?.finished_at }}</span>
      </div>
      <div class="detail-message" v-if="detailLog?.message">
        <strong>错误摘要：</strong>{{ detailLog.message }}
      </div>
      <pre class="detail-traceback">{{ detailLog?.error_detail ?? '无 traceback 记录' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
  import { ref, reactive, onMounted, onUnmounted } from 'vue'
  import { ElMessage } from 'element-plus'
  import { RefreshRight, Loading } from '@element-plus/icons-vue'
  import {
    fetchTaskSummary,
    triggerTask,
    fetchTaskStatus,
    fetchSyncLogs,
    fetchSyncLogDetail,
    type TaskSummary,
    type SyncLogItem,
    type SyncLogDetail,
  } from '@/api/data'

  defineOptions({ name: 'DataBasic' })

  // ── 任务列表 ──────────────────────────────────────────────────
  const taskList = ref<TaskSummary[]>([])
  const summaryLoading = ref(false)
  const runningTasks = reactive<Record<string, string>>({})  // key → celery task_id
  const pollingTimers = reactive<Record<string, number>>({})

  async function loadSummary() {
    summaryLoading.value = true
    try {
      taskList.value = (await fetchTaskSummary()) as unknown as TaskSummary[]
    } finally {
      summaryLoading.value = false
    }
  }

  async function handleExecute(row: TaskSummary) {
    try {
      const res = (await triggerTask(row.task_key)) as unknown as { task_id: string }
      runningTasks[row.task_key] = res.task_id
      ElMessage.success(`${row.label} 已触发`)
      startPolling(row.task_key, res.task_id)
    } catch {
      ElMessage.error('触发失败，请检查 Celery 服务是否运行')
    }
  }

  function startPolling(taskKey: string, taskId: string) {
    if (pollingTimers[taskKey]) clearInterval(pollingTimers[taskKey])
    pollingTimers[taskKey] = window.setInterval(async () => {
      try {
        const s = (await fetchTaskStatus(taskId)) as unknown as { state: string }
        if (s.state === 'SUCCESS' || s.state === 'FAILURE') {
          clearInterval(pollingTimers[taskKey])
          delete pollingTimers[taskKey]
          delete runningTasks[taskKey]
          await loadSummary()
          if (s.state === 'SUCCESS') {
            ElMessage.success(`${taskKey} 执行完成`)
          } else {
            ElMessage.error(`${taskKey} 执行失败，查看日志获取详情`)
          }
        }
      } catch { /* ignore polling errors */ }
    }, 2000)
  }

  onUnmounted(() => {
    Object.values(pollingTimers).forEach((timer) => clearInterval(timer))
  })

  // ── 日志 Drawer ───────────────────────────────────────────────
  const drawerVisible = ref(false)
  const currentTask = ref<TaskSummary | null>(null)
  const logList = ref<SyncLogItem[]>([])
  const logLoading = ref(false)
  const logTotal = ref(0)
  const logPage = ref(1)
  const logPageSize = ref(20)
  const logFilter = reactive<{ status: string; dateRange: string[] | null }>({
    status: '',
    dateRange: null,
  })

  function openLogDrawer(row: TaskSummary) {
    currentTask.value = row
    logFilter.status = ''
    logFilter.dateRange = null
    drawerVisible.value = true
    loadLogs(1)
  }

  async function loadLogs(page: number) {
    if (!currentTask.value) return
    logLoading.value = true
    logPage.value = page
    try {
      const params: Record<string, unknown> = {
        task_name: currentTask.value.task_name,
        page,
        page_size: logPageSize.value,
      }
      if (logFilter.status) params.status = logFilter.status
      if (logFilter.dateRange?.length === 2) {
        params.start_date = logFilter.dateRange[0]
        params.end_date = logFilter.dateRange[1]
      }
      const res = (await fetchSyncLogs(params as Parameters<typeof fetchSyncLogs>[0])) as unknown as {
        total: number; items: SyncLogItem[]
      }
      logTotal.value = res.total
      logList.value = res.items
    } finally {
      logLoading.value = false
    }
  }

  async function handleRetry(row: SyncLogItem) {
    if (!currentTask.value) return
    try {
      const res = (await triggerTask(currentTask.value.task_key)) as unknown as { task_id: string }
      runningTasks[currentTask.value.task_key] = res.task_id
      ElMessage.success('已重新触发任务')
      startPolling(currentTask.value.task_key, res.task_id)
    } catch {
      ElMessage.error('触发失败')
    }
  }

  // ── 错误详情 Dialog ───────────────────────────────────────────
  const detailVisible = ref(false)
  const detailLog = ref<SyncLogDetail | null>(null)

  async function openDetail(row: SyncLogItem) {
    const res = (await fetchSyncLogDetail(row.id)) as unknown as SyncLogDetail
    detailLog.value = res
    detailVisible.value = true
  }

  // ── 工具函数 ──────────────────────────────────────────────────
  function formatDuration(s: number): string {
    if (s < 60) return `${s}s`
    if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`
    return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`
  }

  function statusTagType(status: string): 'success' | 'danger' | 'warning' | 'info' {
    if (status === 'success') return 'success'
    if (status === 'failed') return 'danger'
    if (status === 'running') return 'warning'
    return 'info'
  }

  function statusLabel(status: string) {
    return { success: '成功', failed: '失败', running: '执行中' }[status] ?? status
  }

  onMounted(() => loadSummary())
</script>

<style scoped>
.data-page {
  padding: 16px;
}

.task-card :deep(.el-card__header) {
  background: #fafbff;
  padding: 12px 16px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-title {
  font-size: 15px;
  font-weight: 600;
  color: #333;
}

.task-label {
  font-weight: 500;
  color: #333;
}

.time-text {
  font-size: 12px;
  color: #666;
  font-family: monospace;
}

.spin-icon {
  animation: spin 1s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

/* 日志 Drawer */
.log-filter {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
  flex-wrap: wrap;
}

.log-pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

.err-msg {
  font-size: 12px;
  color: #ff4d4f;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* 错误详情 Dialog */
.detail-meta {
  display: flex;
  gap: 20px;
  font-size: 13px;
  color: #666;
  margin-bottom: 10px;
}

.detail-message {
  font-size: 13px;
  color: #ff4d4f;
  margin-bottom: 10px;
  padding: 8px;
  background: #fff2f0;
  border-radius: 4px;
}

.detail-traceback {
  background: #1e1e2e;
  color: #cdd6f4;
  font-size: 12px;
  font-family: 'Fira Code', monospace;
  padding: 14px;
  border-radius: 6px;
  overflow: auto;
  max-height: 420px;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
