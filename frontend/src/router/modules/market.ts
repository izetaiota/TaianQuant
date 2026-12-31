import { AppRouteRecord } from '@/types/router'

export const marketRoutes: AppRouteRecord = {
  name: 'Market',
  path: '/market',
  component: '/index/index',
  meta: {
    title: '市场行情',
    icon: 'ri:line-chart-line',
    roles: ['R_SUPER', 'R_ADMIN', 'R_NORMAL']
  },
  children: [
    {
      path: 'heatmap',
      name: 'MarketHeatmap',
      component: '/market/heatmap/index',
      meta: {
        title: '板块热力图',
        icon: 'ri:grid-line',
        keepAlive: false
      }
    }
  ]
}
