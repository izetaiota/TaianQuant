import { AppRouteRecord } from '@/types/router'
import { quantRoutes } from './quant'
import { dashboardRoutes } from './dashboard'
import { systemRoutes } from './system'
import { safeguardRoutes } from './safeguard'
import { dataRoutes } from './data'
import { configRoutes } from './config'
import { analysisRoutes } from './analysis'
import { monitorRoutes } from './monitor'

/**
 * 导出所有模块化路由
 */
export const routeModules: AppRouteRecord[] = [
  dashboardRoutes,
  analysisRoutes,
  monitorRoutes,
  quantRoutes,
  dataRoutes,
  configRoutes,
  systemRoutes,
  safeguardRoutes
]
