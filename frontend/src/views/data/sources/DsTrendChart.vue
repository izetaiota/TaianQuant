<template>
  <div class="trend-wrap">
    <div class="trend-head">
      <div class="trend-title">
        <ArtSvgIcon icon="ri:line-chart-line" />
        <span>调用趋势</span>
        <el-tooltip
          content="指标记录在 API 进程内存中，后端重启后归零；开发环境 --reload 触发重载也会清空"
          placement="top"
        >
          <ArtSvgIcon icon="ri:information-line" class="hint-icon" />
        </el-tooltip>
      </div>
      <div class="trend-ops">
        <div class="legend">
          <span class="lg lg-req"><i></i>请求数</span>
          <span class="lg lg-up"><i></i>上游调用</span>
          <span class="lg lg-hit"><i></i>命中率</span>
        </div>
        <el-radio-group v-model="range" size="small" @change="load">
          <el-radio-button :label="30">30分钟</el-radio-button>
          <el-radio-button :label="120">2小时</el-radio-button>
          <el-radio-button :label="720">12小时</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div v-if="isEmpty" class="trend-empty">
      <ArtSvgIcon icon="ri:pulse-line" />
      <span>该时间段内暂无调用记录，触发一次探活或预览后即可看到曲线</span>
    </div>

    <svg v-else class="trend-svg" :viewBox="`0 0 ${W} ${H}`" preserveAspectRatio="none">
      <!-- 横向网格 + 左轴/右轴刻度 -->
      <g class="grid">
        <template v-for="(gy, i) in gridLines" :key="'g' + i">
          <line :x1="PAD.l" :y1="gy.y" :x2="W - PAD.r" :y2="gy.y" />
          <text :x="PAD.l - 6" :y="gy.y + 3">{{ gy.label }}</text>
          <text :x="W - PAD.r + 6" :y="gy.y + 3" class="axis-right">{{ gy.hitLabel }}</text>
        </template>
      </g>

      <!-- 命中率（右轴，虚线） -->
      <polyline class="line-hit" :points="hitPoints" />

      <!-- 请求数面积 + 折线 -->
      <polygon class="area-req" :points="reqArea" />
      <polyline class="line-req" :points="reqPoints" />

      <!-- 上游调用折线 -->
      <polyline class="line-up" :points="upPoints" />

      <!-- 悬停热区 -->
      <g>
        <rect
          v-for="(p, i) in points"
          :key="'h' + i"
          class="hover-zone"
          :x="xOf(i) - slotW / 2"
          :y="PAD.t"
          :width="slotW"
          :height="H - PAD.t - PAD.b"
          @mouseenter="active = i"
          @mouseleave="active = null"
        />
      </g>

      <!-- 悬停指示线与点 -->
      <g v-if="active !== null" class="cursor">
        <line :x1="xOf(active)" :y1="PAD.t" :x2="xOf(active)" :y2="H - PAD.b" />
        <circle :cx="xOf(active)" :cy="yReq(points[active].requests)" r="3" class="pt-req" />
        <circle :cx="xOf(active)" :cy="yReq(points[active].upstream)" r="3" class="pt-up" />
        <circle :cx="xOf(active)" :cy="yHit(points[active].hit_rate)" r="3" class="pt-hit" />
      </g>

      <!-- X 轴标签（稀疏显示，避免重叠） -->
      <g class="x-axis">
        <text v-for="(p, i) in points" :key="'x' + i" :x="xOf(i)" :y="H - 6">
          {{ i % xStep === 0 ? p.time : '' }}
        </text>
      </g>
    </svg>

    <!-- 悬停详情 -->
    <div v-if="active !== null && !isEmpty" class="trend-tip">
      <b>{{ points[active].time }}</b>
      <span>请求 {{ points[active].requests }}</span>
      <span>上游 {{ points[active].upstream }}</span>
      <span>合并 {{ points[active].merged }}</span>
      <span>命中率 {{ points[active].hit_rate }}%</span>
      <span v-if="points[active].degraded" class="warn">降级 {{ points[active].degraded }}</span>
      <span v-if="points[active].errors" class="danger">错误 {{ points[active].errors }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
  import { ref, computed, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
  import { fetchDataSourceTimeline, type DsTimelinePoint } from '@/api/datasource'

  const W = 900
  const H = 220
  const PAD = { l: 38, r: 38, t: 14, b: 24 }

  const points = ref<DsTimelinePoint[]>([])
  const range = ref(30)
  const active = ref<number | null>(null)
  let timer: number | undefined

  const isEmpty = computed(
    () => points.value.length === 0 || points.value.every((p) => p.requests === 0)
  )

  /** 请求数与上游共用左轴，取两者最大值，至少为 1 避免除零 */
  const maxReq = computed(() =>
    Math.max(1, ...points.value.map((p) => Math.max(p.requests, p.upstream)))
  )

  const slotW = computed(() => {
    const n = points.value.length
    return n > 1 ? (W - PAD.l - PAD.r) / (n - 1) : W - PAD.l - PAD.r
  })

  const xStep = computed(() => Math.max(1, Math.ceil(points.value.length / 8)))

  function xOf(i: number) {
    if (points.value.length <= 1) return PAD.l
    return PAD.l + (i * (W - PAD.l - PAD.r)) / (points.value.length - 1)
  }

  function yReq(v: number) {
    const h = H - PAD.t - PAD.b
    return PAD.t + h - (v / maxReq.value) * h
  }

  function yHit(v: number) {
    const h = H - PAD.t - PAD.b
    return PAD.t + h - (v / 100) * h
  }

  const reqPoints = computed(() =>
    points.value.map((p, i) => `${xOf(i)},${yReq(p.requests)}`).join(' ')
  )
  const upPoints = computed(() =>
    points.value.map((p, i) => `${xOf(i)},${yReq(p.upstream)}`).join(' ')
  )
  const hitPoints = computed(() =>
    points.value.map((p, i) => `${xOf(i)},${yHit(p.hit_rate)}`).join(' ')
  )
  const reqArea = computed(() => {
    if (!points.value.length) return ''
    const base = H - PAD.b
    return `${PAD.l},${base} ${reqPoints.value} ${xOf(points.value.length - 1)},${base}`
  })

  /** 左轴 4 等分刻度（请求数量级）+ 右轴 0%~100% 命中率刻度 */
  const gridLines = computed(() =>
    [0, 0.25, 0.5, 0.75, 1].map((r) => ({
      y: PAD.t + (H - PAD.t - PAD.b) * (1 - r),
      label: String(Math.round(maxReq.value * r)),
      hitLabel: `${Math.round(r * 100)}%`
    }))
  )

  async function load() {
    // 桶粒度随窗口自适应，保证点数落在 20~40 之间
    const bucket = range.value <= 30 ? 1 : range.value <= 120 ? 5 : 30
    try {
      const res: any = await fetchDataSourceTimeline({ minutes: range.value, bucket })
      points.value = res?.points || []
    } catch {
      points.value = []
    }
  }

  function startPolling() {
    if (timer !== undefined) return
    load()
    timer = window.setInterval(load, 30_000)
  }
  function stopPolling() {
    if (timer !== undefined) {
      window.clearInterval(timer)
      timer = undefined
    }
  }

  onMounted(startPolling)
  onActivated(startPolling)
  onDeactivated(stopPolling)
  onUnmounted(stopPolling)

  defineExpose({ load })
</script>

<style lang="scss" scoped>
  .trend-wrap {
    padding: 14px 16px;
    background: var(--el-bg-color);
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 12px;
  }

  .trend-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 8px;
  }
  .trend-title {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 14px;
    font-weight: 600;
  }
  .hint-icon {
    color: var(--el-text-color-secondary);
    cursor: help;
  }
  .trend-ops {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .legend {
    display: flex;
    gap: 12px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .lg {
    display: flex;
    align-items: center;
    gap: 4px;
  }
  .lg i {
    width: 10px;
    height: 2px;
    border-radius: 1px;
  }
  .lg-req i {
    background: var(--el-color-primary);
  }
  .lg-up i {
    background: var(--el-color-warning);
  }
  .lg-hit i {
    background: var(--el-color-success);
  }

  .trend-svg {
    display: block;
    width: 100%;
    height: 220px;
    overflow: visible;
  }

  .grid line {
    stroke: var(--el-border-color-lighter);
    stroke-width: 1;
  }
  .grid text {
    font-size: 10px;
    text-anchor: end;
    fill: var(--el-text-color-secondary);
  }
  .grid text.axis-right {
    text-anchor: start;
    fill: var(--el-color-success);
  }
  .pt-hit {
    fill: var(--el-color-success);
  }
  .x-axis text {
    font-size: 10px;
    text-anchor: middle;
    fill: var(--el-text-color-secondary);
  }

  .area-req {
    fill: var(--el-color-primary);
    opacity: 0.1;
  }
  .line-req {
    fill: none;
    stroke: var(--el-color-primary);
    stroke-width: 2;
    stroke-linejoin: round;
  }
  .line-up {
    fill: none;
    stroke: var(--el-color-warning);
    stroke-width: 1.6;
    stroke-linejoin: round;
  }
  .line-hit {
    fill: none;
    stroke: var(--el-color-success);
    stroke-width: 1.4;
    stroke-dasharray: 4 3;
  }

  .hover-zone {
    fill: transparent;
    cursor: crosshair;
  }
  .cursor line {
    stroke: var(--el-text-color-secondary);
    stroke-width: 1;
    stroke-dasharray: 3 3;
  }
  .pt-req {
    fill: var(--el-color-primary);
  }
  .pt-up {
    fill: var(--el-color-warning);
  }

  .trend-tip {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    padding-top: 8px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
    border-top: 1px solid var(--el-border-color-lighter);
  }
  .trend-tip .warn {
    color: var(--el-color-warning);
  }
  .trend-tip .danger {
    color: var(--el-color-danger);
  }

  .trend-empty {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    height: 220px;
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
</style>
