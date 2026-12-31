import request from '@/utils/http'



/**

 * 登录

 * @param params 登录参数

 * @returns 登录响应

 */

export function fetchLogin(params: Api.Auth.LoginParams) {

  return request.post<Api.Auth.LoginResponse>({

    url: '/api/auth/login',

    params

    // showSuccessMessage: true // 显示成功消息

    // showErrorMessage: false // 不显示错误消息

  })

}



/**

 * 获取用户信息

 * @returns 用户信息

 */

export function fetchGetUserInfo() {

  return request.get<Api.Auth.UserInfo>({

    url: '/api/user/info'

    // 自定义请求头

    // headers: {

    //   'X-Custom-Header': 'your-custom-value'

    // }

  })

}



export interface UserProfileResponse {

  real_name?: string

  gender?: string

  mobile?: string

  address?: string

  bio?: string

  tags: string[]

}



export interface UpdateUserProfileParams {

  real_name?: string

  gender?: string

  mobile?: string

  address?: string

  bio?: string

  tags?: string[]

}



export function fetchGetUserProfile() {

  return request.get<UserProfileResponse>({

    url: '/api/user/profile'

  })

}



export function fetchUpdateUserProfile(data: UpdateUserProfileParams) {

  return request.put<{ ok: boolean }>({

    url: '/api/user/profile',

    data

  })

}



export interface OperLogItem {
  id: number
  ip: string
  location: string
  method: string
  path: string
  service_name: string
  created_at: string
}



export function fetchChangePassword(data: { old_password: string; new_password: string }) {

  return request.post<{ ok: boolean }>({

    url: '/api/user/change-password',

    data,

  })

}



export function fetchUploadAvatar(file: File) {
  const fd = new FormData()
  fd.append('file', file)
  return request.post<{ avatar: string }>({
    url: '/api/user/avatar',
    data: fd,
    showErrorMessage: true,
  })
}

export function fetchGetOperLogs(params: { page?: number; page_size?: number } = {}) {

  return request.get<{ total: number; items: OperLogItem[] }>({

    url: '/api/user/oper-logs',

    params,

    showErrorMessage: false,

  })

}

export interface CockpitWidgetPlacement {
  id: string
  span: 4 | 6 | 8 | 12
}

export interface CockpitWatchlistItem {
  code: string
  name: string
}

export interface CockpitLayoutDTO {
  version: number
  activeTab: string
  tabLayouts: Record<string, CockpitWidgetPlacement[]>
  favoriteBoards: string[]
  watchlist?: CockpitWatchlistItem[]
}

export function fetchGetCockpitLayout() {
  return request.get<CockpitLayoutDTO | null>({
    url: '/api/user/cockpit-layout',
    showErrorMessage: false,
  })
}

export function fetchSaveCockpitLayout(data: CockpitLayoutDTO) {
  return request.put<{ ok: boolean }>({
    url: '/api/user/cockpit-layout',
    data,
    showErrorMessage: false,
  })
}

