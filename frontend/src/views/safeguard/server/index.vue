<!-- 系统监控页面 -->
<template>
  <div class="monitor-page">
    <!-- 顶部状态栏 -->
    <div class="status-bar">
      <div class="status-left">
        <span class="host-label">
          <el-icon class="online-dot"><CircleCheckFilled /></el-icon>
          {{ stats?.hostname || '加载中...' }}
        </span>
        <span class="os-label">{{ stats?.os }}</span>
      </div>
      <div class="status-right">
        <span class="uptime-label">运行时间：{{ stats?.uptime }}</span>
        <span class="refresh-label">
          <el-icon :class="['spin-icon', { spinning: loading }]"><RefreshRight /></el-icon>
          {{ lastUpdated }}
        </span>
      </div>
    </div>

    <!-- 概览卡片行 -->
    <div class="overview-row">
      <div class="overview-card" v-for="card in overviewCards" :key="card.label">
        <div class="ov-icon" :style="{ background: card.bg }">
          <el-icon :size="22"><component :is="card.icon" /></el-icon>
        </div>
        <div class="ov-info">
          <div class="ov-value">{{ card.value }}</div>
          <div class="ov-label">{{ card.label }}</div>
        </div>
      </div>
    </div>

    <!-- 主监控区 -->
    <div class="monitor-grid">
      <!-- CPU -->
      <el-card class="metric-card" shadow="never">
        <template #header>
          <div class="card-header">
            <span class="card-title">CPU 使用率</span>
            <el-tag :type="alertType(stats?.cpu.percent)" size="small">
              {{ stats?.cpu.percent ?? '--' }}%
            </el-tag>
          </div>
        </template>
        <div class="gauge-wrap">
          <el-progress
            type="dashboard"
            :percentage="stats?.cpu.percent ?? 0"
            :color="progressColor(stats?.cpu.percent)"
            :stroke-width="12"
          >
            <template #default="{ percentage }">
              <div class="gauge-inner">
                <div class="gauge-pct">{{ percentage }}%</div>
                <div class="gauge-sub">{{ stats?.cpu.count }} 核</div>
              </div>
            </template>
          </el-progress>
        </div>
        <div class="metric-detail">
          <div class="detail-item">
            <span class="detail-label">核心数</span>
            <span class="detail-value">{{ stats?.cpu.count ?? '--' }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">频率</span>
            <span class="detail-value">{{ stats?.cpu.freq_mhz ? stats.cpu.freq_mhz + ' MHz' : '--' }}</span>
          </div>
        </div>
      </el-card>

      <!-- RAM -->
      <el-card class="metric-card" shadow="never">
        <template #header>
          <div class="card-header">
            <span class="card-title">内存使用率</span>
            <el-tag :type="alertType(stats?.ram.percent)" size="small">
              {{ stats?.ram.percent ?? '--' }}%
            </el-tag>
          </div>
        </template>
        <div class="gauge-wrap">
          <el-progress
            type="dashboard"
            :percentage="stats?.ram.percent ?? 0"
            :color="progressColor(stats?.ram.percent)"
            :stroke-width="12"
          >
            <template #default="{ percentage }">
              <div class="gauge-inner">
                <div class="gauge-pct">{{ percentage }}%</div>
                <div class="gauge-sub">{{ stats?.ram.used_gb }}G / {{ stats?.ram.total_gb }}G</div>
              </div>
            </template>
          </el-progress>
        </div>
        <div class="metric-detail">
          <div class="detail-item">
            <span class="detail-label">已用</span>
            <span class="detail-value">{{ stats?.ram.used_gb ?? '--' }} GB</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">总量</span>
            <span class="detail-value">{{ stats?.ram.total_gb ?? '--' }} GB</span>
          </div>
        </div>
      </el-card>

      <!-- SWAP -->
      <el-card class="metric-card" shadow="never">
        <template #header>
          <div class="card-header">
            <span class="card-title">SWAP 使用率</span>
            <el-tag :type="alertType(stats?.swap.percent)" size="small">
              {{ stats?.swap.percent ?? '--' }}%
            </el-tag>
          </div>
        </template>
        <div class="gauge-wrap">
          <el-progress
            type="dashboard"
            :percentage="stats?.swap.percent ?? 0"
            :color="progressColor(stats?.swap.percent)"
            :stroke-width="12"
          >
            <template #default="{ percentage }">
              <div class="gauge-inner">
                <div class="gauge-pct">{{ percentage }}%</div>
                <div class="gauge-sub">{{ stats?.swap.used_gb }}G / {{ stats?.swap.total_gb }}G</div>
              </div>
            </template>
          </el-progress>
        </div>
        <div class="metric-detail">
          <div class="detail-item">
            <span class="detail-label">已用</span>
            <span class="detail-value">{{ stats?.swap.used_gb ?? '--' }} GB</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">总量</span>
            <span class="detail-value">{{ stats?.swap.total_gb ?? '--' }} GB</span>
          </div>
        </div>
      </el-card>

      <!-- 网络 -->
      <el-card class="metric-card" shadow="never">
        <template #header>
          <div class="card-header">
            <span class="card-title">网络流量</span>
            <el-tag type="info" size="small">实时</el-tag>
          </div>
        </template>
        <div class="network-wrap">
          <div class="net-item">
            <div class="net-arrow net-down">↓</div>
            <div class="net-speed">{{ stats?.network.recv_kb_s ?? 0 }} <span>KB/s</span></div>
            <div class="net-label">下行</div>
            <div class="net-total">累计 {{ stats?.network.total_recv_gb ?? 0 }} GB</div>
          </div>
          <div class="net-divider" />
          <div class="net-item">
            <div class="net-arrow net-up">↑</div>
            <div class="net-speed">{{ stats?.network.sent_kb_s ?? 0 }} <span>KB/s</span></div>
            <div class="net-label">上行</div>
            <div class="net-total">累计 {{ stats?.network.total_sent_gb ?? 0 }} GB</div>
          </div>
        </div>
      </el-card>
    </div>

    <!-- 磁盘区域 -->
    <el-card class="disk-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span class="card-title">磁盘使用情况</span>
        </div>
      </template>
      <div class="disk-list">
        <div class="disk-item" v-for="disk in (stats?.disks ?? [])" :key="disk.mountpoint">
          <div class="disk-mount" :title="disk.mountpoint">{{ disk.mountpoint }}</div>
          <div class="disk-bar-wrap">
            <el-progress
              :percentage="disk.percent"
              :color="progressColor(disk.percent)"
              :text-inside="true"
              :stroke-width="18"
            />
          </div>
          <div class="disk-info">{{ disk.used_gb }} GB / {{ disk.total_gb }} GB</div>
        </div>
        <el-empty v-if="!stats?.disks?.length" description="暂无磁盘数据" :image-size="60" />
      </div>
    </el-card>

    <!-- 中间件服务状态 -->
    <div class="section-title">中间件服务</div>
    <div class="services-grid">
      <el-card
        v-for="svc in serviceCards"
        :key="svc.key"
        class="svc-card"
        shadow="never"
      >
        <template #header>
          <div class="card-header">
            <span class="svc-icon">{{ svc.icon }}</span>
            <span class="card-title">{{ svc.name }}</span>
            <el-tag
              :type="svc.data?.status === 'ok' ? 'success' : svc.data ? 'danger' : 'info'"
              size="small"
            >
              {{ svc.data?.status === 'ok' ? '正常' : svc.data ? '异常' : '检测中' }}
            </el-tag>
          </div>
        </template>
        <div v-if="svc.data?.status === 'error'" class="svc-error">
          {{ svc.data.error }}
        </div>
        <div v-else class="svc-rows">
          <div class="svc-row" v-for="row in svc.rows" :key="row.label">
            <span class="svc-label">{{ row.label }}</span>
            <span class="svc-value">{{ row.value ?? '--' }}</span>
          </div>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup lang="ts">
  import { ref, computed, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
  import request from '@/utils/http'
  import { RefreshRight, CircleCheckFilled, Cpu, DataBoard, Operation, Timer } from '@element-plus/icons-vue'

  defineOptions({ name: 'SafeguardServer' })

  interface SysStats {
    hostname: string
    os: string
    uptime: string
    boot_time: string
    process_count: number
    cpu: { percent: number; count: number; freq_mhz: number | null }
    ram: { total_gb: number; used_gb: number; percent: number }
    swap: { total_gb: number; used_gb: number; percent: number }
    disks: { mountpoint: string; total_gb: number; used_gb: number; percent: number }[]
    network: { recv_kb_s: number; sent_kb_s: number; total_recv_gb: number; total_sent_gb: number }
  }

  interface ServiceInfo {
    status: 'ok' | 'error'
    error?: string
    version?: string
    [key: string]: unknown
  }

  interface ServicesResult {
    timescaledb?: ServiceInfo & { hypertables?: number; db_size?: string; host?: string; database?: string }
    redis?: ServiceInfo & { used_memory?: string; connected_clients?: number; uptime_days?: number; host?: string }
    rabbitmq?: ServiceInfo & { queues?: number; consumers?: number; messages_ready?: number; host?: string; vhost?: string; erlang_version?: string }
  }

  const stats = ref<SysStats | null>(null)
  const services = ref<ServicesResult>({})
  const loading = ref(false)
  const lastUpdated = ref('--')
  let timer: number | null = null

  async function fetchStats() {
    loading.value = true
    try {
      const [sysRes, svcRes] = await Promise.all([
        request.get<SysStats>({ url: '/api/v1/monitor/sys-stats', showErrorMessage: false }),
        request.get<ServicesResult>({ url: '/api/v1/monitor/services', showErrorMessage: false }),
      ])
      stats.value = sysRes as unknown as SysStats
      services.value = svcRes as unknown as ServicesResult
      const now = new Date()
      lastUpdated.value = `${now.getHours().toString().padStart(2,'0')}:${now.getMinutes().toString().padStart(2,'0')}:${now.getSeconds().toString().padStart(2,'0')} 更新`
    } catch {
      lastUpdated.value = '获取失败'
    } finally {
      loading.value = false
    }
  }

  const overviewCards = computed(() => [
    { label: '进程数', value: stats.value?.process_count ?? '--', icon: Operation, bg: 'linear-gradient(135deg,#4880ff22,#4880ff11)' },
    { label: '启动时间', value: stats.value?.boot_time?.slice(0,10) ?? '--', icon: Timer, bg: 'linear-gradient(135deg,#13c2c222,#13c2c211)' },
    { label: 'CPU 核心', value: stats.value ? `${stats.value.cpu.count} 核` : '--', icon: Cpu, bg: 'linear-gradient(135deg,#fa8c1622,#fa8c1611)' },
    { label: '内存总量', value: stats.value ? `${stats.value.ram.total_gb} GB` : '--', icon: DataBoard, bg: 'linear-gradient(135deg,#52c41a22,#52c41a11)' },
  ])

  const serviceCards = computed(() => [
    {
      key: 'timescaledb',
      name: 'TimescaleDB',
      icon: '🐘',
      data: services.value.timescaledb,
      rows: [
        { label: '地址', value: services.value.timescaledb?.host },
        { label: '数据库', value: services.value.timescaledb?.database },
        { label: '超表数量', value: services.value.timescaledb?.hypertables },
        { label: '数据库大小', value: services.value.timescaledb?.db_size },
        { label: '版本', value: services.value.timescaledb?.version },
      ]
    },
    {
      key: 'redis',
      name: 'Redis',
      icon: '⚡',
      data: services.value.redis,
      rows: [
        { label: '地址', value: services.value.redis?.host },
        { label: '版本', value: services.value.redis?.version },
        { label: '已用内存', value: services.value.redis?.used_memory },
        { label: '连接数', value: services.value.redis?.connected_clients },
        { label: '运行天数', value: services.value.redis?.uptime_days != null ? `${services.value.redis.uptime_days} 天` : undefined },
      ]
    },
    {
      key: 'rabbitmq',
      name: 'RabbitMQ',
      icon: '🐇',
      data: services.value.rabbitmq,
      rows: [
        { label: '地址', value: services.value.rabbitmq?.host },
        { label: 'VHost', value: services.value.rabbitmq?.vhost },
        { label: '版本', value: services.value.rabbitmq?.version },
        { label: '队列数', value: services.value.rabbitmq?.queues },
        { label: '消费者数', value: services.value.rabbitmq?.consumers },
        { label: '待处理消息', value: services.value.rabbitmq?.messages_ready },
      ]
    },
  ])

  function progressColor(pct?: number | null) {
    if (pct == null) return '#4880ff'
    if (pct >= 90) return '#ff4d4f'
    if (pct >= 70) return '#fa8c16'
    return '#52c41a'
  }

  function alertType(pct?: number | null): 'success' | 'warning' | 'danger' | undefined {
    if (pct == null) return undefined
    if (pct >= 90) return 'danger'
    if (pct >= 70) return 'warning'
    return 'success'
  }

  function startPolling() {
    if (timer !== null) return
    fetchStats()
    timer = window.setInterval(fetchStats, 5000)
  }

  function stopPolling() {
    if (timer !== null) {
      window.clearInterval(timer)
      timer = null
    }
  }

  onMounted(startPolling)
  onActivated(startPolling)
  onDeactivated(stopPolling)
  onUnmounted(stopPolling)
</script>

<style scoped>
.monitor-page {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.status-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 16px;
  background: linear-gradient(135deg, #f0f5ff, #e6f4ff);
  border-radius: 8px;
  border: 1px solid #d6e8ff;
}

.status-left, .status-right {
  display: flex;
  align-items: center;
  gap: 16px;
}

.host-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  font-size: 15px;
  color: #2c4ecf;
}

.online-dot {
  color: #52c41a;
}

.os-label {
  font-size: 13px;
  color: #666;
}

.uptime-label, .refresh-label {
  font-size: 12px;
  color: #888;
  display: flex;
  align-items: center;
  gap: 4px;
}

.spin-icon { transition: transform 0.3s; }
.spinning { animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

/* 概览卡片 */
.overview-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.overview-card {
  background: #fff;
  border: 1px solid #f0f0f0;
  border-radius: 8px;
  padding: 16px;
  display: flex;
  align-items: center;
  gap: 14px;
}

.ov-icon {
  width: 48px;
  height: 48px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.ov-value {
  font-size: 20px;
  font-weight: 700;
  color: #1a1a2e;
  line-height: 1.2;
}

.ov-label {
  font-size: 12px;
  color: #999;
  margin-top: 2px;
}

/* 主监控网格 */
.monitor-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
}

.metric-card :deep(.el-card__header) {
  padding: 12px 16px;
  background: #fafbff;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-title {
  font-size: 14px;
  font-weight: 600;
  color: #333;
}

.gauge-wrap {
  display: flex;
  justify-content: center;
  padding: 16px 0 8px;
}

.gauge-inner {
  text-align: center;
}

.gauge-pct {
  font-size: 20px;
  font-weight: 700;
  color: #1a1a2e;
}

.gauge-sub {
  font-size: 11px;
  color: #999;
  margin-top: 2px;
}

.metric-detail {
  display: flex;
  justify-content: space-around;
  padding: 8px 0 4px;
  border-top: 1px solid #f5f5f5;
  margin-top: 8px;
}

.detail-item {
  text-align: center;
}

.detail-label {
  font-size: 11px;
  color: #aaa;
  display: block;
}

.detail-value {
  font-size: 13px;
  font-weight: 600;
  color: #333;
}

/* 网络卡片 */
.network-wrap {
  display: flex;
  align-items: center;
  justify-content: space-around;
  padding: 24px 8px;
}

.net-item {
  text-align: center;
  flex: 1;
}

.net-arrow {
  font-size: 28px;
  font-weight: 700;
  line-height: 1;
}

.net-down { color: #4880ff; }
.net-up   { color: #52c41a; }

.net-speed {
  font-size: 22px;
  font-weight: 700;
  color: #1a1a2e;
  margin: 6px 0 2px;
}

.net-speed span {
  font-size: 12px;
  font-weight: 400;
  color: #999;
}

.net-label {
  font-size: 12px;
  color: #aaa;
}

.net-total {
  font-size: 11px;
  color: #bbb;
  margin-top: 4px;
}

.net-divider {
  width: 1px;
  height: 60px;
  background: #f0f0f0;
  flex-shrink: 0;
}

/* 磁盘卡片 */
.disk-card :deep(.el-card__header) {
  padding: 12px 16px;
  background: #fafbff;
}

.disk-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 4px 0;
}

.disk-item {
  display: grid;
  grid-template-columns: minmax(140px, 210px) 1fr 140px;
  align-items: center;
  gap: 16px;
}

.disk-mount {
  font-size: 13px;
  font-weight: 600;
  color: #555;
  font-family: monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.disk-bar-wrap {
  min-width: 0;
}

.disk-info {
  font-size: 12px;
  color: #999;
  text-align: right;
}

.section-title {
  font-size: 14px;
  font-weight: 600;
  color: #333;
  padding: 4px 0 0 2px;
  border-left: 3px solid #4880ff;
  padding-left: 10px;
}

.services-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 14px;
}

.svc-card :deep(.el-card__header) {
  padding: 12px 16px;
  background: #fafbff;
}

.svc-icon {
  font-size: 18px;
  margin-right: 6px;
}

.svc-rows {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 4px 0;
}

.svc-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 13px;
}

.svc-label {
  color: #999;
}

.svc-value {
  color: #333;
  font-weight: 500;
  font-family: monospace;
}

.svc-error {
  font-size: 12px;
  color: #ff4d4f;
  padding: 8px 0;
  word-break: break-all;
}
</style>
