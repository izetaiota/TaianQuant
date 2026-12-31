<template>
  <div class="reliability-tab">
    <div class="pane-toolbar">
      <span class="muted">信号出现后第</span>
      <el-select v-model="horizon" style="width: 80px">
        <el-option v-for="value in [1, 3, 5, 10, 20]" :key="value" :label="`${value}`" :value="value" />
      </el-select>
      <span class="muted">个交易日，回看</span>
      <el-select v-model="reliabilityDays" style="width: 100px">
        <el-option v-for="value in [60, 120, 250]" :key="value" :label="`${value} 日`" :value="value" />
      </el-select>
      <el-input v-model="reliabilityCode" placeholder="留空统计全市场" clearable style="width: 190px" />
      <el-button type="primary" :loading="loading" @click="load()">统计</el-button>
    </div>

    <template v-if="reliability">
      <div class="baseline">
        基准（同期全部样本{{ reliability.stocks ? `，${reliability.stocks} 只标的` : '' }}）：上涨占比
        {{ reliability.baseline.win_rate ?? '—' }}%，中位涨幅 {{ signed(reliability.baseline.median, 2, '%') }}；可验证交易日
        {{ reliability.days }} 天（{{ reliability.start_date }} ~ {{ reliability.end_date }}）。
      </div>
      <el-table :data="reliability.signals" border size="small" :row-key="(row: ReliabilityRow) => row.key">
        <el-table-column label="信号" min-width="190">
          <template #default="{ row }">
            {{ row.name }}
            <span class="muted">（权重 {{ row.weight }}）</span>
          </template>
        </el-table-column>
        <el-table-column prop="group" label="分组" width="80" />
        <el-table-column label="方向" width="70" align="center">
          <template #default="{ row }">
            <span :class="row.direction > 0 ? 'up' : row.direction < 0 ? 'down' : 'muted'">
              {{ row.direction > 0 ? '偏多' : row.direction < 0 ? '偏空' : '中性' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="样本数" width="100" align="right">
          <template #default="{ row }">
            <span :class="{ warn: !row.enough_samples }">{{ row.samples.toLocaleString() }}</span>
          </template>
        </el-table-column>
        <el-table-column label="上涨占比" width="100" align="right">
          <template #default="{ row }">{{ row.win_rate ?? '—' }}%</template>
        </el-table-column>
        <el-table-column label="超额" width="90" align="right">
          <template #default="{ row }">
            <span :class="signedClass(row.excess_win)">{{ signed(row.excess_win, 1, 'pt') }}</span>
          </template>
        </el-table-column>
        <el-table-column label="中位涨幅" width="100" align="right">
          <template #default="{ row }">{{ signed(row.median, 2, '%') }}</template>
        </el-table-column>
        <el-table-column label="超额" width="90" align="right">
          <template #default="{ row }">
            <span :class="signedClass(row.excess_median)">{{ signed(row.excess_median, 2, 'pt') }}</span>
          </template>
        </el-table-column>
        <el-table-column label="历史是否支持方向" width="150" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.support === 'support'" size="small" type="success" effect="plain">支持</el-tag>
            <el-tag v-else-if="row.support === 'contradict'" size="small" type="danger" effect="dark">相反 · 不计分</el-tag>
            <el-tag v-else size="small" type="info" effect="plain">证据不足</el-tag>
          </template>
        </el-table-column>
      </el-table>
      <div class="muted mt-2">{{ reliability.note }}</div>
    </template>
    <el-empty v-else description="选择持有天数与回看范围后点击「统计」（全市场统计需要几秒钟）" :image-size="80" />
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { fetchReliability, type ReliabilityRow } from '@/api/monitor'

const props = defineProps<{
  defaultHorizon?: number
  defaultDays?: number
}>()

const reliability = ref<Awaited<ReturnType<typeof fetchReliability>> | null>(null)
const loading = ref(false)
const horizon = ref(props.defaultHorizon ?? 5)
const reliabilityDays = ref(props.defaultDays ?? 250)
const reliabilityCode = ref('')
let defaultsApplied = false

function signed(value: number | null | undefined, digits: number, unit = ''): string {
  if (value === null || value === undefined) return '—'
  const sign = value > 0 ? '+' : ''
  return `${sign}${value.toFixed(digits)}${unit}`
}

function signedClass(value: number | null | undefined): string {
  if (value === null || value === undefined || value === 0) return ''
  return value > 0 ? 'up' : 'down'
}

async function load(override?: { horizon?: number; days?: number }) {
  loading.value = true
  try {
    if (!defaultsApplied && !reliability.value) {
      if (override?.horizon) horizon.value = override.horizon
      if (override?.days) reliabilityDays.value = override.days
    }
    defaultsApplied = true
    reliability.value = await fetchReliability(
      horizon.value,
      reliabilityDays.value,
      reliabilityCode.value.trim() || undefined
    )
  } finally {
    loading.value = false
  }
}

defineExpose({
  load,
  hasData: () => Boolean(reliability.value)
})
</script>

<style scoped lang="scss">
.pane-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.mt-2 { margin-top: 8px; }
.baseline {
  margin-bottom: 10px;
  font-size: 13px;
}
.warn { color: var(--el-color-warning); }
.up { color: var(--el-color-success); }
.down { color: var(--el-color-danger); }
</style>
