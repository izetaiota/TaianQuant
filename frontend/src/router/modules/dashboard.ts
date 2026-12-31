import { AppRouteRecord } from '@/types/router'

export const dashboardRoutes: AppRouteRecord = {
  name: 'Console',
  path: '/dashboard/console',
  component: '/dashboard/console',
  meta: {
    title: '工作台',
    icon: 'ri:dashboard-3-line',
    roles: ['R_SUPER', 'R_ADMIN', 'R_NORMAL'],
    keepAlive: false,
    fixedTab: true
  }
}
