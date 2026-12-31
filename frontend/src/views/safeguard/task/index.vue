<template>
  <div class="page-container">
    <!-- 搜索栏 -->
    <el-card class="search-card" shadow="never">
      <el-form :model="searchForm" inline>
        <el-form-item label="任务名称">
          <el-input
            v-model="searchForm.name"
            placeholder="请输入任务名称"
            clearable
            style="width: 220px"
          />
        </el-form-item>
        <el-form-item label="任务类型">
          <el-select v-model="searchForm.type" placeholder="请选择" clearable style="width: 160px">
            <el-option label="HTTP/HTTPS" value="HTTP" />
            <el-option label="系统任务" value="SYSTEM" />
            <el-option label="RPC任务" value="RPC" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="searchForm.status" placeholder="请选择" clearable style="width: 140px">
            <el-option label="运行中" value="running" />
            <el-option label="已暂停" value="paused" />
            <el-option label="已禁用" value="disabled" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button @click="handleReset">重置</el-button>
          <el-button type="primary" :icon="Search" @click="handleSearch" class="btn-primary">查询</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 表格区域 -->
    <el-card class="table-card" shadow="never">
      <div class="table-toolbar">
        <el-button type="primary" :icon="Plus" @click="openDialog()" class="btn-primary">新增</el-button>
      </div>

      <el-table :data="pagedData" stripe border style="width: 100%" class="task-table">
        <el-table-column type="index" label="编号" width="70" align="center" />
        <el-table-column prop="name" label="任务名称" min-width="100" show-overflow-tooltip />
        <el-table-column label="任务类型" width="160" align="center">
          <template #default="{ row }">
            <el-tag :color="getTypeColor(row.type).bg" :style="{ color: getTypeColor(row.type).text, border: 'none' }" size="small">
              {{ row.typeLabel }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="cron" label="定时规则" width="160" />
        <el-table-column prop="target" label="调用目标" min-width="200" show-overflow-tooltip />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)" size="small">{{ getStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="lastRun" label="最新日期" width="180" sortable />
        <el-table-column label="操作" width="180" align="center" fixed="right">
          <template #default="{ row }">
            <div class="action-btns">
              <el-tooltip content="执行" placement="top">
                <el-button :icon="CaretRight" circle size="small" class="btn-run" @click="handleRun(row)" />
              </el-tooltip>
              <el-tooltip content="日志" placement="top">
                <el-button :icon="Document" circle size="small" class="btn-log" @click="openLogDrawer(row)" />
              </el-tooltip>
              <el-tooltip content="编辑" placement="top">
                <el-button :icon="Edit" circle size="small" class="btn-edit" @click="openDialog(row)" />
              </el-tooltip>
              <el-tooltip content="删除" placement="top">
                <el-button :icon="Delete" circle size="small" class="btn-delete" @click="handleDelete(row)" />
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrap">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.pageSize"
          :page-sizes="[10, 20, 50]"
          :total="filteredData.length"
          layout="total, prev, pager, next, sizes, jumper"
          background
        />
      </div>
    </el-card>

    <!-- 日志抽屉 -->
    <el-drawer
      v-model="logDrawerVisible"
      title="任务执行日志"
      direction="rtl"
      size="60%"
      destroy-on-close
    >
      <div class="log-drawer-body">
        <!-- 筛选栏 -->
        <div class="log-filter">
          <el-date-picker
            v-model="logFilter.startTime"
            type="datetime"
            placeholder="开始时间"
            format="YYYY-MM-DD HH:mm:ss"
            value-format="YYYY-MM-DD HH:mm:ss"
            style="width: 200px"
          />
          <span class="log-filter-sep">至</span>
          <el-date-picker
            v-model="logFilter.endTime"
            type="datetime"
            placeholder="结束时间"
            format="YYYY-MM-DD HH:mm:ss"
            value-format="YYYY-MM-DD HH:mm:ss"
            style="width: 200px"
          />
          <div class="log-filter-actions">
            <el-button @click="resetLogFilter">重置</el-button>
            <el-button type="primary" :icon="Search" class="btn-primary" @click="filterLogs">查询</el-button>
          </div>
        </div>

        <!-- 批量删除 -->
        <div class="log-batch-bar">
          <el-button
            size="small"
            :icon="Delete"
            disabled
            @click="handleDeleteLogs"
          >删除</el-button>
        </div>

        <!-- 日志表格 -->
        <el-table
          :data="logList"
          v-loading="logLoading"
          stripe
          border
          style="width: 100%"
          row-key="id"
          class="log-table"
        >
          <el-table-column prop="started_at" label="开始时间" width="170" />
          <el-table-column prop="finished_at" label="结束时间" width="170">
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
          <el-table-column label="执行状态" width="90" align="center">
            <template #default="{ row }">
              <el-tag :type="row.status === 'success' ? 'success' : row.status === 'running' ? 'warning' : 'danger'" size="small">
                {{ row.status === 'success' ? '成功' : row.status === 'running' ? '执行中' : '失败' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="错误摘要" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.message" class="log-error-msg">{{ row.message }}</span>
              <span v-else class="log-params">—</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="60" align="center">
            <template #default="{ row }">
              <el-button v-if="row.status === 'failed' && row.message" link size="small" @click="openErrDetail(row)">详情</el-button>
            </template>
          </el-table-column>
        </el-table>

        <!-- 日志分页 -->
        <div class="pagination-wrap">
          <el-pagination
            v-model:current-page="logPagination.page"
            v-model:page-size="logPagination.pageSize"
            :page-sizes="[10, 20, 50]"
            :total="logTotal"
            layout="total, sizes, prev, pager, next, jumper"
            background
            @change="loadLogs"
          />
        </div>
      </div>
    </el-drawer>

    <!-- 新增/编辑对话框 -->
    <el-dialog
      v-model="dialogVisible"
      :title="isEdit ? '编辑定时任务' : '新增定时任务'"
      width="560px"
      destroy-on-close
    >
      <el-form :model="form" :rules="rules" ref="formRef" label-width="90px">
        <el-form-item label="任务名称" prop="name">
          <el-input v-model="form.name" placeholder="请输入任务名称" />
        </el-form-item>
        <el-form-item label="任务类型" prop="type">
          <el-select v-model="form.type" placeholder="请选择任务类型" style="width: 100%">
            <el-option label="HTTP/HTTPS GET" value="HTTP_GET" />
            <el-option label="HTTP/HTTPS POST" value="HTTP_POST" />
            <el-option label="系统任务" value="SYSTEM" />
            <el-option label="RPC任务" value="RPC" />
          </el-select>
        </el-form-item>
        <el-form-item label="定时规则" prop="cron">
          <div class="cron-builder">
            <el-select v-model="cronBuilder.freq" style="width: 110px" @change="onFreqChange">
              <el-option label="每天"   value="day" />
              <el-option label="每小时" value="hour" />
              <el-option label="N小时" value="nHour" />
              <el-option label="N分钟" value="nMin" />
              <el-option label="N秒"   value="nSec" />
              <el-option label="每周"   value="week" />
              <el-option label="每月"   value="month" />
              <el-option label="每年"   value="year" />
            </el-select>

            <!-- 每天: hour时 min分 -->
            <template v-if="cronBuilder.freq === 'day'">
              <el-input-number v-model="cronBuilder.hour" :min="0" :max="23" controls-position="right" style="width: 90px" @change="buildCron" />
              <span class="cron-unit">时</span>
              <el-input-number v-model="cronBuilder.minute" :min="0" :max="59" controls-position="right" style="width: 90px" @change="buildCron" />
              <span class="cron-unit">分</span>
            </template>

            <!-- 每小时 -->
            <template v-else-if="cronBuilder.freq === 'hour'">
              <el-input-number v-model="cronBuilder.minute" :min="0" :max="59" controls-position="right" style="width: 90px" @change="buildCron" />
              <span class="cron-unit">分</span>
            </template>

            <!-- N小时 -->
            <template v-else-if="cronBuilder.freq === 'nHour'">
              <span class="cron-unit">每</span>
              <el-input-number v-model="cronBuilder.n" :min="1" :max="23" controls-position="right" style="width: 90px" @change="buildCron" />
              <span class="cron-unit">小时</span>
            </template>

            <!-- N分钟 -->
            <template v-else-if="cronBuilder.freq === 'nMin'">
              <span class="cron-unit">每</span>
              <el-input-number v-model="cronBuilder.n" :min="1" :max="59" controls-position="right" style="width: 90px" @change="buildCron" />
              <span class="cron-unit">分钟</span>
            </template>

            <!-- N秒 -->
            <template v-else-if="cronBuilder.freq === 'nSec'">
              <span class="cron-unit">每</span>
              <el-input-number v-model="cronBuilder.n" :min="1" :max="59" controls-position="right" style="width: 90px" @change="buildCron" />
              <span class="cron-unit">秒</span>
            </template>

            <!-- 每周 -->
            <template v-else-if="cronBuilder.freq === 'week'">
              <el-select v-model="cronBuilder.weekDay" style="width: 100px" @change="buildCron">
                <el-option label="周一" :value="1" /><el-option label="周二" :value="2" />
                <el-option label="周三" :value="3" /><el-option label="周四" :value="4" />
                <el-option label="周五" :value="5" /><el-option label="周六" :value="6" />
                <el-option label="周日" :value="0" />
              </el-select>
              <el-input-number v-model="cronBuilder.hour" :min="0" :max="23" controls-position="right" style="width: 80px" @change="buildCron" />
              <span class="cron-unit">时</span>
              <el-input-number v-model="cronBuilder.minute" :min="0" :max="59" controls-position="right" style="width: 80px" @change="buildCron" />
              <span class="cron-unit">分</span>
            </template>

            <!-- 每月 -->
            <template v-else-if="cronBuilder.freq === 'month'">
              <el-input-number v-model="cronBuilder.day" :min="1" :max="31" controls-position="right" style="width: 80px" @change="buildCron" />
              <span class="cron-unit">号</span>
              <el-input-number v-model="cronBuilder.hour" :min="0" :max="23" controls-position="right" style="width: 80px" @change="buildCron" />
              <span class="cron-unit">时</span>
              <el-input-number v-model="cronBuilder.minute" :min="0" :max="59" controls-position="right" style="width: 80px" @change="buildCron" />
              <span class="cron-unit">分</span>
            </template>

            <!-- 每年 -->
            <template v-else-if="cronBuilder.freq === 'year'">
              <el-input-number v-model="cronBuilder.month" :min="1" :max="12" controls-position="right" style="width: 75px" @change="buildCron" />
              <span class="cron-unit">月</span>
              <el-input-number v-model="cronBuilder.day" :min="1" :max="31" controls-position="right" style="width: 75px" @change="buildCron" />
              <span class="cron-unit">号</span>
              <el-input-number v-model="cronBuilder.hour" :min="0" :max="23" controls-position="right" style="width: 75px" @change="buildCron" />
              <span class="cron-unit">时</span>
              <el-input-number v-model="cronBuilder.minute" :min="0" :max="59" controls-position="right" style="width: 75px" @change="buildCron" />
              <span class="cron-unit">分</span>
            </template>
          </div>
          <div class="cron-preview">{{ form.cron || 'Cron 表达式预览' }}</div>
        </el-form-item>
        <el-form-item label="调用目标" prop="target">
          <el-input v-model="form.target" placeholder="URL 或系统函数路径" />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.status">
            <el-radio value="running">启用</el-radio>
            <el-radio value="paused">暂停</el-radio>
            <el-radio value="disabled">禁用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" placeholder="请输入备注" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取 消</el-button>
        <el-button type="primary" @click="handleSubmit" class="btn-primary">确 定</el-button>
      </template>
    </el-dialog>
  <!-- 错误详情 Dialog -->
  <el-dialog v-model="errDetailVisible" title="错误详情" width="680px" destroy-on-close>
    <div class="err-detail-meta">
      <span>任务：{{ errDetailRow?.task_name }}</span>
      <span>开始：{{ errDetailRow?.started_at }}</span>
      <span>重试次数：{{ errDetailRow?.retry_count }}</span>
    </div>
    <div class="err-detail-message" v-if="errDetailRow?.message">
      <strong>错误摘要：</strong>{{ errDetailRow.message }}
    </div>
    <pre class="err-detail-traceback">{{ errDetailRow?.error_detail ?? '无 traceback 记录，请查看 Celery 日志' }}</pre>
  </el-dialog>
  </div>
</template>

<script setup lang="ts">
  import { ref, reactive, computed, onMounted, onUnmounted } from 'vue'
  import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
  import {
    Search, Plus, Edit, Delete,
    CaretRight, Document
  } from '@element-plus/icons-vue'
  import {
    fetchTaskSummary, fetchSyncLogs, triggerTask, fetchTaskStatus, fetchSyncLogDetail,
    type SyncLogItem, type SyncLogDetail, type TaskSummary,
  } from '@/api/data'

  defineOptions({ name: 'SafeguardTask' })

  interface TaskItem {
    id: number
    name: string
    type: string
    typeLabel: string
    cron: string
    target: string
    status: 'running' | 'paused' | 'disabled'
    lastRun: string
    remark: string
  }

  type TaskMeta = Omit<TaskItem, 'lastRun'>

  const TASK_META_MAP: Record<string, TaskMeta> = {
    stock_basic: {
      id: 1, name: '同步股票基础数据', type: 'SYSTEM', typeLabel: '系统任务',
      cron: '0 0 8 * * 1', target: 'app.tasks.sync_tasks.task_sync_stock_basic',
      status: 'running', remark: '每周一早8点',
    },
    daily: {
      id: 2, name: '同步日线行情', type: 'SYSTEM', typeLabel: '系统任务',
      cron: '0 0 17 * * 1-5', target: 'app.tasks.sync_tasks.task_sync_daily_all',
      status: 'running', remark: '工作日收盘后',
    },
    daily_basic: {
      id: 3, name: '同步每日指标', type: 'SYSTEM', typeLabel: '系统任务',
      cron: '0 15 17 * * 1-5', target: 'app.tasks.sync_tasks.task_sync_daily_basic',
      status: 'running', remark: 'PE/PB/市值',
    },
    indicators: {
      id: 4, name: '计算技术指标', type: 'SYSTEM', typeLabel: '系统任务',
      cron: '0 30 17 * * 1-5', target: 'app.tasks.sync_tasks.task_compute_indicators_batch',
      status: 'running', remark: 'MACD/RSI/KDJ等',
    },
    financial: {
      id: 5, name: '同步财务报表', type: 'SYSTEM', typeLabel: '系统任务',
      cron: '0 0 8 1 1,4,7,10 *', target: 'app.tasks.sync_tasks.task_sync_financial_reports',
      status: 'paused', remark: '季报/年报',
    },
    index_daily: {
      id: 6, name: '同步指数日线', type: 'SYSTEM', typeLabel: '系统任务',
      cron: '0 10 17 * * 1-5', target: 'app.tasks.sync_tasks.task_sync_index_daily',
      status: 'running', remark: '收盘后指数行情',
    },
  }

  const EXTRA_TASKS: TaskItem[] = [
    {
      id: 7, name: '健康检查接口', type: 'HTTP_GET', typeLabel: 'HTTP/HTTPS GET',
      cron: '0 */5 * * * *', target: 'https://taianquant.top/api/health',
      status: 'disabled', lastRun: '—', remark: '每5分钟探活'
    },
  ]

  const tableData = ref<TaskItem[]>([
    ...Object.values(TASK_META_MAP).map(meta => ({ ...meta, lastRun: '—' })),
    ...EXTRA_TASKS,
  ])

  const searchForm = reactive({ name: '', type: '', status: '' })
  const filteredData = computed(() => {
    return tableData.value.filter(row => {
      const nameOk = !searchForm.name || row.name.includes(searchForm.name)
      const typeOk = !searchForm.type || row.type.startsWith(searchForm.type)
      const statusOk = !searchForm.status || row.status === searchForm.status
      return nameOk && typeOk && statusOk
    })
  })

  const pagination = reactive({ page: 1, pageSize: 10 })
  const pagedData = computed(() => {
    const start = (pagination.page - 1) * pagination.pageSize
    return filteredData.value.slice(start, start + pagination.pageSize)
  })

  function handleSearch() { pagination.page = 1 }
  function handleReset() {
    searchForm.name = ''
    searchForm.type = ''
    searchForm.status = ''
    pagination.page = 1
  }

  function getStatusType(status: string) {
    return { running: 'success', paused: 'warning', disabled: 'danger' }[status] as any
  }
  function getStatusLabel(status: string) {
    return { running: '运行中', paused: '已暂停', disabled: '已禁用' }[status] ?? status
  }
  function getTypeColor(type: string) {
    if (type.startsWith('HTTP_GET'))  return { bg: '#e6f4ff', text: '#1890ff' }
    if (type.startsWith('HTTP_POST')) return { bg: '#fff0e6', text: '#fa8c16' }
    if (type === 'SYSTEM') return { bg: '#f0f5ff', text: '#4880ff' }
    return { bg: '#f0f0f0', text: '#555' }
  }

  // ── target → task_key / db task_name 映射 ───────────────────
  const TARGET_KEY_MAP: Record<string, string> = {
    'app.tasks.sync_tasks.task_sync_stock_basic':         'stock_basic',
    'app.tasks.sync_tasks.task_sync_daily_all':           'daily',
    'app.tasks.sync_tasks.task_sync_daily_basic':         'daily_basic',
    'app.tasks.sync_tasks.task_compute_indicators_batch': 'indicators',
    'app.tasks.sync_tasks.task_sync_financial_reports':   'financial',
    'app.tasks.sync_tasks.task_sync_index_daily':         'index_daily',
  }
  const TARGET_DBNAME_MAP: Record<string, string> = {
    'app.tasks.sync_tasks.task_sync_stock_basic':         'sync_stock_basic',
    'app.tasks.sync_tasks.task_sync_daily_all':           'sync_daily_all',
    'app.tasks.sync_tasks.task_sync_daily_basic':         'sync_daily_basic',
    'app.tasks.sync_tasks.task_compute_indicators_batch': 'compute_indicators_batch',
    'app.tasks.sync_tasks.task_sync_financial_reports':   'sync_financial_reports',
    'app.tasks.sync_tasks.task_sync_index_daily':         'sync_index_daily',
  }

  // ── 最新执行时间（从后端汇总接口拉取） ──────────────────────────
  async function loadTaskSummary() {
    try {
      const rows = (await fetchTaskSummary()) as unknown as TaskSummary[]
      const hydrated: TaskItem[] = rows.map((item, idx) => {
        const meta = TASK_META_MAP[item.task_key]
        const type = meta?.type ?? 'SYSTEM'
        return {
          id: meta?.id ?? idx + 1,
          name: meta?.name ?? item.label ?? item.task_key,
          type,
          typeLabel: meta?.typeLabel ?? (type === 'SYSTEM' ? '系统任务' : type),
          cron: meta?.cron ?? '—',
          target: meta?.target ?? item.task_name,
          status: meta?.status ?? 'running',
          remark: meta?.remark ?? '',
          lastRun: item.last_finished_at || item.last_started_at || '—',
        }
      })
      tableData.value = [...hydrated, ...EXTRA_TASKS]
    } catch (e) {
      console.warn('loadTaskSummary failed', e)
    }
  }

  onMounted(() => { loadTaskSummary() })

  // ── 执行按钮 ─────────────────────────────────────────────────
  const runningTasks = reactive<Record<number, string>>({})  // taskId → celery task_id
  const pollingTimers = reactive<Record<number, number>>({})

  async function handleRun(row: TaskItem) {
    const taskKey = TARGET_KEY_MAP[row.target]
    if (!taskKey) {
      ElMessage.warning('该任务不支持手动触发（HTTP类型任务）')
      return
    }
    try {
      const res = (await triggerTask(taskKey)) as unknown as { task_id: string }
      runningTasks[row.id] = res.task_id
      ElMessage.success(`任务「${row.name}」已触发`)
      startRunPolling(row, res.task_id)
    } catch {
      ElMessage.error('触发失败，请确认 Celery worker 已启动')
    }
  }

  function startRunPolling(row: TaskItem, celeryId: string) {
    if (pollingTimers[row.id]) clearInterval(pollingTimers[row.id])
    pollingTimers[row.id] = window.setInterval(async () => {
      try {
        const s = (await fetchTaskStatus(celeryId)) as unknown as { state: string }
        if (s.state === 'SUCCESS' || s.state === 'FAILURE') {
          clearInterval(pollingTimers[row.id])
          delete pollingTimers[row.id]
          delete runningTasks[row.id]
          if (s.state === 'SUCCESS') ElMessage.success(`「${row.name}」执行完成`)
          else ElMessage.error(`「${row.name}」执行失败，请查看日志`)
          loadTaskSummary()
        }
      } catch { /* ignore */ }
    }, 2000)
  }

  onUnmounted(() => { Object.values(pollingTimers).forEach(clearInterval) })

  // ── 日志抽屉 ─────────────────────────────────────────────────
  const logDrawerVisible = ref(false)
  const currentLogTask = ref<TaskItem | null>(null)
  const logList = ref<SyncLogItem[]>([])
  const logLoading = ref(false)
  const logTotal = ref(0)
  const logFilter = reactive({ startTime: '', endTime: '' })
  const logPagination = reactive({ page: 1, pageSize: 10 })

  function openLogDrawer(row: TaskItem) {
    currentLogTask.value = row
    logFilter.startTime = ''
    logFilter.endTime = ''
    logPagination.page = 1
    logDrawerVisible.value = true
    loadLogs()
  }

  async function loadLogs() {
    if (!currentLogTask.value) return
    const dbName = TARGET_DBNAME_MAP[currentLogTask.value.target]
    if (!dbName) { logList.value = []; logTotal.value = 0; return }
    logLoading.value = true
    try {
      const params: Record<string, unknown> = {
        task_name: dbName,
        page: logPagination.page,
        page_size: logPagination.pageSize,
      }
      if (logFilter.startTime) params.start_date = logFilter.startTime.slice(0, 10)
      if (logFilter.endTime)   params.end_date   = logFilter.endTime.slice(0, 10)
      const res = (await fetchSyncLogs(params as Parameters<typeof fetchSyncLogs>[0])) as unknown as {
        total: number; items: SyncLogItem[]
      }
      logTotal.value = res.total
      logList.value = res.items
    } finally {
      logLoading.value = false
    }
  }

  function filterLogs() { logPagination.page = 1; loadLogs() }
  function resetLogFilter() {
    logFilter.startTime = ''
    logFilter.endTime = ''
    logPagination.page = 1
    loadLogs()
  }
  function handleDeleteLogs() {
    ElMessage.info('日志由系统自动管理，暂不支持手动删除')
  }

  function formatDuration(s: number): string {
    if (s < 60) return `${s}s`
    if (s < 3600) return `${Math.floor(s / 60)}m${s % 60}s`
    return `${Math.floor(s / 3600)}h${Math.floor((s % 3600) / 60)}m`
  }

  // ── 错误详情 Dialog ───────────────────────────────────────────
  const errDetailVisible = ref(false)
  const errDetailRow = ref<SyncLogDetail | null>(null)

  async function openErrDetail(row: SyncLogItem) {
    const res = (await fetchSyncLogDetail(row.id)) as unknown as SyncLogDetail
    errDetailRow.value = res
    errDetailVisible.value = true
  }
  function handleDelete(row: TaskItem) {
    ElMessageBox.confirm(`确认删除任务「${row.name}」？`, '提示', {
      type: 'warning',
      confirmButtonText: '确认删除',
      confirmButtonClass: 'btn-primary',
    }).then(() => {
      tableData.value = tableData.value.filter(t => t.id !== row.id)
      ElMessage.success('已删除')
    }).catch(() => {})
  }

  const dialogVisible = ref(false)
  const isEdit = ref(false)
  const formRef = ref<FormInstance>()
  const form = reactive({
    id: 0, name: '', type: 'SYSTEM', cron: '', target: '', status: 'running' as const, remark: ''
  })
  const rules: FormRules = {
    name: [{ required: true, message: '请输入任务名称', trigger: 'blur' }],
    type: [{ required: true, message: '请选择任务类型', trigger: 'change' }],
    cron: [{ required: true, message: '请设置定时规则', trigger: 'change' }],
    target: [{ required: true, message: '请输入调用目标', trigger: 'blur' }],
  }

  // Cron 可视化构建器
  const cronBuilder = reactive({
    freq: 'day', hour: 8, minute: 0, n: 1, weekDay: 1, day: 1, month: 1
  })

  function buildCron() {
    const { freq, hour, minute, n, weekDay, day, month } = cronBuilder
    const exprs: Record<string, string> = {
      day:   `0 ${minute} ${hour} * * *`,
      hour:  `0 ${minute} * * * *`,
      nHour: `0 0 */${n} * * *`,
      nMin:  `0 */${n} * * * *`,
      nSec:  `*/${n} * * * * *`,
      week:  `0 ${minute} ${hour} * * ${weekDay}`,
      month: `0 ${minute} ${hour} ${day} * *`,
      year:  `0 ${minute} ${hour} ${day} ${month} *`,
    }
    form.cron = exprs[freq] ?? ''
  }

  function onFreqChange() {
    buildCron()
  }

  function openDialog(row?: TaskItem) {
    isEdit.value = !!row
    if (row) {
      Object.assign(form, row)
    } else {
      Object.assign(form, { id: 0, name: '', type: 'SYSTEM', cron: '', target: '', status: 'running', remark: '' })
      cronBuilder.freq = 'day'
      cronBuilder.hour = 8
      cronBuilder.minute = 0
      cronBuilder.n = 1
      buildCron()
    }
    dialogVisible.value = true
  }

  function handleSubmit() {
    formRef.value?.validate(valid => {
      if (!valid) return
      const typeMap: Record<string, string> = {
        HTTP_GET: 'HTTP/HTTPS GET', HTTP_POST: 'HTTP/HTTPS POST', SYSTEM: '系统任务', RPC: 'RPC任务'
      }
      if (isEdit.value) {
        const idx = tableData.value.findIndex(t => t.id === form.id)
        if (idx !== -1) tableData.value[idx] = { ...tableData.value[idx], ...form, typeLabel: typeMap[form.type] ?? form.type }
        ElMessage.success('修改成功')
      } else {
        tableData.value.unshift({
          ...form,
          id: Date.now(),
          typeLabel: typeMap[form.type] ?? form.type,
          lastRun: '—',
        } as TaskItem)
        ElMessage.success('新增成功')
      }
      dialogVisible.value = false
    })
  }
</script>

<style scoped>
.page-container {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.search-card :deep(.el-card__body) {
  padding: 16px 20px 0;
}

.table-card :deep(.el-card__body) {
  padding: 16px 20px;
}

.table-toolbar {
  margin-bottom: 12px;
}

.btn-primary {
  background: linear-gradient(135deg, #4880ff, #2c4ecf);
  border: none;
}
.btn-primary:hover {
  background: linear-gradient(135deg, #6a9aff, #4069e0);
  border: none;
}

.task-table :deep(.el-table__header-wrapper th) {
  background-color: #f5f7fe;
  color: #3a3a5c;
  font-weight: 600;
}

.action-btns {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.btn-run {
  color: #4880ff;
  border-color: #4880ff;
}
.btn-log {
  color: #fa8c16;
  border-color: #fa8c16;
}
.btn-edit {
  color: #13c2c2;
  border-color: #13c2c2;
}
.btn-delete {
  color: #ff4d4f;
  border-color: #ff4d4f;
}

.pagination-wrap {
  margin-top: 16px;
  padding: 12px 0 4px;
  display: flex;
  justify-content: flex-end;
}

.pagination-wrap :deep(.el-pagination.is-background .el-pager li.is-active) {
  background: linear-gradient(135deg, #4880ff, #2c4ecf);
}

.log-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  height: 100%;
  padding: 0 4px;
}

.log-filter {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.log-filter-sep {
  color: #999;
  font-size: 13px;
}

.log-filter-actions {
  margin-left: auto;
  display: flex;
  gap: 8px;
}

.log-batch-bar {
  display: flex;
  align-items: center;
}

.log-table :deep(.el-table__header-wrapper th) {
  background-color: #f5f7fe;
  color: #3a3a5c;
  font-weight: 600;
}

.log-params {
  color: #999;
  font-size: 12px;
}

.log-error-msg {
  font-size: 12px;
  color: #ff4d4f;
}

.err-detail-meta {
  display: flex;
  gap: 20px;
  font-size: 13px;
  color: #666;
  margin-bottom: 10px;
}

.err-detail-message {
  font-size: 13px;
  color: #ff4d4f;
  margin-bottom: 10px;
  padding: 8px;
  background: #fff2f0;
  border-radius: 4px;
}

.err-detail-traceback {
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

.cron-builder {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  width: 100%;
}

.cron-unit {
  font-size: 13px;
  color: #606266;
  white-space: nowrap;
}

.cron-preview {
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
  font-family: monospace;
  background: #f5f7fa;
  border-radius: 4px;
  padding: 4px 10px;
  width: 100%;
  box-sizing: border-box;
}
</style>
