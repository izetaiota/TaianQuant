// 轮询间隔统一常量
// 新增面板时从这里取值，不要手写魔法数字
export const POLL = {
  MINUTE: 60000, // 分时图（后端 5s TTL，前端降频避免无谓重绘）
  STOCK_FLOW: 30000, // 个股资金流
  NEWS: 20000, // 快讯
  MONEYFLOW: 20000, // 主力净流入榜
  RANK: 15000, // 个股榜单（热门/涨幅/跌幅）
  SECTOR: 15000, // 板块榜 / 板块成分股
  CHAIN_BOARDS: 25000, // 产业链关联板块
  FIN: 1800000, // 财报（后端 1h 缓存，前端半频）
  TREASURY: 3600000, // 美债历史
  TREASURY_LIVE: 60000, // 美债实时收益率
  AA_MODELS: 3600000, // AI 模型定价
  SPOT: 3600000, // 现货表
} as const
