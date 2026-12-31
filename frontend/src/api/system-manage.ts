import request from '@/utils/http'
import { AppRouteRecord } from '@/types/router'

// ------------------------------------------------------------------ //
// User
// ------------------------------------------------------------------ //

export function fetchGetUserList(params: Api.SystemManage.UserSearchParams) {
  return request.get<Api.SystemManage.UserList>({ url: '/api/user/list', params })
}

export function fetchCreateUser(data: Record<string, any>) {
  return request.post<any>({ url: '/api/user/create', data })
}

export function fetchUpdateUser(data: Record<string, any>) {
  return request.put<any>({ url: '/api/user/update', data })
}

export function fetchDeleteUser(ids: number[]) {
  return request.del<any>({ url: '/api/user/delete', data: { ids } })
}

export function fetchChangePassword(data: { id: number; newPassword: string }) {
  return request.post<any>({ url: '/api/user/changePassword', data })
}

// ------------------------------------------------------------------ //
// Role
// ------------------------------------------------------------------ //

export function fetchGetRoleList(params: Api.SystemManage.RoleSearchParams) {
  return request.get<Api.SystemManage.RoleList>({ url: '/api/role/list', params })
}

export function fetchGetAllRoles() {
  return request.get<{ roleCode: string; roleName: string }[]>({ url: '/api/role/all' })
}

export function fetchCreateRole(data: Record<string, any>) {
  return request.post<any>({ url: '/api/role/create', data })
}

export function fetchUpdateRole(data: Record<string, any>) {
  return request.put<any>({ url: '/api/role/update', data })
}

export function fetchDeleteRole(roleId: number) {
  return request.del<any>({ url: `/api/role/delete/${roleId}` })
}

export function fetchGetRolePermissions(roleId: number) {
  return request.get<any>({ url: `/api/role/permissions/${roleId}` })
}

export function fetchSaveRolePermissions(data: { roleId: number; permCodes: string[] }) {
  return request.put<any>({ url: '/api/role/permissions', data })
}

// ------------------------------------------------------------------ //
// Permission
// ------------------------------------------------------------------ //

export function fetchGetPermissionList() {
  return request.get<any[]>({ url: '/api/permission/list' })
}

// ------------------------------------------------------------------ //
// Menu (SYS_MENUS persisted in backend)
// ------------------------------------------------------------------ //

export function fetchGetMenuList() {
  return request.get<AppRouteRecord[] | null>({ url: '/api/system/menus', showErrorMessage: false })
}

export function fetchSaveMenuList(menus: AppRouteRecord[]) {
  return request.put<any>({ url: '/api/system/menus', data: { menus } })
}

export function fetchResetMenuList() {
  return request.del<any>({ url: '/api/system/menus' })
}
