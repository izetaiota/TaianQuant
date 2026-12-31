import { AppRouteRecord } from '@/types/router'

export const dataRoutes: AppRouteRecord = {
  name: 'DataCenter',
  path: '/data',
  component: '/index/index',
  meta: {
    title: '数据中心',
    icon: 'ri:database-2-line',
    roles: ['R_SUPER', 'R_ADMIN', 'R_NORMAL']
  },
  children: [
    {
      path: 'sources',
      name: 'DataSources',
      component: '/data/sources/index',
      meta: {
        title: '数据源',
        icon: 'ri:plug-line',
        keepAlive: false
      }
    },
    {
      path: 'basic',
      name: 'DataBasic',
      component: '/data/basic/index',
      meta: {
        title: '基础数据',
        icon: 'ri:bar-chart-box-line',
        keepAlive: false
      }
    },
    {
      path: 'technical',
      name: 'DataTechnical',
      component: '/data/technical/index',
      meta: {
        title: '技术数据',
        icon: 'ri:line-chart-line',
        keepAlive: false
      }
    },
    {
      path: 'financial',
      name: 'DataFinancial',
      component: '/data/financial/index',
      meta: {
        title: '财务数据',
        icon: 'ri:money-cny-circle-line',
        keepAlive: false
      }
    },
    {
      path: 'news',
      name: 'DataNews',
      component: '/data/news/index',
      meta: {
        title: '新闻数据',
        icon: 'ri:newspaper-line',
        keepAlive: false
      }
    }
  ]
}
