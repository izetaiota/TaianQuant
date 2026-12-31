import { AppRouteRecord } from '@/types/router'

export const quantRoutes: AppRouteRecord = {
  name: 'Quant',
  path: '/quant',
  component: '/index/index',
  meta: {
    title: '量化交易',
    icon: 'ri:line-chart-line',
    roles: ['R_SUPER', 'R_ADMIN', 'R_NORMAL']
  },
  children: [
    {
      path: 'screener',
      name: 'Screener',
      component: '/quant/screener/index',
      meta: {
        title: '选股器',
        icon: 'ri:filter-3-line',
        keepAlive: false
      }
    },
    {
      path: 'stock-detail',
      name: 'StockDetailMenu',
      component: '/quant/stock/index',
      meta: {
        title: '股票详情',
        icon: 'ri:stock-line',
        keepAlive: false
      }
    },
    {
      path: 'stock/:ts_code',
      name: 'StockDetail',
      component: '/quant/stock/index',
      meta: {
        title: '股票详情',
        icon: 'ri:stock-line',
        keepAlive: false,
        isHide: true
      }
    },
    {
      path: 'backtest',
      name: 'Backtest',
      component: '/quant/backtest/index',
      meta: {
        title: '策略回测',
        icon: 'ri:funds-line',
        keepAlive: false
      }
    },
    {
      path: 'ai-chat',
      name: 'AiChat',
      component: '/quant/ai-chat/index',
      meta: {
        title: 'AI 助手',
        icon: 'ri:robot-2-line',
        keepAlive: false
      }
    },
  ]
}
