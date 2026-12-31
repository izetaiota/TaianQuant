<template>
  <CockpitPanel title="大盘云图" icon="ri-grid-line" accent="#f87171" body-class="cm-body">
    <template #right>
      <div class="cm-tools">
        <input
          v-model.trim="keyword"
          placeholder="搜行业 / 股票"
          class="cm-search"
        />

        <div class="cm-tabs">
          <button
            v-for="tab in MARKET_TABS"
            :key="tab.value"
            type="button"
            class="cm-tab"
            :class="{ on: activeMarket === tab.value }"
            @click="switchMarket(tab.value)"
          >
            {{ tab.label }}
          </button>
        </div>

        <span class="cm-sep"></span>

        <div class="cm-tabs">
          <button
            type="button"
            class="cm-tab"
            :class="{ on: viewMode === 'stock' && !drillPrimary }"
            @click="setMode('stock')"
          >
            个股云图
          </button>
          <button
            type="button"
            class="cm-tab"
            :class="{ on: viewMode === 'board' }"
            @click="setMode('board')"
          >
            行业汇总
          </button>
        </div>

        <button
          v-if="drillPrimary"
          type="button"
          class="cm-crumb"
          title="退出下钻返回全市场"
          @click="backFromDrill"
        >
          {{ drillPrimary }} ✕
        </button>

        <button v-if="zoom > 1.02" type="button" class="cm-btn" @click="resetTransform">
          复位 ({{ zoom.toFixed(1) }}×)
        </button>
        <button
          type="button"
          class="cm-btn"
          :disabled="syncing"
          title="自动补全至最近已收盘交易日行情与市值"
          @click="triggerSync"
        >
          {{ syncing ? (syncStepLabel || '同步中…') : '同步最新' }}
        </button>
        <button
          type="button"
          class="cm-btn"
          :disabled="loading"
          title="重新拉取云图数据"
          @click="fetchData"
        >
          刷新
        </button>
        <span class="cm-date" :title="tradeDate ? `本地日线截止 ${tradeDate}` : ''">
          {{ tradeDate || '--' }}
        </span>
      </div>
    </template>

    <div class="cm-wrap">
      <!-- 顶部涨跌统计条 + 图例 -->
      <div class="cm-subbar">
        <div class="cm-breadth">
          <span class="up">涨 {{ breadth.up }}</span>
          <span class="flat">平 {{ breadth.flat }}</span>
          <span class="down">跌 {{ breadth.down }}</span>
          <span class="cm-total">
            共 {{ breadth.total }} 只 · 面积=总市值 · 滚轮放大看小盘股 · 点击行业标题下钻 · 点击个股看K线
          </span>
        </div>
        <div class="cm-legend">
          <span v-for="l in LEGEND" :key="l.label" class="cm-leg-item">
            <i :style="{ background: l.color }" />{{ l.label }}
          </span>
        </div>
      </div>

      <!-- Canvas 云图主体 -->
      <div
        ref="stageRef"
        class="cm-stage"
        :class="{ grabbing: panning }"
        @wheel.prevent="onWheel"
        @mousedown="onMouseDown"
        @mousemove="onMouseMove"
        @mouseup="onMouseUp"
        @mouseleave="onMouseLeave"
      >
        <canvas ref="canvasRef" class="cm-canvas" />
        <div v-if="loading && !hasData" class="cm-state">云图数据加载中…</div>
        <div v-else-if="!hasData" class="cm-state">暂无行情数据，请先同步股票列表与日线行情</div>
        <div v-if="loading && hasData" class="cm-mask">刷新中…</div>

        <!-- 悬浮详情 Tooltip（纯响应定位，保持清晰无遮挡） -->
        <div
          v-if="hoverInfo"
          class="cm-tooltip"
          :style="{ left: tipPos.x + 'px', top: tipPos.y + 'px' }"
          @mouseenter="tipHover = true"
          @mouseleave="onTipLeave"
        >
          <div v-if="hoverInfo.kind === 'stock'" class="cm-tip-head">
            <div class="cm-tip-crumb">
              {{ hoverInfo.primaryIndustry }}
              <span v-if="hoverInfo.subIndustry !== hoverInfo.primaryIndustry">
                · {{ hoverInfo.subIndustry }}
              </span>
              · {{ hoverInfo.stock.ts_code }}
            </div>
            <div class="cm-tip-title">
              <b>{{ hoverInfo.stock.name }}</b>
              <span class="cm-tip-price">{{
                hoverInfo.stock.close != null ? hoverInfo.stock.close.toFixed(2) : '-'
              }}</span>
              <span class="cm-tip-pct" :class="pctCls(hoverInfo.stock.pct_chg)">
                {{ fmtPct(hoverInfo.stock.pct_chg) }}
              </span>
            </div>
          </div>

          <div v-else class="cm-tip-head">
            <div class="cm-tip-title">
              <b>{{ hoverInfo.group.name }}</b>
              <span class="cm-tip-pct" :class="pctCls(hoverInfo.group.pct_chg)">
                {{ fmtPct(hoverInfo.group.pct_chg) }}
              </span>
            </div>
            <div class="cm-tip-crumb">
              总市值 {{ (hoverInfo.group.totalMv / 10000).toFixed(1) }} 亿 ·
              涨{{ hoverInfo.group.upCount }} 跌{{ hoverInfo.group.downCount }} · 点击下钻
            </div>
          </div>

          <div class="cm-tip-table">
            <div class="cm-tip-th">
              <span>{{ hoverInfo.kind === 'stock' ? '同板块排行' : '领涨成分股' }}</span>
              <span>现价 / 涨跌</span>
            </div>
            <div
              v-for="p in hoverInfo.peers.slice(0, 10)"
              :key="p.ts_code"
              class="cm-tip-row"
              :class="{ self: hoverInfo.kind === 'stock' && p.ts_code === hoverInfo.stock.ts_code }"
            >
              <span class="cm-tip-pname">{{ p.name }}</span>
              <span class="cm-tip-pval">
                <em>{{ p.close != null ? p.close.toFixed(2) : '-' }}</em>
                <b :class="pctCls(p.pct_chg)">{{ fmtPct(p.pct_chg) }}</b>
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import CockpitPanel from '../components/CockpitPanel.vue'
import request from '@/utils/http'
import {
  buildCloudLayout,
  getCloudColor,
  getPrimaryIndustry,
  type CloudLayoutOutput,
  type CloudStock,
  type CloudSubIndustry,
  type LaidOutGroup,
} from '../lib/treemap'

interface HeatmapResponse {
  trade_date: string
  groups: CloudSubIndustry[]
}

type HoverTarget =
  | {
      kind: 'stock'
      stock: CloudStock
      subIndustry: string
      primaryIndustry: string
      peers: CloudStock[]
    }
  | {
      kind: 'group'
      group: LaidOutGroup
      peers: CloudStock[]
    }

const MARKET_TABS = [
  { label: '全部', value: 'all' },
  { label: '上证', value: 'sh' },
  { label: '深证', value: 'sz' },
  { label: '科创', value: 'kcb' },
  { label: '创业', value: 'cyb' },
  { label: '北交', value: 'bj' },
]

const LEGEND = [
  { label: '≥5%', color: '#c92a2a' },
  { label: '1~5%', color: '#aa4242' },
  { label: '0~1%', color: '#75383e' },
  { label: '平', color: '#3a3f4b' },
  { label: '-1~0%', color: '#27593c' },
  { label: '-5~-1%', color: '#1a5c35' },
  { label: '≤-5%', color: '#0a2d18' },
]

const router = useRouter()
const activeMarket = ref('all')
const viewMode = ref<'stock' | 'board'>('stock')
const drillPrimary = ref<string | null>(null)
const keyword = ref('')

const rawData = ref<CloudSubIndustry[]>([])
const tradeDate = ref('')
const loading = ref(false)
const syncing = ref(false)

const filteredGroups = computed<CloudSubIndustry[]>(() => {
  const q = keyword.value.toLowerCase()
  if (!q) return rawData.value
  const out: CloudSubIndustry[] = []
  for (const g of rawData.value) {
    if (g.name.toLowerCase().includes(q)) {
      out.push(g)
      continue
    }
    const matched = g.children.filter(
      (c) => c.name.toLowerCase().includes(q) || c.ts_code.toLowerCase().includes(q)
    )
    if (matched.length) out.push({ name: g.name, children: matched })
  }
  return out
})

const hasData = computed(() => filteredGroups.value.length > 0)

const breadth = computed(() => {
  let up = 0
  let flat = 0
  let down = 0
  for (const g of filteredGroups.value) {
    if (
      drillPrimary.value &&
      getPrimaryIndustry(g.name) !== drillPrimary.value &&
      g.name !== drillPrimary.value
    ) {
      continue
    }
    for (const s of g.children) {
      if (s.pct_chg > 0) up += 1
      else if (s.pct_chg < 0) down += 1
      else flat += 1
    }
  }
  return { up, flat, down, total: up + flat + down }
})

// ── Canvas 与视口变换状态 ───────────────────────────────────
const stageRef = ref<HTMLElement>()
const canvasRef = ref<HTMLCanvasElement>()
const stageW = ref(0)
const stageH = ref(0)
const zoom = ref(1)
const panX = ref(0)
const panY = ref(0)
const panning = ref(false)

let dragStartX = 0
let dragStartY = 0
let dragBasePanX = 0
let dragBasePanY = 0
let didDragMove = false

let layout: CloudLayoutOutput = { primaryGroups: [], subGroups: [], stocks: [] }
const hoverInfo = ref<HoverTarget | null>(null)
const tipPos = ref({ x: 0, y: 0 })
const tipHover = ref(false)

const fmtPct = (p: number | null | undefined) => {
  if (p == null) return '-'
  return `${p >= 0 ? '+' : ''}${p.toFixed(2)}%`
}
const pctCls = (p: number | null | undefined) =>
  p == null || p === 0 ? '' : p > 0 ? 'up' : 'down'

function clampPan() {
  const maxW = stageW.value * (zoom.value - 1)
  const maxH = stageH.value * (zoom.value - 1)
  panX.value = Math.min(0, Math.max(-maxW, panX.value))
  panY.value = Math.min(0, Math.max(-maxH, panY.value))
}

function resetTransform() {
  zoom.value = 1
  panX.value = 0
  panY.value = 0
  scheduleDraw()
}

function recomputeLayout() {
  if (stageW.value <= 10 || stageH.value <= 10 || !hasData.value) {
    layout = { primaryGroups: [], subGroups: [], stocks: [] }
    scheduleDraw()
    return
  }
  layout = buildCloudLayout(
    filteredGroups.value,
    { x: 0, y: 0, w: stageW.value, h: stageH.value },
    { mode: viewMode.value, drillPrimary: drillPrimary.value }
  )
  scheduleDraw()
}

let rafId = 0
function scheduleDraw() {
  if (rafId) cancelAnimationFrame(rafId)
  rafId = requestAnimationFrame(drawCanvas)
}

function fitText(ctx: CanvasRenderingContext2D, text: string, maxW: number): string {
  if (maxW <= 4) return ''
  if (ctx.measureText(text).width <= maxW) return text
  // 去掉股票前缀如 XD/XR 尝试或截断保留完整字，不输出孤立半截符号
  const clean = text.replace(/^(XD|XR|DR)/i, '')
  if (ctx.measureText(clean).width <= maxW) return clean
  let res = clean
  while (res.length > 0 && ctx.measureText(res).width > maxW) {
    res = res.slice(0, -1)
  }
  return res.length >= 2 ? res : ''
}

function drawCanvas() {
  rafId = 0
  const canvas = canvasRef.value
  if (!canvas || stageW.value <= 0 || stageH.value <= 0) return
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  const cw = stageW.value
  const ch = stageH.value
  if (canvas.width !== Math.round(cw * dpr) || canvas.height !== Math.round(ch * dpr)) {
    canvas.width = Math.round(cw * dpr)
    canvas.height = Math.round(ch * dpr)
  }
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.fillStyle = '#0e131d'
  ctx.fillRect(0, 0, cw, ch)

  const z = zoom.value
  const ox = panX.value
  const oy = panY.value
  const toSX = (x: number) => x * z + ox
  const toSY = (y: number) => y * z + oy

  const hoveredStockCode = hoverInfo.value?.kind === 'stock' ? hoverInfo.value.stock.ts_code : ''
  const hoveredGroupName = hoverInfo.value?.kind === 'group' ? hoverInfo.value.group.name : ''

  // 1. 绘制个股色块（或行业汇总模式色块）
  const leafFontFamily = "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Segoe UI', sans-serif"

  if (viewMode.value === 'board' && !drillPrimary.value) {
    for (const g of layout.subGroups) {
      const sx = toSX(g.x)
      const sy = toSY(g.y)
      const sw = g.w * z
      const sh = g.h * z
      if (sx + sw < 0 || sx > cw || sy + sh < 0 || sy > ch) continue

      ctx.fillStyle = getCloudColor(g.pct_chg)
      ctx.fillRect(sx + 0.5, sy + 0.5, Math.max(0, sw - 1), Math.max(0, sh - 1))
      ctx.strokeStyle = hoveredGroupName === g.name ? '#f8fafc' : '#12161f'
      ctx.lineWidth = hoveredGroupName === g.name ? 2 : 1.5
      ctx.strokeRect(sx + 0.5, sy + 0.5, Math.max(0, sw - 1), Math.max(0, sh - 1))

      if (sw >= 42 && sh >= 24) {
        const fs = Math.max(10, Math.min(22, sw / 6, sh / 2.8))
        ctx.font = `700 ${fs}px ${leafFontFamily}`
        const nameTxt = fitText(ctx, g.name, sw - 8)
        if (nameTxt) {
          ctx.fillStyle = '#ffffff'
          ctx.textAlign = 'center'
          ctx.textBaseline = 'middle'
          if (sh >= fs * 2.5) {
            ctx.fillText(nameTxt, sx + sw / 2, sy + sh / 2 - fs * 0.55)
            ctx.font = `600 ${Math.max(9, fs * 0.78)}px ${leafFontFamily}`
            ctx.fillText(fmtPct(g.pct_chg), sx + sw / 2, sy + sh / 2 + fs * 0.65)
          } else {
            ctx.fillText(nameTxt, sx + sw / 2, sy + sh / 2)
          }
        }
      }
    }
    return
  }

  // 个股云图：先画个股块
  for (const item of layout.stocks) {
    const sx = toSX(item.x)
    const sy = toSY(item.y)
    const sw = item.w * z
    const sh = item.h * z
    if (sx + sw < 0 || sx > cw || sy + sh < 0 || sy > ch) continue

    const isHover = hoveredStockCode === item.stock.ts_code
    ctx.fillStyle = getCloudColor(item.stock.pct_chg)
    ctx.fillRect(sx, sy, sw, sh)

    // 紧致 1px 暗边框
    ctx.strokeStyle = isHover ? '#ffffff' : '#12161f'
    ctx.lineWidth = isHover ? 2 : 0.8
    ctx.strokeRect(sx + 0.4, sy + 0.4, Math.max(0, sw - 0.8), Math.max(0, sh - 0.8))

    // 仅当像素面积足够时绘制完整汉字，小格纯色展示
    if (sw >= 34 && sh >= 18) {
      const fs = Math.max(8.5, Math.min(25, sw / 5.4, sh / 2.6))
      ctx.font = `700 ${fs}px ${leafFontFamily}`
      const nameTxt = fitText(ctx, item.stock.name, sw - 6)
      if (nameTxt) {
        ctx.fillStyle = 'rgba(255, 255, 255, 0.96)'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'

        const pctStr = fmtPct(item.stock.pct_chg)
        const subFs = Math.max(8, Math.min(18, fs * 0.78))
        ctx.font = `600 ${subFs}px ${leafFontFamily}`
        const pctFits = sh >= fs + subFs + 8 && ctx.measureText(pctStr).width <= sw - 6

        ctx.font = `700 ${fs}px ${leafFontFamily}`
        if (pctFits) {
          ctx.fillText(nameTxt, sx + sw / 2, sy + sh / 2 - subFs * 0.55)
          ctx.font = `600 ${subFs}px ${leafFontFamily}`
          ctx.fillStyle = 'rgba(255, 255, 255, 0.88)'
          ctx.fillText(pctStr, sx + sw / 2, sy + sh / 2 + fs * 0.62)
        } else {
          ctx.fillText(nameTxt, sx + sw / 2, sy + sh / 2)
        }
      }
    }
  }

  // 2. 绘制子行业标题条 & 外边框
  for (const sub of layout.subGroups) {
    const sx = toSX(sub.x)
    const sy = toSY(sub.y)
    const sw = sub.w * z
    const sh = sub.h * z
    if (sx + sw < 0 || sx > cw || sy + sh < 0 || sy > ch) continue

    const hh = sub.headerH * z
    if (hh >= 12 && sw >= 44) {
      ctx.fillStyle = 'rgba(15, 20, 30, 0.88)'
      ctx.fillRect(sx, sy, sw, hh)
      drawGroupHeaderText(ctx, sub, sx, sy, sw, hh, false)
    }
    ctx.strokeStyle = hoveredGroupName === sub.name ? '#38bdf8' : '#181e2c'
    ctx.lineWidth = hoveredGroupName === sub.name ? 2 : 1.4
    ctx.strokeRect(sx + 0.5, sy + 0.5, Math.max(0, sw - 1), Math.max(0, sh - 1))
  }

  // 3. 绘制一级主行业标题条 & 外边框
  for (const pri of layout.primaryGroups) {
    const sx = toSX(pri.x)
    const sy = toSY(pri.y)
    const sw = pri.w * z
    const sh = pri.h * z
    if (sx + sw < 0 || sx > cw || sy + sh < 0 || sy > ch) continue

    const hh = pri.headerH * z
    if (hh >= 14 && sw >= 48) {
      ctx.fillStyle = 'rgba(11, 15, 24, 0.94)'
      ctx.fillRect(sx, sy, sw, hh)
      drawGroupHeaderText(ctx, pri, sx, sy, sw, hh, true)
    }
    ctx.strokeStyle = hoveredGroupName === pri.name ? '#67e8f9' : '#090d14'
    ctx.lineWidth = hoveredGroupName === pri.name ? 2.5 : 2.2
    ctx.strokeRect(sx + 1, sy + 1, Math.max(0, sw - 2), Math.max(0, sh - 2))
  }
}

function drawGroupHeaderText(
  ctx: CanvasRenderingContext2D,
  g: LaidOutGroup,
  sx: number,
  sy: number,
  sw: number,
  hh: number,
  isPrimary: boolean
) {
  const fs = Math.max(9.5, Math.min(12.5, hh * 0.62))
  const fontFam = "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Segoe UI', sans-serif"
  ctx.font = `${isPrimary ? 700 : 600} ${fs}px ${fontFam}`
  ctx.textBaseline = 'middle'

  const rightFull = `涨${g.upCount} 跌${g.downCount} ${fmtPct(g.pct_chg)}`
  const rightShort = fmtPct(g.pct_chg)
  const wFull = ctx.measureText(rightFull).width
  const wShort = ctx.measureText(rightShort).width

  const pad = 6
  let rightStr = ''
  let rightW = 0
  if (sw > wFull + 72) {
    rightStr = rightFull
    rightW = wFull
  } else if (sw > wShort + 46) {
    rightStr = rightShort
    rightW = wShort
  }

  const maxNameW = sw - pad * 2 - (rightW > 0 ? rightW + 8 : 0)
  const nameTxt = fitText(ctx, g.name, maxNameW)
  if (nameTxt) {
    ctx.fillStyle = isPrimary ? '#f8fafc' : '#cbd5e1'
    ctx.textAlign = 'left'
    ctx.fillText(nameTxt, sx + pad, sy + hh / 2)
  }

  if (rightStr) {
    ctx.textAlign = 'right'
    ctx.fillStyle = g.pct_chg > 0 ? '#f87171' : g.pct_chg < 0 ? '#4ade80' : '#94a3b8'
    ctx.fillText(rightStr, sx + sw - pad, sy + hh / 2)
  }
}

// ── 命中检测 ────────────────────────────────────────────────
function hitTest(clientX: number, clientY: number): HoverTarget | null {
  const stage = stageRef.value
  if (!stage) return null
  const rect = stage.getBoundingClientRect()
  const lx = (clientX - rect.left - panX.value) / zoom.value
  const ly = (clientY - rect.top - panY.value) / zoom.value

  if (viewMode.value === 'board' && !drillPrimary.value) {
    for (const g of layout.subGroups) {
      if (lx >= g.x && lx <= g.x + g.w && ly >= g.y && ly <= g.y + g.h) {
        return { kind: 'group', group: g, peers: g.peers }
      }
    }
    return null
  }

  // 优先命中一级/二级行业标题条
  for (const pri of layout.primaryGroups) {
    if (
      pri.headerH > 0 &&
      lx >= pri.x &&
      lx <= pri.x + pri.w &&
      ly >= pri.y &&
      ly <= pri.y + pri.headerH
    ) {
      return { kind: 'group', group: pri, peers: pri.peers }
    }
  }
  for (const sub of layout.subGroups) {
    if (
      sub.headerH > 0 &&
      lx >= sub.x &&
      lx <= sub.x + sub.w &&
      ly >= sub.y &&
      ly <= sub.y + sub.headerH
    ) {
      return { kind: 'group', group: sub, peers: sub.peers }
    }
  }

  // 命中个股色块
  for (const s of layout.stocks) {
    if (lx >= s.x && lx <= s.x + s.w && ly >= s.y && ly <= s.y + s.h) {
      return {
        kind: 'stock',
        stock: s.stock,
        subIndustry: s.subIndustry,
        primaryIndustry: s.primaryIndustry,
        peers: s.peers,
      }
    }
  }
  return null
}

function updateTipPosition(clientX: number, clientY: number) {
  const stage = stageRef.value
  if (!stage) return
  const rect = stage.getBoundingClientRect()
  const tipW = 250
  const tipH = 310
  let x = clientX - rect.left + 16
  let y = clientY - rect.top + 16
  if (x + tipW > rect.width - 8) x = Math.max(8, clientX - rect.left - tipW - 14)
  if (y + tipH > rect.height - 8) y = Math.max(8, rect.height - tipH - 8)
  tipPos.value = { x, y }
}

function onWheel(e: WheelEvent) {
  const stage = stageRef.value
  if (!stage || !hasData.value) return
  const rect = stage.getBoundingClientRect()
  const mx = e.clientX - rect.left
  const my = e.clientY - rect.top

  const factor = e.deltaY < 0 ? 1.18 : 1 / 1.18
  const nextZoom = Math.min(14, Math.max(1, zoom.value * factor))
  if (nextZoom === zoom.value) return

  const wx = (mx - panX.value) / zoom.value
  const wy = (my - panY.value) / zoom.value
  zoom.value = nextZoom
  panX.value = mx - wx * nextZoom
  panY.value = my - wy * nextZoom
  clampPan()
  hoverInfo.value = null
  scheduleDraw()
}

function onMouseDown(e: MouseEvent) {
  if (e.button !== 0) return
  didDragMove = false
  if (zoom.value > 1) {
    panning.value = true
    dragStartX = e.clientX
    dragStartY = e.clientY
    dragBasePanX = panX.value
    dragBasePanY = panY.value
  }
}

function onMouseMove(e: MouseEvent) {
  if (panning.value) {
    const dx = e.clientX - dragStartX
    const dy = e.clientY - dragStartY
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) didDragMove = true
    panX.value = dragBasePanX + dx
    panY.value = dragBasePanY + dy
    clampPan()
    hoverInfo.value = null
    scheduleDraw()
    return
  }

  const target = hitTest(e.clientX, e.clientY)
  hoverInfo.value = target
  if (target) updateTipPosition(e.clientX, e.clientY)
  scheduleDraw()
}

function onMouseUp(e: MouseEvent) {
  const wasDrag = didDragMove
  panning.value = false
  didDragMove = false
  if (wasDrag) return

  const target = hitTest(e.clientX, e.clientY)
  if (!target) return
  if (target.kind === 'stock') {
    router.push(`/quant/stock/${encodeURIComponent(target.stock.ts_code)}`)
  } else {
    drillPrimary.value = target.group.name
    resetTransform()
    recomputeLayout()
  }
}

function onMouseLeave() {
  panning.value = false
  if (!tipHover.value) {
    hoverInfo.value = null
    scheduleDraw()
  }
}

function onTipLeave() {
  tipHover.value = false
  hoverInfo.value = null
  scheduleDraw()
}

function switchMarket(val: string) {
  if (activeMarket.value === val || loading.value) return
  activeMarket.value = val
  drillPrimary.value = null
  resetTransform()
  fetchData()
}

function setMode(mode: 'stock' | 'board') {
  drillPrimary.value = null
  viewMode.value = mode
  resetTransform()
  recomputeLayout()
}

function backFromDrill() {
  drillPrimary.value = null
  resetTransform()
  recomputeLayout()
}

async function fetchData() {
  loading.value = true
  try {
    const res = await request.get<HeatmapResponse>({
      url: '/api/v1/market/industry-heatmap',
      params: { market: activeMarket.value },
      showErrorMessage: false,
    })
    rawData.value = res?.groups ?? []
    tradeDate.value = res?.trade_date ?? ''
    await nextTick()
    recomputeLayout()
  } catch {
    rawData.value = []
    recomputeLayout()
  } finally {
    loading.value = false
  }
}

const syncStepLabel = ref('')
let syncPollTimer: ReturnType<typeof setInterval> | null = null

function stopSyncPolling() {
  if (syncPollTimer) {
    clearInterval(syncPollTimer)
    syncPollTimer = null
  }
}

interface SyncStatusResp {
  running?: boolean
  start_date?: string
  end_date?: string
  current_date?: string
  daily_records?: number
  basic_records?: number
  last_error?: string
  db_trade_date?: string
}

async function pollLocalSyncStatus() {
  try {
    const st = await request.get<SyncStatusResp>({
      url: '/api/v1/market/sync-latest/status',
      showErrorMessage: false,
    })
    if (st?.running) {
      syncStepLabel.value = st.current_date ? `同步 ${st.current_date.slice(4)}` : '同步中…'
      return
    }
    stopSyncPolling()
    syncing.value = false
    syncStepLabel.value = ''
    await fetchData()

    const dailyN = st?.daily_records ?? 0
    const basicN = st?.basic_records ?? 0
    if (st?.last_error && dailyN === 0) {
      ElMessage.error({
        message: `行情同步失败：${st.last_error}`,
        duration: 8000,
      })
    } else if (dailyN === 0 && basicN === 0) {
      ElMessage.warning({
        message: `同步结束但上游未返回新数据（当前库内最新日线 ${st?.db_trade_date || tradeDate.value || '--'}，请检查 Tushare Token/日期或后端日志）`,
        duration: 8000,
      })
    } else {
      ElMessage.success({
        message: `同步完成：日线 ${dailyN} 条、市值 ${basicN} 条，最新交易日 ${st?.db_trade_date || tradeDate.value}`,
        duration: 5000,
      })
    }
  } catch {
    // 单次轮询网络波动忽略，等待下一次
  }
}

async function triggerSync() {
  if (syncing.value) return
  syncing.value = true
  syncStepLabel.value = '启动中…'
  try {
    const res = await request.post<{ mode?: string; message?: string }>({
      url: '/api/v1/market/sync-latest',
      showErrorMessage: false,
    })
    ElMessage.info({
      message: res?.message || '已提交最新日线同步任务',
      duration: 4500,
    })
    if (res?.mode === 'local' || res?.mode === 'local_running') {
      stopSyncPolling()
      syncPollTimer = setInterval(pollLocalSyncStatus, 2000)
      await pollLocalSyncStatus()
      return
    }
    syncing.value = false
    syncStepLabel.value = ''
  } catch {
    syncing.value = false
    syncStepLabel.value = ''
    ElMessage.warning('同步任务提交失败，请检查后端日志与 Tushare 配置')
  }
}

watch(filteredGroups, () => {
  nextTick(() => recomputeLayout())
})

let ro: ResizeObserver | null = null
onMounted(() => {
  if (stageRef.value) {
    const rect = stageRef.value.getBoundingClientRect()
    stageW.value = Math.round(rect.width)
    stageH.value = Math.round(rect.height)
    ro = new ResizeObserver((entries) => {
      const r = entries[0]?.contentRect
      if (!r) return
      const nw = Math.round(r.width)
      const nh = Math.round(r.height)
      if (nw !== stageW.value || nh !== stageH.value) {
        stageW.value = nw
        stageH.value = nh
        clampPan()
        recomputeLayout()
      }
    })
    ro.observe(stageRef.value)
  }
  fetchData()
})

onBeforeUnmount(() => {
  stopSyncPolling()
  if (rafId) cancelAnimationFrame(rafId)
  ro?.disconnect()
  ro = null
})
</script>

<style scoped>
:deep(.cm-body) {
  padding: 0;
}
.cm-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.cm-search {
  width: 100px;
  border: 1px solid rgba(51, 65, 85, 0.6);
  background: rgba(3, 21, 40, 0.8);
  border-radius: 3px;
  padding: 1px 6px;
  font-size: 11px;
  color: #e2e8f0;
  outline: none;
}
.cm-search:focus {
  border-color: rgba(34, 211, 238, 0.65);
}
.cm-search::placeholder {
  color: #475569;
}
.cm-tabs {
  display: flex;
  gap: 2px;
}
.cm-tab {
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 10px;
  padding: 2px 6px;
  border-radius: 3px;
  cursor: pointer;
}
.cm-tab:hover {
  color: #cbd5e1;
}
.cm-tab.on {
  color: #67e8f9;
  background: rgba(34, 211, 238, 0.16);
}
.cm-sep {
  width: 1px;
  height: 12px;
  background: #334155;
}
.cm-crumb {
  border: 1px solid rgba(56, 189, 248, 0.5);
  background: rgba(56, 189, 248, 0.14);
  color: #7dd3fc;
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
  cursor: pointer;
}
.cm-btn {
  border: 1px solid rgba(51, 65, 85, 0.65);
  background: rgba(30, 41, 59, 0.45);
  color: #cbd5e1;
  font-size: 10px;
  padding: 1px 7px;
  border-radius: 3px;
  cursor: pointer;
}
.cm-btn:hover:not(:disabled) {
  border-color: rgba(34, 211, 238, 0.6);
  color: #67e8f9;
}
.cm-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.cm-date {
  font-size: 10px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}

.cm-wrap {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
.cm-subbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 10px;
  border-bottom: 1px solid rgba(51, 65, 85, 0.35);
  background: rgba(3, 21, 40, 0.55);
  flex-shrink: 0;
}
.cm-breadth {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.cm-total {
  color: #64748b;
  font-size: 10px;
}
.cm-legend {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 10px;
  color: #94a3b8;
}
.cm-leg-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.cm-leg-item i {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 2px;
}
.cm-stage {
  position: relative;
  flex: 1;
  min-height: 0;
  background: #0e131d;
  overflow: hidden;
  cursor: pointer;
}
.cm-stage.grabbing {
  cursor: grabbing;
}
.cm-canvas {
  display: block;
  width: 100%;
  height: 100%;
}
.cm-state {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  color: #64748b;
}
.cm-mask {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(3, 21, 40, 0.55);
  font-size: 12px;
  color: #94a3b8;
}

.cm-tooltip {
  position: absolute;
  z-index: 30;
  width: 248px;
  border-radius: 6px;
  border: 1px solid rgba(56, 189, 248, 0.35);
  background: rgba(5, 21, 40, 0.96);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.6);
  overflow: hidden;
  pointer-events: auto;
}
.cm-tip-head {
  padding: 8px 10px;
  border-bottom: 1px solid rgba(51, 65, 85, 0.5);
}
.cm-tip-crumb {
  font-size: 10px;
  color: #94a3b8;
  margin-bottom: 2px;
}
.cm-tip-title {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  color: #f8fafc;
}
.cm-tip-price {
  margin-left: auto;
  font-size: 12px;
  color: #cbd5e1;
  font-variant-numeric: tabular-nums;
}
.cm-tip-pct {
  font-size: 12px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.cm-tip-table {
  padding: 4px 0;
}
.cm-tip-th {
  display: flex;
  justify-content: space-between;
  padding: 2px 10px 4px;
  font-size: 10px;
  color: #64748b;
}
.cm-tip-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 3px 10px;
  font-size: 11px;
}
.cm-tip-row.self {
  background: rgba(56, 189, 248, 0.14);
}
.cm-tip-pname {
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 110px;
}
.cm-tip-pval {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-variant-numeric: tabular-nums;
}
.cm-tip-pval em {
  font-style: normal;
  color: #94a3b8;
}

.up {
  color: #f87171;
  font-weight: 600;
}
.flat {
  color: #94a3b8;
}
.down {
  color: #4ade80;
  font-weight: 600;
}
@media (max-width: 1100px) {
  .cm-total,
  .cm-legend {
    display: none;
  }
}
</style>
