import { AppRouteRecord } from '@/types/router'

export const safeguardRoutes: AppRouteRecord = {
  path: '/safeguard',
  name: 'Safeguard',
  component: '/index/index',
  meta: {
    title: 'menus.safeguard.title',
    icon: 'ri:shield-check-line',
    keepAlive: false
  },
  children: [
    {
      path: 'server',
      name: 'SafeguardServer',
      component: '/safeguard/server',
      meta: {
        title: '系统监控',
        icon: 'ri:hard-drive-3-line',
        keepAlive: true
      }
    },
    {
      path: 'task',
      name: 'SafeguardTask',
      component: '/safeguard/task/index',
      meta: {
        title: '定时任务',
        icon: 'ri:timer-line',
        keepAlive: false
      }
    },
    {
      path: 'attachment',
      name: 'SafeguardAttachment',
      component: '/safeguard/attachment/index',
      meta: {
        title: '附件管理',
        icon: 'ri:attachment-line',
        keepAlive: true
      }
    }
  ]
}
