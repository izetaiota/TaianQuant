/**
 * 市场驾驶舱 — 演示数据生成器
 * 说明：以下面板 TaianQuant 暂无真实数据源，先用模拟数据 1:1 还原图二界面，
 * 后续可逐个替换为真实接口：板块资金流向 / 主力净流入 / 大宗商品 / 美债曲线 / 产业链。
 */

export interface Point {
  t: string
  p: number
}
export interface Series {
  points: Point[]
  base: number | null
}

// 确定性伪随机（同一 seed 每次刷新一致，避免闪烁）
function rng(seed: number) {
  let s = seed % 2147483647
  if (s <= 0) s += 2147483646
  return () => (s = (s * 16807) % 2147483647) / 2147483647
}

let seedCounter = 1
export function genSeries(base: number, n = 30, vol = 0.015, trend = 0, seed?: number): Series {
  const r = rng(seed ?? seedCounter++)
  const points: Point[] = []
  let p = base
  for (let i = 0; i < n; i++) {
    const drift = trend * base * (i / n)
    p = base + drift + (r() - 0.5) * 2 * base * vol * Math.sqrt(i + 1) * 0.35
    points.push({ t: String(i), p: +p.toFixed(3) })
  }
  return { points, base }
}

// ── 大宗商品 ────────────────────────────────────────────
export interface Commodity {
  code: string
  name: string
  price: number
  pct: number
  unit: string
  accent: string
  series: Series
}
export const COMMODITIES: Commodity[] = [
  { code: 'XAU', name: '黄金', price: 2418.6, pct: 0.72, unit: '$/oz', accent: '#f5c542' },
  { code: 'XAG', name: '白银', price: 28.94, pct: 1.35, unit: '$/oz', accent: '#cbd5e1' },
  { code: 'HG', name: '铜', price: 4.213, pct: -0.48, unit: '$/lb', accent: '#f97316' },
  { code: 'CL', name: '原油(WTI)', price: 78.35, pct: -1.12, unit: '$/bbl', accent: '#94a3b8' },
  { code: 'AU', name: '沪金', price: 558.2, pct: 0.64, unit: '¥/g', accent: '#fbbf24' },
  { code: 'BTC', name: 'BTC', price: 61240, pct: 2.18, unit: '$', accent: '#f59e0b' },
].map((c, i) => ({
  ...c,
  series: genSeries(c.price, 40, 0.012, c.pct / 100, 100 + i),
}))

// ── 美债收益率 ──────────────────────────────────────────
export interface Tenor {
  symbol: string
  label: string
  yield: number
  change: number
}
export const TREASURY: Tenor[] = [
  { symbol: 'US3M', label: '3月', yield: 5.38, change: -0.6 },
  { symbol: 'US6M', label: '6月', yield: 5.31, change: -0.8 },
  { symbol: 'US1Y', label: '1年', yield: 4.98, change: -1.2 },
  { symbol: 'US2Y', label: '2年', yield: 4.42, change: -2.1 },
  { symbol: 'US3Y', label: '3年', yield: 4.18, change: -2.4 },
  { symbol: 'US5Y', label: '5年', yield: 4.02, change: -2.0 },
  { symbol: 'US7Y', label: '7年', yield: 4.05, change: -1.6 },
  { symbol: 'US10Y', label: '10年', yield: 4.11, change: -1.3 },
  { symbol: 'US20Y', label: '20年', yield: 4.42, change: -0.9 },
  { symbol: 'US30Y', label: '30年', yield: 4.28, change: -0.7 },
]
// change 单位为 bp
export function treasuryHistCurves() {
  const years = [
    { year: '2021', color: '#34d399', shift: -3.4 },
    { year: '2023', color: '#22d3ee', shift: 0.6 },
    { year: '2025', color: '#818cf8', shift: 0.2 },
  ]
  return years.map((y) => ({
    date: y.year,
    color: y.color,
    ys: TREASURY.map((t) => Math.max(0.1, t.yield + y.shift + (Math.random() - 0.5) * 0.2)),
  }))
}

// ── 板块资金流向多线图 ─────────────────────────────────
export interface FlowLine {
  name: string
  color: string
  net: number // 当前累计净流入（亿）
  points: number[] // 分时累计净流入
}
const FLOW_SECTORS = [
  { name: '半导体', color: '#ef4444' },
  { name: '算力租赁', color: '#f59e0b' },
  { name: 'CPO', color: '#fbbf24' },
  { name: '证券', color: '#a3e635' },
  { name: '房地产', color: '#22c55e' },
  { name: '医药', color: '#22d3ee' },
  { name: '新能源', color: '#818cf8' },
  { name: '白酒', color: '#f472b6' },
]
export function genBoardFlow(): FlowLine[] {
  const N = 48
  return FLOW_SECTORS.map((s, i) => {
    const r = rng(200 + i)
    const target = (r() - 0.4) * 120 // 最终净流入
    const points: number[] = []
    let v = 0
    for (let k = 0; k < N; k++) {
      v += (target / N) + (r() - 0.5) * 6
      points.push(+v.toFixed(1))
    }
    return { name: s.name, color: s.color, net: +points[N - 1].toFixed(1), points }
  }).sort((a, b) => b.net - a.net)
}

// ── 主力净流入排行 ──────────────────────────────────────
export interface MoneyFlowRow {
  code: string
  name: string
  price: number
  pct: number
  net: number // 主力净额（万元）
  netRatio: number // 净占比 %
  amount: number // 成交额（千元）
  series: Series
}
const MF_NAMES = [
  ['贵州茅台', '600519'], ['宁德时代', '300750'], ['比亚迪', '002594'], ['东方财富', '300059'],
  ['中际旭创', '300308'], ['寒武纪', '688256'], ['工业富联', '601138'], ['立讯精密', '002475'],
  ['海光信息', '688041'], ['北方华创', '002371'], ['长江电力', '600900'], ['隆基绿能', '601012'],
  ['京东方A', '000725'], ['紫光国微', '002049'], ['韦尔股份', '603501'],
]
export function genMoneyFlow(): MoneyFlowRow[] {
  return MF_NAMES.map(([name, code], i) => {
    const r = rng(300 + i)
    const price = +(10 + r() * 300).toFixed(2)
    const pct = +((r() - 0.35) * 9).toFixed(2)
    const net = +((r() - 0.3) * 90000).toFixed(0)
    return {
      code, name, price, pct,
      net,
      netRatio: +((r() - 0.3) * 22).toFixed(1),
      amount: +(r() * 8_000_00).toFixed(0),
      series: genSeries(price, 30, 0.02, pct / 100, 300 + i),
    }
  }).sort((a, b) => b.net - a.net)
}

// ── 产业链上下游全景 ────────────────────────────────────
export interface ChainStock {
  code: string
  name: string
  tag: string
  pct: number
  price: number
  amount: number   // 成交额（万元）
  turnover: number // 换手率 %
  series: Series
}
export interface ChainSegment {
  stage: '上' | '中' | '下'
  name: string
  desc: string
  color: string
  stocks: ChainStock[]
}
export interface ChainBoardTag {
  name: string
  kind: 'industry' | 'concept'
  pct: number
  lead: string
}
export interface ChainNewsItem {
  id: string
  time: string
  content: string
}
export interface ChainDef {
  id: string
  name: string
  icon: string
  segments: ChainSegment[]
  tech: string[]
  boards: ChainBoardTag[]
  news: ChainNewsItem[]
}

const STAGE_COLORS = ['#38bdf8', '#a78bfa', '#fbbf24']
const STAGE_LABELS: ('上' | '中' | '下')[] = ['上', '中', '下']
const CHAIN_LEADS = ['寒武纪', '中际旭创', '海光信息', '工业富联', '北方华创', '天孚通信', '沪电股份', '胜宏科技']

type RawStock = [string, string, string] // [name, code, tag]
interface RawSeg { name: string; desc: string; stocks: RawStock[] }
interface RawChain {
  id: string; name: string; icon: string
  segs: RawSeg[]
  tech: string[]
  boards: [string, 'industry' | 'concept'][]
  heads: string[]
}

const RAW_CHAINS: RawChain[] = [
  {
    id: 'llm', name: '大模型', icon: '◉',
    segs: [
      { name: '上游 · 算力基座', desc: 'GPU/AI芯片 · 光模块/服务器 · 算力基础设施', stocks: [['海光信息', '688041', '国产DCU/GPU'], ['寒武纪', '688256', 'AI ASIC'], ['中际旭创', '300308', '光模块龙头'], ['工业富联', '601138', 'AI服务器'], ['浪潮信息', '000977', '服务器龙头']] },
      { name: '中游 · 模型与平台', desc: '大模型训练/推理 · AI平台 · 数据服务', stocks: [['科大讯飞', '002230', '星火大模型'], ['三六零', '601360', '360智脑'], ['昆仑万维', '300418', '天工大模型'], ['金山办公', '688111', 'AI办公'], ['拓尔思', '300229', 'AI/大数据']] },
      { name: '下游 · Agent与应用', desc: 'AI Agent · 行业解决方案 · 多模态应用', stocks: [['万兴科技', '300624', 'AI创意'], ['中科创达', '300496', 'AI OS'], ['虹软科技', '688088', '视觉AI'], ['云从科技', '688327', '人机协同'], ['汉王科技', '002362', 'AI交互']] },
    ],
    tech: ['MoE 混合专家', '千亿参数训练', '多模态融合', 'Agent 框架', 'RAG 检索增强', '端侧推理'],
    boards: [['算力', 'industry'], ['CPO概念', 'concept'], ['AIGC', 'concept'], ['算力租赁', 'concept']],
    heads: ['英伟达GB200出货节奏超预期，国产算力链午后集体拉升', '多家大厂上调2025年AI资本开支指引，光模块景气延续', '国产大模型价格战再起，推理成本环比下降约40%', 'AI Agent商业化落地加速，多个行业解决方案密集招标'],
  },
  {
    id: 'embodied', name: '具身智能', icon: '◎',
    segs: [
      { name: '上游 · 核心零部件', desc: '减速器/丝杠 · 传感器/电机 · 灵巧手', stocks: [['绿的谐波', '688017', '谐波减速器'], ['双环传动', '002472', '精密齿轮'], ['鸣志电器', '603728', '空心杯电机'], ['柯力传感', '603662', '力传感器'], ['贝斯特', '300580', '滚柱丝杠']] },
      { name: '中游 · 整机与执行器', desc: '机器人本体 · 执行器总成 · 伺服系统', stocks: [['埃斯顿', '002747', '工业机器人'], ['汇川技术', '300124', '伺服系统'], ['三花智控', '002050', '执行器'], ['拓普集团', '601689', '线性执行器'], ['江苏雷利', '300660', '微特电机']] },
      { name: '下游 · 大脑与场景', desc: '具身大模型 · 人形/服务/特种机器人 · 场景集成', stocks: [['机器人', '300024', '新松机器人'], ['亿嘉和', '603666', '特种机器人'], ['九号公司', '689009', '移动机器人'], ['石头科技', '688169', '服务机器人'], ['科沃斯', '603486', '扫地机器人']] },
    ],
    tech: ['人形机器人', '谐波减速器', '行星滚柱丝杠', '灵巧手', '具身智能大模型', '六维力传感'],
    boards: [['机器人', 'industry'], ['人形机器人', 'concept'], ['减速器', 'concept']],
    heads: ['特斯拉Optimus产线爬坡，灵巧手方案迭代带动上游放量', '国内人形机器人量产订单落地，丝杠/减速器需求高增', '多家车企切入具身智能赛道，执行器国产化率提升'],
  },
  {
    id: 'semi', name: '半导体', icon: '◈',
    segs: [
      { name: '上游 · 设备与材料', desc: '光刻/刻蚀/薄膜沉积 · 硅片/光刻胶', stocks: [['北方华创', '002371', '设备龙头'], ['中微公司', '688012', '刻蚀设备'], ['沪硅产业', '688126', '大硅片'], ['雅克科技', '002409', '电子材料'], ['芯源微', '688037', '涂胶显影']] },
      { name: '中游 · 制造与封测', desc: '晶圆代工 · 封装测试', stocks: [['中芯国际', '688981', '代工龙头'], ['华虹公司', '688347', '特色工艺'], ['长电科技', '600584', '封测龙头'], ['通富微电', '002156', '先进封装'], ['晶合集成', '688249', '晶圆代工']] },
      { name: '下游 · 设计与应用', desc: '芯片设计 · 终端应用', stocks: [['韦尔股份', '603501', 'CIS图像'], ['卓胜微', '300782', '射频前端'], ['兆易创新', '603986', '存储/MCU'], ['寒武纪', '688256', 'AI芯片'], ['澜起科技', '688008', '内存接口']] },
    ],
    tech: ['EUV光刻', '先进封装 Chiplet', 'HBM 高带宽存储', 'SiC/GaN 第三代半导体', 'EDA 国产化', 'RISC-V'],
    boards: [['半导体', 'industry'], ['先进封装', 'concept'], ['存储芯片', 'concept'], ['第三代半导体', 'concept']],
    heads: ['存储涨价周期确认，HBM扩产带动上游设备材料订单', '国产刻蚀/薄膜设备验证进展顺利，晶圆厂招标放量', '先进封装Chiplet产业化提速，封测龙头产能满载'],
  },
  {
    id: 'newenergy', name: '新能源', icon: '◍',
    segs: [
      { name: '上游 · 资源与材料', desc: '锂/钴资源 · 硅料/硅片 · 风电材料', stocks: [['天齐锂业', '002466', '锂矿'], ['赣锋锂业', '002460', '锂盐'], ['华友钴业', '603799', '钴镍'], ['通威股份', '600438', '硅料龙头'], ['隆基绿能', '601012', '硅片龙头']] },
      { name: '中游 · 电池与电力设备', desc: '动力/储能电池 · 逆变器 · 风机 · 氢能', stocks: [['宁德时代', '300750', '电池龙头'], ['比亚迪', '002594', '垂直整合'], ['亿纬锂能', '300014', '动力/储能'], ['阳光电源', '300274', '逆变器龙头'], ['金风科技', '002202', '风电龙头']] },
      { name: '下游 · 运营与整车', desc: '新能源整车 · 充电/换电 · 电站运营', stocks: [['长安汽车', '000625', '自主品牌'], ['赛力斯', '601127', '智选车'], ['特锐德', '300001', '充电网'], ['三峡能源', '600905', '新能源运营'], ['国电南瑞', '600406', '电网自动化']] },
    ],
    tech: ['固态电池', '钙钛矿光伏', '800V高压平台', '城市NOA智驾', 'V2G车网互动', '氢燃料电池'],
    boards: [['电池', 'industry'], ['固态电池', 'concept'], ['光伏设备', 'industry'], ['储能', 'concept']],
    heads: ['固态电池中试线密集落地，产业化时点前移', '硅料价格企稳反弹，光伏主链盈利预期修复', '储能招标规模超预期，逆变器出口维持高增'],
  },
  {
    id: 'pharma', name: '创新药', icon: '◬',
    segs: [
      { name: '上游 · CXO与原料', desc: '研发外包 · 原料药', stocks: [['药明康德', '603259', 'CXO龙头'], ['泰格医药', '300347', '临床CRO'], ['凯莱英', '002821', 'CDMO'], ['昭衍新药', '603127', '安评CRO'], ['康龙化成', '300759', '一体化CXO']] },
      { name: '中游 · 创新药企', desc: '创新管线 · 国际化', stocks: [['恒瑞医药', '600276', '创新药龙头'], ['百济神州', '688235', '国际化标杆'], ['科伦药业', '002422', 'ADC管线'], ['泽璟制药', '688266', '小分子新药'], ['贝达药业', '300558', '肺癌靶向']] },
      { name: '下游 · 商业化与流通', desc: '疫苗/流通 · 药房零售', stocks: [['智飞生物', '300122', '疫苗代理'], ['上海医药', '601607', '工商业一体'], ['国药一致', '000028', '医药流通'], ['益丰药房', '603939', '连锁药房'], ['九州通', '600998', '医药流通']] },
    ],
    tech: ['ADC 偶联药物', 'GLP-1 减重', '双特异性抗体', '细胞基因治疗 CGT', 'License-out 出海', 'AI 制药'],
    boards: [['创新药', 'concept'], ['CXO', 'concept'], ['减肥药', 'concept']],
    heads: ['国产GLP-1减重适应症获批在即，商业化预期升温', '多笔创新药License-out落地，出海逻辑持续兑现', 'ADC管线密集读出数据，中游药企估值重估'],
  },
  {
    id: 'newindustrial', name: '新型工业化', icon: '▣',
    segs: [
      { name: '上游 · 工业软件与控制', desc: 'DCS/PLC · 工业软件/CAX · 工业操作系统', stocks: [['中控技术', '688777', 'DCS龙头'], ['宝信软件', '600845', '工业软件'], ['用友网络', '600588', '工业互联网'], ['能科科技', '603859', '工业数字化'], ['赛意信息', '300687', '智能制造']] },
      { name: '中游 · 智能制造装备', desc: '工业机器人 · 数控机床 · 自动化产线', stocks: [['汇川技术', '300124', '工业自动化'], ['埃斯顿', '002747', '工业机器人'], ['先导智能', '300450', '锂电设备'], ['捷佳伟创', '300724', '光伏设备'], ['豪迈科技', '002595', '精密加工']] },
      { name: '下游 · 数字化与互联', desc: '工业互联网平台 · 数字孪生 · 智慧工厂', stocks: [['工业富联', '601138', '工业互联网'], ['东方国信', '300166', '工业大数据'], ['鼎捷软件', '300378', '智能制造'], ['中科星图', '688568', '数字孪生'], ['科大讯飞', '002230', '工业AI']] },
    ],
    tech: ['工业互联网', '数字孪生', 'AI质检', '柔性制造', '工业大模型', '边缘计算'],
    boards: [['工业母机', 'industry'], ['工业互联网', 'concept'], ['数字孪生', 'concept']],
    heads: ['新型工业化政策加码，工业软件国产替代提速', '工业大模型在质检/排产场景落地，龙头订单增长', '数控机床更新需求释放，中游装备排产饱满'],
  },
  {
    id: 'digitalgov', name: '数字政府', icon: '◆',
    segs: [
      { name: '上游 · 云网与安全', desc: '政务云 · 网络安全 · 信创基础设施', stocks: [['太极股份', '002368', '政务云'], ['深信服', '300454', '网络安全'], ['启明星辰', '002439', '安全'], ['中国软件', '600536', '国产OS'], ['中科曙光', '603019', '政务算力']] },
      { name: '中游 · 平台与数据', desc: '数字政务平台 · 数据治理 · 一网通办', stocks: [['紫光股份', '000938', '政务数字化'], ['数字政通', '300075', '数字城管'], ['博思软件', '300525', '财政信息化'], ['南威软件', '603636', '数字政务'], ['易华录', '300212', '数据湖']] },
      { name: '下游 · 智慧场景', desc: '智慧城市 · 智慧交通 · 智慧安防', stocks: [['海康威视', '002415', '安防/智慧城市'], ['大华股份', '002236', '智慧城市'], ['美亚柏科', '300188', '电子取证'], ['佳都科技', '600728', '智慧交通'], ['广电运通', '002152', '数字政务终端']] },
    ],
    tech: ['政务大模型', '一网通办', '城市大脑', '数据要素', '隐私计算', '信创替代'],
    boards: [['信创', 'concept'], ['数据要素', 'concept'], ['网络安全', 'industry']],
    heads: ['数据要素市场化配置细则落地，确权/交易环节受益', '信创替代进入政务深水区，国产OS/数据库放量', '城市大脑项目招标回暖，智慧安防订单修复'],
  },
  {
    id: 'smartmed', name: '智慧医疗', icon: '♢',
    segs: [
      { name: '上游 · 医疗信息化', desc: 'HIS/EMR · 医院信息系统 · 医疗大数据', stocks: [['卫宁健康', '300253', '医疗IT龙头'], ['创业慧康', '300451', '医疗信息化'], ['东软集团', '600718', '医疗IT/HIS'], ['万达信息', '300168', '智慧医疗'], ['思创医惠', '300078', '医疗物联网']] },
      { name: '中游 · AI医疗与设备', desc: 'AI诊断 · 高端影像 · 基因测序 · 第三方检验', stocks: [['联影医疗', '688271', '高端影像'], ['迈瑞医疗', '300760', '医疗设备龙头'], ['金域医学', '603882', '第三方检验'], ['迪安诊断', '300244', '诊断服务'], ['华大基因', '300676', '基因测序']] },
      { name: '下游 · 互联网与健康管理', desc: '互联网医院 · 远程医疗 · 健康管理', stocks: [['以岭药业', '002603', '中药/互联网'], ['美年健康', '002044', '体检/健康管理'], ['鱼跃医疗', '002223', '家用医疗'], ['汤臣倍健', '300146', '营养健康'], ['九州通', '600998', '医药供应链']] },
    ],
    tech: ['AI辅助诊断', '医疗大模型', '数字病理', '远程手术', '可穿戴健康监测', '医疗数据要素'],
    boards: [['医疗信息化', 'concept'], ['AI医疗', 'concept'], ['医疗器械', 'industry']],
    heads: ['医疗大模型进入辅助诊断试点，医疗IT估值抬升', '高端影像设备国产替代提速，中游龙头出口放量', '医疗数据要素试点扩容，健康管理场景受益'],
  },
]

function buildChainStocks(rows: RawStock[], seedBase: number): ChainStock[] {
  return rows.map(([name, code, tag], i) => {
    const r = rng(seedBase + i)
    const pct = +((r() - 0.42) * 11).toFixed(2)
    const price = +(6 + r() * 180).toFixed(2)
    const amount = Math.round(2000 + r() * 90000)
    const turnover = +(0.5 + r() * 14).toFixed(2)
    return { code, name, tag, pct, price, amount, turnover, series: genSeries(price, 24, 0.02, pct / 100, seedBase + i) }
  })
}

export const CHAINS: ChainDef[] = RAW_CHAINS.map((c, ci) => ({
  id: c.id,
  name: c.name,
  icon: c.icon,
  segments: c.segs.map((s, si) => ({
    stage: STAGE_LABELS[si],
    name: s.name,
    desc: s.desc,
    color: STAGE_COLORS[si],
    stocks: buildChainStocks(s.stocks, 400 + ci * 90 + si * 30),
  })),
  tech: c.tech,
  boards: c.boards.map(([name, kind], i) => ({
    name, kind,
    pct: +(((rng(700 + ci * 13 + i)()) - 0.35) * 9).toFixed(2),
    lead: CHAIN_LEADS[(ci + i) % CHAIN_LEADS.length],
  })),
  news: c.heads.map((h, i) => ({
    id: `${c.id}-${i}`,
    time: new Date(Date.now() - i * 37 * 60000).toTimeString().slice(0, 5),
    content: h,
  })),
}))

// ── 板块热点（行业/概念） ───────────────────────────────
export interface Board {
  code: string
  name: string
  pct: number
  pct5: number
  pct20: number
  leadName: string
  leadPct: number
}
const IND_NAMES = [
  '半导体', '算力租赁', 'CPO', '证券', '光伏设备', '医疗器械', '白酒', '房地产', '军工电子',
  '游戏', '消费电子', '电池', '中药', '化学制药', '汽车零部件', '风电设备', '银行', '煤炭',
  '航运港口', '旅游酒店', '通信设备', 'food', '有色金属', '电力',
]
const LEAD_POOL = ['寒武纪', '中际旭创', '海光信息', '工业富联', '北方华创', '天孚通信', '沪电股份', '胜宏科技']
export function genBoards(dir: 0 | 1, seedBase = 500): Board[] {
  const arr = IND_NAMES.map((name, i) => {
    const r = rng(seedBase + i)
    const sign = dir === 0 ? 1 : -1
    const pct = +(sign * (0.3 + r() * 7)).toFixed(2)
    return {
      code: `BK${String(700 + i).padStart(4, '0')}`,
      name,
      pct,
      pct5: +(pct + (r() - 0.5) * 6).toFixed(2),
      pct20: +(pct + (r() - 0.5) * 12).toFixed(2),
      leadName: LEAD_POOL[i % LEAD_POOL.length],
      leadPct: +(sign * (2 + r() * 8)).toFixed(2),
    }
  })
  return arr.sort((a, b) => (dir === 0 ? b.pct - a.pct : a.pct - b.pct))
}

// ── 板块成分股（右侧栏） ────────────────────────────────
export interface ConstituentRow {
  code: string
  name: string
  pct: number
  price: number
  amount: number
  turnover: number
  series: Series
}
export function genConstituents(boardName: string): ConstituentRow[] {
  const pool = [
    '寒武纪', '中际旭创', '海光信息', '工业富联', '北方华创', '天孚通信',
    '沪电股份', '胜宏科技', '新易盛', '光迅科技', '澜起科技', '兆易创新',
  ]
  return pool.map((name, i) => {
    const r = rng(boardName.length * 37 + i)
    const price = +(10 + r() * 200).toFixed(2)
    const pct = +((r() - 0.25) * 12).toFixed(2)
    return {
      code: `${600000 + i * 137}`,
      name,
      pct,
      price,
      amount: +(r() * 5_000_00).toFixed(0),
      turnover: +(r() * 15).toFixed(1),
      series: genSeries(price, 24, 0.02, pct / 100, boardName.length * 37 + i),
    }
  })
}

// ── 指数补充（港美汇率，无真实源时补齐图二视觉） ────────
export interface IdxRow {
  code: string
  name: string
  region: string
  price: number
  pct: number
  amount?: number // 成交额（元）
  series: Series
}
export const EXTRA_INDICES: IdxRow[] = [
  { code: 'hkHSI', name: '恒生指数', region: 'HK', price: 17936.2, pct: 0.41, amount: 2542e8 },
  { code: 'hkHSTECH', name: '恒生科技', region: 'HK', price: 3612.8, pct: 0.88, amount: 1034e8 },
  { code: 'usDJI', name: '道琼斯', region: 'US', price: 40003.6, pct: -0.32 },
  { code: 'usIXIC', name: '纳斯达克', region: 'US', price: 17650.4, pct: 0.65 },
  { code: 'usINX', name: '标普500', region: 'US', price: 5638.9, pct: 0.28 },
  { code: 'whUSDCNY', name: '美元离岸', region: 'FX', price: 7.2461, pct: -0.12 },
].map((d, i) => ({ ...d, series: genSeries(d.price, 30, 0.008, d.pct / 100, 600 + i) }))
