<template>
  <CockpitPanel title="宽基 ETF 资金风向" icon="ri-funds-line" accent="#f59e0b" body-class="ne-body">
    <template #right>
      <div class="ne-tools">
        <span
          class="ne-badge"
          :class="data?.core_complete ? 'ok' : 'warn'"
          :title="data?.core_complete ? '核心 22 只宽基样本齐全' : '核心 22 只样本未齐，不合并输出全池汇总'"
        >
          {{ data?.latest_valid_core_count ?? 0 }}/{{ data?.core_pool_size ?? 22 }}
        </span>
        <button type="button" class="ne-btn" :disabled="syncing" @click="handleSync">
          {{ syncing ? '同步中…' : '同步' }}
        </button>
        <button type="button" class="ne-btn" @click="goDetail">详情 →</button>
      </div>
    </template>

    <div class="ne-wrap">
      <div class="ne-head">
        <div class="ne-kpi">
          <span class="ne-k">核心22池当日净申赎</span>
          <span class="ne-v" :class="valClass(data?.core_net_inflow_yi)">
            {{ data?.core_complete ? fmtYi(data.core_net_inflow_yi) : '样本未齐' }}
          </span>
          <span v-if="!data?.core_complete && data?.partial_inflow_yi != null" class="ne-sub">
            已达小计 {{ fmtYi(data.partial_inflow_yi) }}
          </span>
        </div>
        <span class="ne-date">{{ data?.latest_date || '暂无日期' }}</span>
      </div>

      <div v-if="!data?.category_summary?.length || data.latest_date == null" class="ne-empty">
        暂无 ETF 份额记录，点右上「同步」拉取 Tushare 日份额（匿名市场代理指标）
      </div>

      <div v-else class="ne-cats">
        <div v-for="c in data.category_summary" :key="c.category" class="ne-cat-row">
          <span class="ne-cat-name">{{ c.label }}</span>
          <div class="ne-bar-bg">
            <div
              class="ne-bar-fill"
              :class="c.today_inflow_yi >= 0 ? 'pos' : 'neg'"
              :style="{ width: barWidth(c.today_inflow_yi) }"
            />
          </div>
          <span class="ne-cat-val" :class="valClass(c.today_inflow_yi)">
            {{ fmtYi(c.today_inflow_yi) }}
          </span>
          <span class="ne-cat-5d" :title="`近5日累计 ${fmtYi(c.sum_5d_yi)}`">
            5日 {{ fmtYi(c.sum_5d_yi) }}
          </span>
        </div>
      </div>

      <div class="ne-foot">
        口径：每日份额变化×收盘价（匿名代理，非国家队实时账户流水）
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import CockpitPanel from '../components/CockpitPanel.vue'
import {
  fetchNationalEtfFlow,
  fetchSyncEtfShareStatus,
  triggerSyncEtfShare,
  type EtfFlowOverviewResp,
} from '@/api/market'

const router = useRouter()
const data = ref<EtfFlowOverviewResp | null>(null)
const syncing = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null

const maxAbs = computed(() => {
  const list = data.value?.category_summary ?? []
  const m = Math.max(1, ...list.map((c) => Math.abs(c.today_inflow_yi || 0)))
  return m
})

function barWidth(v: number) {
  const pct = Math.min(100, Math.max(4, (Math.abs(v || 0) / maxAbs.value) * 100))
  return `${pct.toFixed(0)}%`
}

function fmtYi(v: number | null | undefined) {
  if (v == null) return '--'
  const sign = v > 0 ? '+' : ''
  return `${sign}${v.toFixed(2)}亿`
}

function valClass(v: number | null | undefined) {
  if (v == null || v === 0) return 'flat'
  return v > 0 ? 'up' : 'down'
}

function goDetail() {
  router.push('/monitor-center/national-team')
}

async function loadData() {
  try {
    data.value = await fetchNationalEtfFlow(30, 'all')
  } catch {
    data.value = null
  }
}

function stopPoll() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function pollStatus() {
  try {
    const st = await fetchSyncEtfShareStatus()
    if (st?.running) return
    stopPoll()
    syncing.value = false
    await loadData()
    if (st?.last_error && (st.records ?? 0) === 0) {
      ElMessage.error(`ETF 份额同步失败：${st.last_error}`)
    } else if ((st?.records ?? 0) === 0) {
      ElMessage.warning('同步完成但未写入新份额数据，请检查 Tushare fund_share 权限')
    } else {
      ElMessage.success(`ETF 份额同步完成：更新 ${st.synced_etfs} 只 / ${st.records} 条记录`)
    }
  } catch {
    // 忽略单次波动
  }
}

async function handleSync() {
  if (syncing.value) return
  syncing.value = true
  try {
    await triggerSyncEtfShare(35)
    stopPoll()
    pollTimer = setInterval(pollStatus, 2000)
    await pollStatus()
  } catch {
    syncing.value = false
    ElMessage.warning('触发 ETF 份额同步失败')
  }
}

onMounted(loadData)
onBeforeUnmount(stopPoll)
</script>

<style scoped>
:deep(.ne-body) { padding: 10px 12px; }
.ne-tools { display: flex; align-items: center; gap: 6px; }
.ne-badge {
  font-size: 10px; padding: 1px 6px; border-radius: 3px; font-variant-numeric: tabular-nums;
}
.ne-badge.ok { color: #34d399; background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.35); }
.ne-badge.warn { color: #fbbf24; background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.3); }
.ne-btn {
  border: 1px solid rgba(51, 65, 85, 0.7); background: rgba(15, 23, 42, 0.6); color: #94a3b8;
  font-size: 10px; padding: 2px 7px; border-radius: 3px; cursor: pointer;
}
.ne-btn:hover:not(:disabled) { color: #67e8f9; border-color: rgba(34, 211, 238, 0.55); }
.ne-wrap { display: flex; flex-direction: column; height: 100%; justify-content: space-between; gap: 8px; }
.ne-head { display: flex; align-items: baseline; justify-content: space-between; }
.ne-kpi { display: flex; align-items: baseline; gap: 8px; }
.ne-k { font-size: 11px; color: #94a3b8; }
.ne-v { font-size: 18px; font-weight: 700; font-variant-numeric: tabular-nums; }
.ne-sub { font-size: 10px; color: #64748b; }
.ne-date { font-size: 11px; color: #64748b; font-variant-numeric: tabular-nums; }
.ne-cats { display: flex; flex-direction: column; gap: 7px; overflow-y: auto; }
.ne-cat-row { display: grid; grid-template-columns: 88px 1fr 72px 78px; align-items: center; gap: 8px; font-size: 11px; }
.ne-cat-name { color: #cbd5e1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ne-bar-bg { height: 7px; background: rgba(30, 41, 59, 0.9); border-radius: 3px; overflow: hidden; }
.ne-bar-fill { height: 100%; border-radius: 3px; transition: width 0.25s ease; }
.ne-bar-fill.pos { background: linear-gradient(90deg, #dc2626, #f87171); }
.ne-bar-fill.neg { background: linear-gradient(90deg, #16a34a, #4ade80); }
.ne-cat-val { text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; }
.ne-cat-5d { text-align: right; font-size: 10px; color: #64748b; font-variant-numeric: tabular-nums; }
.ne-empty { flex: 1; display: flex; align-items: center; justify-content: center; text-align: center; font-size: 12px; color: #64748b; padding: 12px; }
.ne-foot { font-size: 10px; color: #64748b; border-top: 1px solid rgba(30, 41, 59, 0.7); padding-top: 5px; }
.up { color: #f87171; }
.down { color: #4ade80; }
.flat { color: #94a3b8; }
</style>
