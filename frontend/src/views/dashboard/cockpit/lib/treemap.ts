export interface CloudStock {
  name: string
  ts_code: string
  value: number
  pct_chg: number
  close?: number | null
}

export interface CloudSubIndustry {
  name: string
  children: CloudStock[]
}

export interface RectBox {
  x: number
  y: number
  w: number
  h: number
}

export interface LaidOutStock extends RectBox {
  stock: CloudStock
  subIndustry: string
  primaryIndustry: string
  peers: CloudStock[]
}

export interface LaidOutGroup extends RectBox {
  name: string
  level: 1 | 2
  pct_chg: number
  totalMv: number
  upCount: number
  downCount: number
  flatCount: number
  headerH: number
  peers: CloudStock[]
}

// Tushare 细分行业 → 大类一级行业映射（仿大盘云图三级结构：主行业 → 子行业 → 个股）
const SUB_TO_PRIMARY: Record<string, string> = {
  // 电子
  半导体: '电子',
  元器件: '电子',
  消费电子: '电子',
  光学光电: '电子',
  电子化学品: '电子',
  其他电子: '电子',
  电子制造: '电子',
  // 银行
  银行: '银行',
  // 非银金融
  证券: '非银金融',
  保险: '非银金融',
  多元金融: '非银金融',
  // 通信
  通信设备: '通信',
  电信运营: '通信',
  通信服务: '通信',
  // 电力设备
  电气设备: '电力设备',
  电池: '电力设备',
  电网设备: '电力设备',
  光伏设备: '电力设备',
  风电设备: '电力设备',
  新型电力: '电力设备',
  电源设备: '电力设备',
  // 机械设备
  专用机械: '机械设备',
  工程机械: '机械设备',
  通用设备: '机械设备',
  仪器仪表: '机械设备',
  电器仪表: '机械设备',
  机械基件: '机械设备',
  机床制造: '机械设备',
  农用机械: '机械设备',
  铁路设备: '机械设备',
  轻工机械: '机械设备',
  化工机械: '机械设备',
  // 计算机
  软件服务: '计算机',
  IT设备: '计算机',
  计算机设备: '计算机',
  互联网: '计算机',
  // 汽车
  汽车整车: '汽车',
  汽车配件: '汽车',
  汽车服务: '汽车',
  摩托车: '汽车',
  // 医药生物
  化学制药: '医药生物',
  医疗保健: '医药生物',
  生物制药: '医药生物',
  中成药: '医药生物',
  医药商业: '医药生物',
  中药: '医药生物',
  医疗器械: '医药生物',
  // 基础化工
  化工原料: '基础化工',
  化学制品: '基础化工',
  农药化肥: '基础化工',
  农化制品: '基础化工',
  塑料: '基础化工',
  橡胶: '基础化工',
  染料涂料: '基础化工',
  化纤: '基础化工',
  玻璃: '基础化工',
  玻纤: '基础化工',
  日用化工: '基础化工',
  石油加工: '基础化工',
  // 有色金属
  铜: '有色金属',
  铝: '有色金属',
  小金属: '有色金属',
  黄金: '有色金属',
  铅锌: '有色金属',
  稀有金属: '有色金属',
  金属新材料: '有色金属',
  有色: '有色金属',
  稀土: '有色金属',
  // 食品饮料
  白酒: '食品饮料',
  食品: '食品饮料',
  饮料: '食品饮料',
  乳制品: '食品饮料',
  啤酒: '食品饮料',
  红黄酒: '食品饮料',
  葡萄酒: '食品饮料',
  软饮料: '食品饮料',
  // 公用事业
  水力发电: '公用事业',
  火力发电: '公用事业',
  供气供热: '公用事业',
  环境保护: '公用事业',
  环保: '公用事业',
  燃气: '公用事业',
  水务: '公用事业',
  // 煤炭 & 石油石化
  煤炭开采: '煤炭',
  焦炭加工: '煤炭',
  石油开采: '石油石化',
  石油贸易: '石油石化',
  // 交通运输
  航空: '交通运输',
  水运: '交通运输',
  港口: '交通运输',
  仓储物流: '交通运输',
  路桥: '交通运输',
  空运: '交通运输',
  机场: '交通运输',
  铁路: '交通运输',
  公路: '交通运输',
  公交: '交通运输',
  // 家用电器
  家用电器: '家用电器',
  白色家电: '家用电器',
  视听器材: '家用电器',
  // 建筑与建材
  建筑工程: '建筑装饰',
  装修装饰: '建筑装饰',
  建筑施工: '建筑装饰',
  工程安装: '建筑装饰',
  水泥: '建筑材料',
  陶瓷: '建筑材料',
  其他建材: '建筑材料',
  // 房地产
  全国地产: '房地产',
  区域地产: '房地产',
  园区开发: '房地产',
  房产服务: '房地产',
  房地产: '房地产',
  // 农林牧渔
  农业综合: '农林牧渔',
  种植业: '农林牧渔',
  渔业: '农林牧渔',
  林业: '农林牧渔',
  饲料: '农林牧渔',
  畜牧业: '农林牧渔',
  // 传媒
  影视音像: '传媒',
  出版业: '传媒',
  广告包装: '传媒',
  传媒娱乐: '传媒',
  文教休闲: '传媒',
  // 商贸零售
  商品城: '商贸零售',
  超市连锁: '商贸零售',
  百货: '商贸零售',
  贸易: '商贸零售',
  批发业: '商贸零售',
  // 纺织服饰
  服饰: '纺织服饰',
  纺织: '纺织服饰',
  纺织机械: '纺织服饰',
  // 轻工制造
  造纸: '轻工制造',
  家居用品: '轻工制造',
  家具: '轻工制造',
  包装印刷: '轻工制造',
  // 钢铁
  普钢: '钢铁',
  特钢: '钢铁',
  钢加工: '钢铁',
  // 国防军工
  航空航天: '国防军工',
  船舶: '国防军工',
  兵器兵装: '国防军工',
  // 旅游酒店
  旅游景点: '社会服务',
  旅游服务: '社会服务',
  酒店餐饮: '社会服务',
  // 综合
  综合类: '综合',
}

export function getPrimaryIndustry(sub: string): string {
  return SUB_TO_PRIMARY[sub] || sub
}

/** 金融红绿渐变色板（贴近大盘云图饱满度） */
export function getCloudColor(pct: number): string {
  if (pct >= 7) return '#a81c24'
  if (pct >= 5) return '#c92a2a'
  if (pct >= 3) return '#c23b3b'
  if (pct >= 1.5) return '#aa4242'
  if (pct > 0.2) return '#8d3e42'
  if (pct > 0) return '#75383e'
  if (pct === 0) return '#3a3f4b'
  if (pct > -0.2) return '#27593c'
  if (pct > -1.5) return '#24663f'
  if (pct > -3) return '#1a5c35'
  if (pct > -5) return '#144c2b'
  if (pct > -7) return '#0f3c22'
  return '#0a2d18'
}

interface WeightedNode<T> {
  weight: number
  payload: T
}

/**
 * Bruls / Shneiderman Squarified Treemap 算法：
 * 保证所有矩形尽量接近正方形，不会出现细长扁条。
 */
function squarify<T>(nodes: WeightedNode<T>[], rect: RectBox): Array<RectBox & { payload: T }> {
  const result: Array<RectBox & { payload: T }> = []
  const positive = nodes
    .filter((n) => n.weight > 0)
    .sort((a, b) => b.weight - a.weight)
  if (!positive.length || rect.w <= 0 || rect.h <= 0) return result

  const totalWeight = positive.reduce((s, n) => s + n.weight, 0)
  const totalArea = rect.w * rect.h
  const scale = totalArea / totalWeight

  const areas = positive.map((n) => ({
    area: n.weight * scale,
    payload: n.payload,
  }))

  let x = rect.x
  let y = rect.y
  let w = rect.w
  let h = rect.h

  const worst = (row: Array<{ area: number }>, side: number): number => {
    if (!row.length || side <= 0) return Infinity
    let sum = 0
    let maxA = 0
    let minA = Infinity
    for (const item of row) {
      sum += item.area
      if (item.area > maxA) maxA = item.area
      if (item.area < minA) minA = item.area
    }
    if (minA <= 0) return Infinity
    const s2 = sum * sum
    const w2 = side * side
    return Math.max((w2 * maxA) / s2, s2 / (w2 * minA))
  }

  const layoutRow = (row: Array<{ area: number; payload: T }>) => {
    const sum = row.reduce((s, r) => s + r.area, 0)
    if (w >= h) {
      // 沿左侧放一竖列
      const colW = h > 0 ? sum / h : 0
      let cy = y
      for (const item of row) {
        const ih = colW > 0 ? item.area / colW : 0
        result.push({ x, y: cy, w: colW, h: ih, payload: item.payload })
        cy += ih
      }
      x += colW
      w -= colW
    } else {
      // 沿顶部放一横排
      const rowH = w > 0 ? sum / w : 0
      let cx = x
      for (const item of row) {
        const iw = rowH > 0 ? item.area / rowH : 0
        result.push({ x: cx, y, w: iw, h: rowH, payload: item.payload })
        cx += iw
      }
      y += rowH
      h -= rowH
    }
  }

  let row: Array<{ area: number; payload: T }> = []
  let idx = 0
  while (idx < areas.length) {
    const side = Math.min(w, h)
    const candidate = areas[idx]
    const nextRow = [...row, candidate]
    if (!row.length || worst(nextRow, side) <= worst(row, side)) {
      row = nextRow
      idx++
    } else {
      layoutRow(row)
      row = []
    }
  }
  if (row.length) layoutRow(row)

  return result
}

function calcStats(stocks: CloudStock[]) {
  let totalMv = 0
  let weightedSum = 0
  let upCount = 0
  let downCount = 0
  let flatCount = 0
  for (const s of stocks) {
    const mv = Math.max(s.value || 0, 1)
    totalMv += mv
    weightedSum += (s.pct_chg || 0) * mv
    if (s.pct_chg > 0) upCount++
    else if (s.pct_chg < 0) downCount++
    else flatCount++
  }
  return {
    totalMv,
    pct_chg: totalMv > 0 ? +(weightedSum / totalMv).toFixed(2) : 0,
    upCount,
    downCount,
    flatCount,
    peers: [...stocks].sort((a, b) => b.pct_chg - a.pct_chg),
  }
}

export interface CloudLayoutOutput {
  primaryGroups: LaidOutGroup[]
  subGroups: LaidOutGroup[]
  stocks: LaidOutStock[]
}

export function buildCloudLayout(
  rawGroups: CloudSubIndustry[],
  viewport: RectBox,
  options: { mode: 'stock' | 'board'; drillPrimary: string | null }
): CloudLayoutOutput {
  const primaryGroups: LaidOutGroup[] = []
  const subGroups: LaidOutGroup[] = []
  const stocks: LaidOutStock[] = []

  if (!rawGroups.length || viewport.w <= 10 || viewport.h <= 10) {
    return { primaryGroups, subGroups, stocks }
  }

  // 聚合主行业 -> 子行业
  const primaryMap = new Map<string, CloudSubIndustry[]>()
  for (const sub of rawGroups) {
    if (!sub.children.length) continue
    const pName = getPrimaryIndustry(sub.name)
    if (options.drillPrimary && pName !== options.drillPrimary && sub.name !== options.drillPrimary) {
      continue
    }
    const list = primaryMap.get(pName) || []
    list.push(sub)
    primaryMap.set(pName, list)
  }

  if (options.mode === 'board' && !options.drillPrimary) {
    // 行业汇总模式：按子行业（或单层行业）直接平铺
    const boardNodes = rawGroups
      .filter((g) => g.children.length > 0)
      .map((g) => {
        const st = calcStats(g.children)
        return {
          weight: st.totalMv,
          payload: { name: g.name, stats: st, children: g.children },
        }
      })
    for (const r of squarify(boardNodes, viewport)) {
      const { name, stats } = r.payload
      subGroups.push({
        x: r.x,
        y: r.y,
        w: r.w,
        h: r.h,
        name,
        level: 2,
        pct_chg: stats.pct_chg,
        totalMv: stats.totalMv,
        upCount: stats.upCount,
        downCount: stats.downCount,
        flatCount: stats.flatCount,
        headerH: 0,
        peers: stats.peers,
      })
    }
    return { primaryGroups, subGroups, stocks }
  }

  // 三级（或下钻）个股云图布局
  const primaryNodes = Array.from(primaryMap.entries()).map(([pName, subs]) => {
    const allStocks = subs.flatMap((s) => s.children)
    const stats = calcStats(allStocks)
    return {
      weight: stats.totalMv,
      payload: { pName, subs, stats },
    }
  })

  const pRects = squarify(primaryNodes, viewport)
  for (const pr of pRects) {
    const { pName, subs, stats } = pr.payload
    const pHeaderH = pr.h > 56 && pr.w > 54 ? 20 : 0
    primaryGroups.push({
      x: pr.x,
      y: pr.y,
      w: pr.w,
      h: pr.h,
      name: pName,
      level: 1,
      pct_chg: stats.pct_chg,
      totalMv: stats.totalMv,
      upCount: stats.upCount,
      downCount: stats.downCount,
      flatCount: stats.flatCount,
      headerH: pHeaderH,
      peers: stats.peers,
    })

    const innerRect: RectBox = {
      x: pr.x + 1,
      y: pr.y + pHeaderH,
      w: Math.max(0, pr.w - 2),
      h: Math.max(0, pr.h - pHeaderH - 1),
    }

    // 只有一个同名子行业（如 银行 -> 银行），省去二级标题条把空间全留给个股
    const singleSameSub = subs.length === 1 && subs[0].name === pName
    if (singleSameSub) {
      const sub = subs[0]
      const stockNodes = sub.children.map((s) => ({
        weight: Math.max(s.value || 0, 1),
        payload: s,
      }))
      for (const sr of squarify(stockNodes, innerRect)) {
        stocks.push({
          x: sr.x,
          y: sr.y,
          w: sr.w,
          h: sr.h,
          stock: sr.payload,
          subIndustry: sub.name,
          primaryIndustry: pName,
          peers: stats.peers,
        })
      }
    } else {
      const subNodes = subs.map((sub) => {
        const subStats = calcStats(sub.children)
        return {
          weight: subStats.totalMv,
          payload: { sub, subStats },
        }
      })
      for (const sbr of squarify(subNodes, innerRect)) {
        const { sub, subStats } = sbr.payload
        const sHeaderH = sbr.h > 44 && sbr.w > 48 ? 17 : 0
        subGroups.push({
          x: sbr.x,
          y: sbr.y,
          w: sbr.w,
          h: sbr.h,
          name: sub.name,
          level: 2,
          pct_chg: subStats.pct_chg,
          totalMv: subStats.totalMv,
          upCount: subStats.upCount,
          downCount: subStats.downCount,
          flatCount: subStats.flatCount,
          headerH: sHeaderH,
          peers: subStats.peers,
        })

        const subInner: RectBox = {
          x: sbr.x + 1,
          y: sbr.y + sHeaderH,
          w: Math.max(0, sbr.w - 2),
          h: Math.max(0, sbr.h - sHeaderH - 1),
        }
        const stockNodes = sub.children.map((s) => ({
          weight: Math.max(s.value || 0, 1),
          payload: s,
        }))
        for (const sr of squarify(stockNodes, subInner)) {
          stocks.push({
            x: sr.x,
            y: sr.y,
            w: sr.w,
            h: sr.h,
            stock: sr.payload,
            subIndustry: sub.name,
            primaryIndustry: pName,
            peers: subStats.peers,
          })
        }
      }
    }
  }

  return { primaryGroups, subGroups, stocks }
}
