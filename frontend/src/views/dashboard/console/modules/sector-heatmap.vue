<template>
  <div
    class="sector-heatmap art-card"
    style="display:flex;flex-direction:column;width:100%;min-height:720px;height:calc(100vh - 220px);overflow:hidden;"
  >
    <!-- 紧凑工具栏（标题 + 市场 tabs + 图例 + 日期 + 刷新） -->
    <div
      class="hm-toolbar"
      style="display:flex;align-items:center;flex-wrap:wrap;gap:12px 16px;padding:14px 18px;border-bottom:1px solid rgba(0,0,0,0.08);"
    >
      <div
        class="hm-title"
        style="display:flex;align-items:center;gap:8px;margin-right:auto;min-width:0;"
      >
        <h4 style="margin:0;font-size:15px;font-weight:600;color:#111827;white-space:nowrap;">板块热力图</h4>
        <!-- 面包屑 -->
        <div style="display:flex;align-items:center;gap:6px;font-size:12px;color:#777;">
          <span style="color:#999;">|</span>
          <span
            style="cursor:pointer;color:#2563eb;white-space:nowrap;"
            @click="backToBoard"
          >{{ breadcrumb[0] }}</span>
          <template v-if="breadcrumb.length > 1">
            <span style="color:#bbb;">›</span>
            <span style="color:#111827;font-weight:600;white-space:nowrap;">{{ breadcrumb[1] }}</span>
            <span
              style="cursor:pointer;color:#999;margin-left:2px;"
              title="返回板块视图"
              @click="backToBoard"
            >✕</span>
          </template>
          <span
            v-if="!drillIndustry"
            style="cursor:pointer;color:#999;margin-left:4px;font-size:11px;"
            :title="viewMode === 'board' ? '切换为个股全量视图' : '切换为板块视图'"
            @click="toggleAllStocks"
          >{{ viewMode === 'board' ? '▸ 全量个股' : '▸ 板块视图' }}</span>
        </div>
      </div>

      <div class="hm-tabs" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <div
          v-for="tab in MARKET_TABS"
          :key="tab.value"
          class="hm-tab"
          :class="{ active: activeMarket === tab.value }"
          :style="tabStyle(activeMarket === tab.value)"
          @click="switchMarket(tab.value)"
        >{{ tab.label }}</div>
      </div>

      <div class="hm-legend" style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <span
          v-for="l in LEGEND"
          :key="l.label"
          class="hm-leg-item"
          style="display:inline-flex;align-items:center;gap:4px;font-size:11px;color:#777;"
        >
          <i :style="{ background: l.color, width: '10px', height: '10px', borderRadius: '2px', display: 'inline-block', border: '1px solid rgba(0,0,0,0.08)' }" />{{ l.label }}
        </span>
      </div>

      <div class="hm-meta" style="display:flex;align-items:center;gap:10px;margin-left:auto;">
        <span class="hm-date" style="font-size:12px;color:#666;font-variant-numeric:tabular-nums;">{{ tradeDate }}</span>
        <el-button
          :icon="Refresh"
          circle
          size="small"
          :loading="loading"
          @click="fetchData"
        />
      </div>
    </div>

    <!-- 图表区域（撑满剩余高度） -->
    <div
      ref="bodyRef"
      class="hm-body"
      style="flex:1;min-height:0;position:relative;background:#f5f7fb;overflow:hidden;"
    >
      <div v-if="loading && !hasData" class="hm-state" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;">
        <el-skeleton :rows="8" animated style="padding:24px;background:transparent" />
      </div>
      <div v-else-if="!hasData" class="hm-state" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;">
        <el-empty description="暂无数据，请先同步股票行情" :image-size="72" />
      </div>
      <div v-show="hasData" ref="chartRef" class="hm-canvas" style="position:absolute;inset:0;" />
      <div v-if="loading && hasData" class="hm-loading-mask" style="position:absolute;inset:0;background:rgba(255,255,255,0.55);display:flex;align-items:center;justify-content:center;z-index:10;">
        <el-icon class="is-loading" size="26" color="#aaa"><Loading /></el-icon>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
  import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
  import { Refresh, Loading } from '@element-plus/icons-vue'
  import { useSettingStore } from '@/store/modules/setting'
  import { storeToRefs } from 'pinia'
  import { echarts } from '@/plugins/echarts'
  import request from '@/utils/http'

  // ── 市场选项卡 ──────────────────────────────────────────────────
  const MARKET_TABS = [
    { label: 'A股全部', value: 'all' },
    { label: '上证A股', value: 'sh'  },
    { label: '深证A股', value: 'sz'  },
    { label: '科创板',  value: 'kcb' },
    { label: '创业板',  value: 'cyb' },
    { label: '北交所',  value: 'bj'  },
  ]

  const activeMarket = ref('all')

  const switchMarket = (val: string) => {
    if (activeMarket.value === val || loading.value) return
    activeMarket.value = val
    drillIndustry.value = null
    viewMode.value = 'board'
    fetchData()
  }

  const tabStyle = (active: boolean): Record<string, string> => ({
    padding: '4px 12px',
    borderRadius: '16px',
    fontSize: '12px',
    lineHeight: '1.5',
    cursor: 'pointer',
    userSelect: 'none',
    whiteSpace: 'nowrap',
    transition: 'all 0.18s',
    border: active ? '1px solid #3b82f6' : '1px solid #d9dbe3',
    color: active ? '#2563eb' : '#666',
    background: active ? '#eaf1ff' : '#fff',
    fontWeight: active ? '600' : '400',
  })

  // ── 颜色（A股红涨绿跌）────────────────────────────────────────────
  const getColor = (pct: number): string => {
    if (pct >= 9)   return '#820014'
    if (pct >= 7)   return '#a8071a'
    if (pct >= 5)   return '#cf1322'
    if (pct >= 3)   return '#e84749'
    if (pct >= 1)   return '#f37370'
    if (pct > 0)    return '#c0524e'
    if (pct === 0)  return '#444'
    if (pct > -1)   return '#3b7a45'
    if (pct > -3)   return '#237a2e'
    if (pct > -5)   return '#135200'
    if (pct > -7)   return '#092b00'
    return '#03140a'
  }

  const LEGEND = [
    { label: '大涨', color: '#cf1322' },
    { label: '上涨', color: '#f37370' },
    { label: '平盘', color: '#444' },
    { label: '下跌', color: '#3b7a45' },
    { label: '大跌', color: '#135200' },
  ]

  // ── 数据 ─────────────────────────────────────────────────────────
  interface StockNode { name: string; ts_code: string; value: number; pct_chg: number; close?: number | null }
  interface IndustryGroup { name: string; children: StockNode[] }
  interface HeatmapResponse { trade_date: string; groups: IndustryGroup[] }

  const rawData  = ref<IndustryGroup[]>([])
  const loading  = ref(false)
  const tradeDate = ref('')
  const hasData  = computed(() => rawData.value.length > 0)

  // ── 视图模式 ──────────────────────────────────────────────────────
  // board：只显示板块；stock：显示全部个股；drillIndustry 不空时只显示该板块内个股
  type ViewMode = 'board' | 'stock'
  const viewMode = ref<ViewMode>('board')
  const drillIndustry = ref<string | null>(null)

  // 面包屑：根 > (市场) > (板块)
  const marketLabel = computed(() => MARKET_TABS.find(t => t.value === activeMarket.value)?.label ?? 'A股全部')
  const breadcrumb = computed(() => {
    const parts: string[] = [marketLabel.value]
    if (drillIndustry.value) parts.push(drillIndustry.value)
    return parts
  })

  const drillInto = (industry: string) => {
    drillIndustry.value = industry
    viewMode.value = 'stock'
    nextTick(() => renderChart())
  }
  const backToBoard = () => {
    drillIndustry.value = null
    viewMode.value = 'board'
    nextTick(() => renderChart())
  }
  const toggleAllStocks = () => {
    drillIndustry.value = null
    viewMode.value = viewMode.value === 'stock' ? 'board' : 'stock'
    nextTick(() => renderChart())
  }

  // ── ECharts ───────────────────────────────────────────────────────
  const chartRef = ref<HTMLElement>()
  const bodyRef  = ref<HTMLElement>()
  let chart: echarts.ECharts | null = null
  let ro: ResizeObserver | null = null

  const { isDark } = storeToRefs(useSettingStore())

  // 板块/下钻模式共用的大号标签配置
  const bigLabelCfg = (fontSize = 14) => ({
    show: true,
    color: '#fff',
    fontSize,
    fontWeight: 'bold' as const,
    align: 'center' as const,
    verticalAlign: 'middle' as const,
    overflow: 'truncate' as const,
    textShadowColor: 'rgba(0,0,0,0.55)',
    textShadowBlur: 4,
    formatter: (params: any) => {
      const node = params.data
      if (!node || node.pct_chg == null) return node?.name ?? ''
      const pct = Number(node.pct_chg)
      const sign = pct >= 0 ? '+' : ''
      return `${node.name}\n${sign}${pct.toFixed(2)}%`
    },
  })

  const buildLevels = (boardMode: boolean, drilled: boolean, gapClr: string) => {
    // 板块模式 / 下钻模式：只有一层叶子节点，展示大号居中 label
    if (boardMode || drilled) {
      return [
        { // levels[0]: 虚拟根
          itemStyle: { borderWidth: 0, gapWidth: 0 },
          label: { show: false },
          upperLabel: { show: false },
        },
        { // levels[1]: 叶子节点（板块 or 个股）
          itemStyle: { borderWidth: 2, borderColor: gapClr, gapWidth: 2 },
          emphasis: {
            label: { show: true },
            itemStyle: { borderColor: '#fff', borderWidth: 3 },
          },
          label: bigLabelCfg(boardMode ? 15 : 12),
          upperLabel: { show: false },
        },
      ]
    }
    // 全量个股模式：行业 upperLabel + 个股 label
    return [
      { // levels[0]: 虚拟根
        itemStyle: { borderWidth: 0, gapWidth: 0 },
        label: { show: false },
        upperLabel: { show: false },
      },
      { // levels[1]: 行业层
        itemStyle: { borderWidth: 4, borderColor: gapClr, gapWidth: 4 },
        emphasis: { upperLabel: { show: true }, itemStyle: { borderWidth: 4 } },
        upperLabel: {
          show: true,
          height: 22,
          color: '#fff',
          fontSize: 12,
          fontWeight: 'bold',
          align: 'left',
          verticalAlign: 'middle',
          padding: [0, 6, 0, 6],
          overflow: 'truncate',
          backgroundColor: 'rgba(0,0,0,0.45)',
          textShadowColor: 'rgba(0,0,0,0.55)',
          textShadowBlur: 4,
          formatter: (params: any) => {
            const name = String(params.name ?? params.data?.name ?? '')
            const pct = Number(params.data?.pct_chg ?? 0)
            const sign = pct >= 0 ? '+' : ''
            return `${name}  ${sign}${pct.toFixed(2)}%`
          },
        },
        label: { show: false },
      },
      { // levels[2]: 个股层
        itemStyle: { borderWidth: 1, borderColor: gapClr, gapWidth: 1 },
        emphasis: { label: { show: true }, itemStyle: { borderColor: '#fff', borderWidth: 2 } },
        label: bigLabelCfg(11),
        upperLabel: { show: false },
      },
    ]
  }

  const buildOptions = (data: IndustryGroup[]) => {
    const BG      = isDark.value ? '#1a1c28' : 'transparent'
    const GAP_CLR = isDark.value ? '#1a1c28' : '#e8eaf2'

    // 为每个板块计算加权数据 + peers
    const enriched = data.map((group) => {
      const totalMv = group.children.reduce((s, c) => s + c.value, 0)
      const wPct = totalMv > 0
        ? group.children.reduce((s, c) => s + c.pct_chg * c.value, 0) / totalMv
        : 0
      const peers = [...group.children].sort((a, b) => b.pct_chg - a.pct_chg)
      return { group, totalMv, wPct: +wPct.toFixed(2), peers }
    })

    // 根据视图模式生成 seriesData
    let seriesData: any[]
    const isBoardMode = viewMode.value === 'board'
    const isDrilled   = viewMode.value === 'stock' && drillIndustry.value

    if (isBoardMode) {
      // 板块级：每个板块一个叶子节点，无 children
      seriesData = enriched.map(({ group, totalMv, wPct, peers }) => ({
        name: group.name,
        value: totalMv,
        pct_chg: wPct,
        industry: group.name,
        peers,
        stockCount: group.children.length,
        itemStyle: { color: getColor(wPct) },
      }))
    } else if (isDrilled) {
      // 下钻：只展开当前板块内的个股
      const target = enriched.find(e => e.group.name === drillIndustry.value)
      if (target) {
        seriesData = target.group.children.map((s) => ({
          name: s.name,
          value: s.value,
          pct_chg: s.pct_chg,
          ts_code: s.ts_code,
          close: s.close ?? null,
          industry: target.group.name,
          peers: target.peers,
          itemStyle: { color: getColor(s.pct_chg) },
        }))
      } else {
        seriesData = []
      }
    } else {
      // 个股全量：行业分组 + 个股子节点
      seriesData = enriched.map(({ group, totalMv, wPct, peers }) => ({
        name: group.name,
        value: totalMv,
        pct_chg: wPct,
        industry: group.name,
        peers,
        itemStyle: { color: getColor(wPct) },
        children: group.children.map((s) => ({
          name: s.name,
          value: s.value,
          pct_chg: s.pct_chg,
          ts_code: s.ts_code,
          close: s.close ?? null,
          industry: group.name,
          peers,
          itemStyle: { color: getColor(s.pct_chg) },
        }))
      }))
    }

    const fmtPct = (p: number | null | undefined) => {
      if (p == null) return '-'
      const s = p >= 0 ? '+' : ''
      return `${s}${p.toFixed(2)}%`
    }
    const pctColor = (p: number | null | undefined) => {
      if (p == null) return '#888'
      return p >= 0 ? '#f37370' : '#5fbf6e'
    }

    return {
      backgroundColor: BG,
      tooltip: {
        trigger: 'item',
        enterable: true,         // 鼠标可进入 tooltip → 滚动 peers 表格
        confine: true,           // 限制在图表区域内，避免超出
        hideDelay: 200,          // 鼠标离开后 200ms 才隐藏，给进入表格留时间
        backgroundColor: 'rgba(20,22,30,0.97)',
        borderColor: '#2a2d38',
        borderWidth: 1,
        padding: 0,
        extraCssText: 'border-radius:6px; box-shadow:0 8px 24px rgba(0,0,0,0.45); overflow:hidden;',
        textStyle: { color: '#eee', fontSize: 12 },
        formatter: (params: any) => {
          const d = params.data
          if (!d) return ''

          const peers: StockNode[] = d.peers || []
          const isIndustry = !d.ts_code
          const topPeers = peers.slice(0, 20)

          const rows = topPeers.map((p) => {
            const isSelf = !isIndustry && p.ts_code === d.ts_code
            const bg = isSelf ? 'background:rgba(255,255,255,0.08);' : ''
            const close = p.close != null ? p.close.toFixed(2) : '-'
            return `<tr style="${bg}">
              <td style="padding:5px 12px;color:#ddd;font-size:12px;white-space:nowrap">${p.name}</td>
              <td style="padding:5px 12px;color:#ccc;font-size:12px;text-align:right;font-variant-numeric:tabular-nums">${close}</td>
              <td style="padding:5px 12px;color:${pctColor(p.pct_chg)};font-size:12px;text-align:right;font-weight:600;font-variant-numeric:tabular-nums">${fmtPct(p.pct_chg)}</td>
            </tr>`
          }).join('')

          // 头部：行业节点 VS 个股节点
          let head: string
          if (isIndustry) {
            const mv = d.value ? `${(d.value / 10000).toFixed(1)}亿` : '-'
            const clickHint = viewMode.value === 'board'
              ? `<div style="font-size:11px;color:#4a9eff;margin-top:4px">▸ 点击下钻查看成分股</div>`
              : ''
            head = `<div style="padding:10px 14px 8px;border-bottom:1px solid rgba(255,255,255,0.08)">
              <div style="display:flex;align-items:baseline;justify-content:space-between;gap:12px">
                <span style="font-size:15px;font-weight:700;color:#fff">${d.name}</span>
                <span style="font-size:13px;font-weight:700;color:${pctColor(d.pct_chg)};font-variant-numeric:tabular-nums">${fmtPct(d.pct_chg)}</span>
              </div>
              <div style="font-size:11px;color:#888;margin-top:4px">板块加权 · 总市值 ${mv} · 含 ${peers.length} 只个股</div>
              ${clickHint}
            </div>`
          } else {
            const closeStr = d.close != null ? d.close.toFixed(2) : '-'
            head = `<div style="padding:8px 14px;background:rgba(255,255,255,0.06);border-bottom:1px solid rgba(255,255,255,0.08);font-size:11px;color:#aaa">
                ${d.industry ?? ''} <span style="color:#666">·</span> <span style="color:#888">${d.ts_code}</span>
              </div>
              <div style="padding:10px 14px 8px;display:flex;align-items:baseline;justify-content:space-between;gap:12px;border-bottom:1px solid rgba(255,255,255,0.08)">
                <span style="font-size:15px;font-weight:700;color:#fff">${d.name}</span>
                <span style="font-size:14px;color:#ccc;font-variant-numeric:tabular-nums">${closeStr}</span>
                <span style="font-size:13px;font-weight:700;color:${pctColor(d.pct_chg)};font-variant-numeric:tabular-nums">${fmtPct(d.pct_chg)}</span>
              </div>`
          }

          const tableHeader = isIndustry
            ? '板块成分股'
            : '同板块'

          const footer = peers.length > topPeers.length
            ? `<div style="padding:5px 12px;color:#666;font-size:10px;text-align:center;border-top:1px solid rgba(255,255,255,0.06)">显示涨幅 TOP ${topPeers.length}，共 ${peers.length} 只</div>`
            : ''

          return `<div style="min-width:300px;max-height:560px;display:flex;flex-direction:column">
            ${head}
            <div style="max-height:400px;overflow-y:auto">
              <table style="width:100%;border-collapse:collapse">
                <thead>
                  <tr style="background:rgba(20,22,30,0.97);position:sticky;top:0">
                    <th style="padding:5px 12px;color:#888;font-size:10px;font-weight:500;text-align:left">${tableHeader}</th>
                    <th style="padding:5px 12px;color:#888;font-size:10px;font-weight:500;text-align:right">现价</th>
                    <th style="padding:5px 12px;color:#888;font-size:10px;font-weight:500;text-align:right">涨跌幅</th>
                  </tr>
                </thead>
                <tbody>${rows}</tbody>
              </table>
            </div>
            ${footer}
          </div>`
        }
      },
      series: [{
        type: 'treemap',
        data: seriesData,
        width: '100%', height: '100%',
        top: 0, left: 0, right: 0, bottom: 0,
        roam: false,
        nodeClick: false,  // 禁用原生 drilldown，自己处理 click
        squareRatio: 0.5 * (1 + Math.sqrt(5)),
        drillDownIcon: '',
        breadcrumb: { show: false },
        itemStyle: { borderWidth: 1, borderColor: GAP_CLR, gapWidth: 1 },
        emphasis: {
          itemStyle: {
            borderColor: '#fff',
            borderWidth: 2,
          },
          label: { show: true },
          upperLabel: { show: true },
        },
        label: {
          show: false,
          position: 'inside',
          align: 'center',
          verticalAlign: 'middle',
          overflow: 'truncate',
          color: '#fff',
          fontSize: 11,
          fontWeight: 'bold',
          textShadowColor: 'rgba(0,0,0,0.55)',
          textShadowBlur: 4,
          formatter: (params: any) => {
            const node = params.data
            if (!node || node.pct_chg == null) return node?.name ?? ''
            const pct = Number(node.pct_chg)
            const sign = pct >= 0 ? '+' : ''
            return `${node.name}\n${sign}${pct.toFixed(2)}%`
          },
        },
        upperLabel: {
          show: false,
          height: 26,
          align: 'center',
          verticalAlign: 'middle',
          overflow: 'truncate',
          color: '#fff',
          fontSize: 12,
          fontWeight: 'bold',
          textShadowColor: 'rgba(0,0,0,0.55)',
          textShadowBlur: 4,
          backgroundColor: 'rgba(0,0,0,0.3)',
          formatter: (params: any) => {
            const name = params.name ?? params.data?.name ?? ''
            const pct = Number(params.data?.pct_chg ?? 0)
            const sign = pct >= 0 ? '+' : ''
            return `${name}  ${sign}${pct.toFixed(2)}%`
          },
        },
        levels: buildLevels(isBoardMode, !!isDrilled, GAP_CLR)
      }]
    }
  }

  const renderChart = () => {
    if (!chartRef.value) return
    if (!chart) {
      chart = echarts.init(chartRef.value, null, { renderer: 'canvas' })
      chart.on('click', (params: any) => {
        const d = params?.data
        if (!d) return
        // 板块级 → 点击板块下钻
        if (viewMode.value === 'board' && !d.ts_code) {
          drillInto(d.name)
        }
      })
    }
    chart.setOption(buildOptions(rawData.value), true)
    chart.resize()
  }

  // ── 数据 ─────────────────────────────────────────────────────────
  const fetchData = async () => {
    loading.value = true
    try {
      const res = await request.get<HeatmapResponse>({
        url: '/api/v1/market/industry-heatmap',
        params: { market: activeMarket.value }
      })
      if (res?.groups?.length) {
        rawData.value = res.groups
        tradeDate.value = res.trade_date ?? ''
        await nextTick()
        renderChart()
      }
    } catch (e) {
      console.error('热力图加载失败', e)
    } finally {
      loading.value = false
    }
  }

  watch(isDark, () => { if (chart && hasData.value) renderChart() })

  let resizeTimer: ReturnType<typeof setTimeout> | null = null
  const doResize = () => {
    if (resizeTimer) clearTimeout(resizeTimer)
    resizeTimer = setTimeout(() => chart?.resize(), 80)
  }

  onMounted(() => {
    fetchData()
    window.addEventListener('resize', doResize)
    if (bodyRef.value && typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(doResize)
      ro.observe(bodyRef.value)
    }
  })
  onBeforeUnmount(() => {
    window.removeEventListener('resize', doResize)
    if (ro) { ro.disconnect(); ro = null }
    chart?.dispose(); chart = null
  })
</script>

<style lang="scss" scoped>
  .sector-heatmap {
    display: flex;
    flex-direction: column;
    width: 100%;
    flex: 1;
    min-height: 720px;
    height: calc(100vh - 220px);
    overflow: hidden;

    // ── 紧凑工具栏（标题 + tabs + legend + meta） ─────────────────
    .hm-toolbar {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px 16px;
      padding: 14px 18px;
      border-bottom: 1px solid rgba(0, 0, 0, 0.08);
      flex: none;

      .hm-title {
        display: flex;
        align-items: baseline;
        gap: 10px;
        min-width: 0;
        margin-right: auto;

        h4 {
          font-size: 15px;
          font-weight: 600;
          margin: 0;
          color: #111827;
          white-space: nowrap;
        }
        .hm-sub {
          font-size: 12px;
          color: #777;
          white-space: nowrap;
        }
      }

      .hm-tabs {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;

        .hm-tab {
          padding: 4px 12px;
          border-radius: 16px;
          font-size: 12px;
          line-height: 1.5;
          cursor: pointer;
          user-select: none;
          border: 1px solid #d9dbe3;
          color: #666;
          background: #fff;
          transition: all 0.18s;
          white-space: nowrap;

          &:hover {
            border-color: #89b7ff;
            color: #2563eb;
          }
          &.active {
            background: #eaf1ff;
            border-color: #3b82f6;
            color: #2563eb;
            font-weight: 600;
          }
        }
      }

      .hm-legend {
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;

        .hm-leg-item {
          display: flex;
          align-items: center;
          gap: 4px;
          font-size: 11px;
          color: #777;

          i {
            display: inline-block;
            width: 10px;
            height: 10px;
            border-radius: 2px;
            flex-shrink: 0;
            border: 1px solid rgba(0, 0, 0, 0.08);
          }
        }
      }

      .hm-meta {
        display: flex;
        align-items: center;
        gap: 10px;
        margin-left: auto;

        .hm-date {
          font-size: 12px;
          color: #666;
          font-variant-numeric: tabular-nums;
        }
      }
    }

    // ── 图表容器（flex: 1 自适应撑满） ──────────────────────────
    .hm-body {
      flex: 1;
      min-height: 0;
      position: relative;
      background: var(--art-bg-2, #f5f7fb);
      overflow: hidden;

      .hm-state {
        position: absolute;
        inset: 0;
        display: flex;
        align-items: center;
        justify-content: center;
      }

      .hm-canvas {
        position: absolute;
        inset: 0;
      }

      .hm-loading-mask {
        position: absolute;
        inset: 0;
        background: rgba(255, 255, 255, 0.55);
        display: flex;
        align-items: center;
        justify-content: center;
        z-index: 10;
      }
    }
  }

  // 响应式：窄屏时标题隐藏副标题，tab/legend 换行
  @media (max-width: 1100px) {
    .sector-heatmap .hm-toolbar .hm-title .hm-sub { display: none; }
  }
  @media (max-width: 820px) {
    .sector-heatmap .hm-toolbar .hm-legend { display: none; }
  }
</style>
