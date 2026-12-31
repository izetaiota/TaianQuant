// 图表/UI 统一色板
// 涨跌语义色与 format.ts 的 clsChg 保持一致（涨红跌绿）

/** 主序列色（多系列图表按序取） */
export const SERIES = ['#22d3ee', '#fb7185', '#38bdf8', '#34d399', '#fbbf24', '#a78bfa', '#f5c542', '#94a3b8'] as const

/** 主营构成堆叠段色 */
export const SEG_COLORS = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#64748b'] as const

/** 资金流入红色系 / 流出绿色系（按名次渐变） */
export const REDS = ['#fb7185', '#f43f5e', '#fca5a5', '#fb923c', '#fdba74', '#e11d48', '#fecdd3', '#fda4af', '#fcd34d', '#fbbf24'] as const
export const GREENS = ['#34d399', '#10b981', '#6ee7b7', '#059669', '#a7f3d0', '#4ade80', '#22c55e', '#86efac', '#16a34a', '#15803d'] as const

// 涨/跌/平
export const UP = '#fb7185'
export const DOWN = '#34d399'
export const FLAT = '#94a3b8'

// 背景
export const CHART_BG = '#0b1120'

// 网格/轴/刻度
export const GRID = '#1e293b'
export const AXIS = '#475569'
export const ZERO = '#334155'
export const CROSSHAIR = '#64748b'

// 排名奖牌色
export const RANK_GOLD = '#fbbf24'
export const RANK_SILVER = '#fb7185'
export const RANK_BRONZE = '#22d3ee'
