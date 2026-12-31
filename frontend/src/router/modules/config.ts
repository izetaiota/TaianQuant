import { AppRouteRecord } from '@/types/router'

export const configRoutes: AppRouteRecord = {
  name: 'ConfigCenter',
  path: '/config',
  component: '/index/index',
  meta: {
    title: '配置中心',
    icon: 'ri:settings-3-line',
    roles: ['R_SUPER']
  },
  children: [
    {
      path: 'model',
      name: 'ConfigModel',
      component: '/config/model/index',
      meta: {
        title: '模型配置',
        icon: 'ri:cpu-line',
        keepAlive: false
      }
    },
    {
      path: 'strategy',
      name: 'ConfigStrategy',
      component: '/config/strategy/index',
      meta: {
        title: '策略配置',
        icon: 'ri:git-branch-line',
        keepAlive: false
      }
    },
    {
      path: 'risk',
      name: 'ConfigRisk',
      component: '/config/risk/index',
      meta: {
        title: '风控配置',
        icon: 'ri:shield-check-line',
        keepAlive: false
      }
    },
    {
      path: 'storage',
      name: 'ConfigStorage',
      component: '/config/storage/index',
      meta: {
        title: '存储配置',
        icon: 'ri:cloud-line',
        keepAlive: false,
        roles: ['R_SUPER']
      }
    },
    {
      path: 'other',
      name: 'ConfigOther',
      component: '/config/other/index',
      meta: {
        title: '其他配置',
        icon: 'ri:apps-2-line',
        keepAlive: false,
        roles: ['R_SUPER']
      }
    }
  ]
}
