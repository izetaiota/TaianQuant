<template>
  <div class="notify-tab">
    <el-form label-width="130px" class="notify-form" v-loading="loading">
      <el-divider content-position="left">飞书机器人</el-divider>
      <el-form-item label="Webhook 地址">
        <el-input v-model="form.feishu.webhook" placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/…" />
      </el-form-item>
      <el-form-item label="加签密钥">
        <el-input
          v-model="form.feishu.secret"
          type="password"
          show-password
          :placeholder="config?.feishu.secret_set ? '已设置，不修改请留空' : '机器人开启加签时填写'"
        />
      </el-form-item>
      <el-divider content-position="left">钉钉机器人</el-divider>
      <el-form-item label="Webhook 地址">
        <el-input v-model="form.dingtalk.webhook" placeholder="https://oapi.dingtalk.com/robot/send?access_token=…" />
      </el-form-item>
      <el-form-item label="加签密钥">
        <el-input
          v-model="form.dingtalk.secret"
          type="password"
          show-password
          :placeholder="config?.dingtalk.secret_set ? '已设置，不修改请留空' : '机器人开启加签时填写，以 SEC 开头'"
        />
      </el-form-item>
      <el-divider content-position="left">推送哪些事件</el-divider>
      <el-form-item v-for="(label, key) in config?.event_labels ?? {}" :key="key" :label="label">
        <el-switch v-model="form.events[key]" />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
        <el-button @click="sendTest">发送测试消息</el-button>
      </el-form-item>
    </el-form>

    <el-divider content-position="left">通知记录</el-divider>
    <el-table :data="logs" border size="small" max-height="300">
      <el-table-column label="时间" width="170">
        <template #default="{ row }">{{ row.created_at.replace('T', ' ').slice(0, 19) }}</template>
      </el-table-column>
      <el-table-column prop="event_label" label="事件" width="120" />
      <el-table-column label="渠道" width="70">
        <template #default="{ row }">{{ (CHANNEL_LABELS[row.channel] ?? row.channel) || '—' }}</template>
      </el-table-column>
      <el-table-column prop="title" label="标题" min-width="160" show-overflow-tooltip />
      <el-table-column label="结果" width="90" align="center">
        <template #default="{ row }">
          <el-tag
            size="small"
            :type="row.status === 'sent' ? 'success' : row.status === 'failed' ? 'danger' : 'info'"
            effect="plain"
          >
            {{ STATUS_LABELS[row.status] ?? row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="error" label="说明" min-width="220" show-overflow-tooltip />
    </el-table>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchNotifyConfig,
  fetchNotifyLogs,
  saveNotifyConfig,
  sendTestNotify,
  type NotifyConfig,
  type NotifyLogItem
} from '@/api/monitor'

const CHANNEL_LABELS: Record<string, string> = { feishu: '飞书', dingtalk: '钉钉' }
const STATUS_LABELS: Record<string, string> = { sent: '已发送', failed: '失败', skipped: '跳过' }

const config = ref<NotifyConfig | null>(null)
const loading = ref(false)
const saving = ref(false)
const logs = ref<NotifyLogItem[]>([])
const form = reactive({
  feishu: { webhook: '', secret: '' },
  dingtalk: { webhook: '', secret: '' },
  events: {} as Record<string, boolean>
})

async function load() {
  loading.value = true
  try {
    const [cfg, logResp] = await Promise.all([fetchNotifyConfig(), fetchNotifyLogs(30)])
    config.value = cfg
    form.feishu.webhook = cfg.feishu.webhook
    form.dingtalk.webhook = cfg.dingtalk.webhook
    form.events = { ...cfg.events }
    logs.value = logResp.items
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  try {
    const cfg = await saveNotifyConfig({
      feishu: { webhook: form.feishu.webhook.trim(), ...(form.feishu.secret ? { secret: form.feishu.secret } : {}) },
      dingtalk: { webhook: form.dingtalk.webhook.trim(), ...(form.dingtalk.secret ? { secret: form.dingtalk.secret } : {}) },
      events: form.events
    })
    config.value = cfg
    form.feishu.secret = ''
    form.dingtalk.secret = ''
    ElMessage.success('通知配置已保存')
  } catch {
    // 错误提示由请求封装统一处理
  } finally {
    saving.value = false
  }
}

async function sendTest() {
  try {
    const result = await sendTestNotify()
    if (result.sent) {
      ElMessage.success('测试消息已发送')
    } else {
      ElMessage.warning(result.results[0]?.error ?? '测试消息未送达')
    }
    logs.value = (await fetchNotifyLogs(30)).items
  } catch {
    // 错误提示由请求封装统一处理
  }
}

defineExpose({ load })
</script>

<style scoped lang="scss">
.notify-form {
  max-width: 640px;
}
</style>
