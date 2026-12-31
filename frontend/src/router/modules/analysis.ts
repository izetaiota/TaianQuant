import { AppRouteRecord } from '@/types/router'

export const analysisRoutes: AppRouteRecord = {
  name: 'Analysis',
  path: '/analysis',
  component: '/index/index',
  meta: {
    title: 'AI 股票分析',
    icon: 'ri:robot-2-line',
    roles: ['R_SUPER', 'R_ADMIN', 'R_NORMAL'],
  },
  children: [
    {
      path: 'stock',
      name: 'StockAnalysis',
      component: '/analysis/stock/index',
      meta: {
        title: '发起分析',
        icon: 'ri:search-eye-line',
        keepAlive: false,
      },
    },
    {
      path: 'tools',
      name: 'ResearchTools',
      component: '/analysis/tools/index',
      meta: {
        title: '投研工具台',
        icon: 'ri:briefcase-4-line',
        keepAlive: true,
      },
    },
    {
      path: 'tasks',
      name: 'AnalysisTasks',
      component: '/analysis/tasks/index',
      meta: {
        title: '分析记录',
        icon: 'ri:file-list-3-line',
        keepAlive: true,
      },
    },
    {
      path: 'detail/:taskId',
      name: 'AnalysisDetail',
      component: '/analysis/detail/index',
      meta: {
        title: '分析报告',
        icon: 'ri:article-line',
        isHide: true,
        isHideTab: true,
        keepAlive: false,
      },
    },
  ],
}
