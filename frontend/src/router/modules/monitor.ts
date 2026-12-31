import { AppRouteRecord } from '@/types/router'

export const monitorRoutes: AppRouteRecord = {
  name: 'MonitorCenter',
  path: '/monitor-center',
  component: '/index/index',
  meta: {
    title: '情绪与监控',
    icon: 'ri:radar-line',
    roles: ['R_SUPER', 'R_ADMIN', 'R_NORMAL']
  },
  children: [
    {
      path: 'emotion',
      name: 'MarketEmotion',
      component: '/monitor/emotion/index',
      meta: {
        title: '市场情绪',
        icon: 'ri:emotion-line',
        keepAlive: false
      }
    },
    {
      path: 'engine',
      name: 'MonitorEngine',
      component: '/monitor/engine/index',
      meta: {
        title: '监控评估',
        icon: 'ri:crosshair-2-line',
        keepAlive: false
      }
    },
    {
      path: 'inspection',
      name: 'PortfolioInspection',
      component: '/monitor/inspection/index',
      meta: {
        title: '持仓巡检',
        icon: 'ri:shield-check-line',
        keepAlive: false
      }
    },
    {
      path: 'national-team',
      name: 'NationalTeamObserver',
      component: '/monitor/national-team/index',
      meta: {
        title: '国家队与ETF',
        icon: 'ri:funds-line',
        keepAlive: false
      }
    }
  ]
}
