import request from '@/utils/http'
import { createSessionMarker } from '@/utils/vision-platform'

/** 凭据由 Python 写入 HttpOnly Cookie；返回的标记只隔离前端异步响应。 */
export async function fetchLogin(params: Api.Auth.LoginParams): Promise<Api.Auth.LoginResponse> {
  await request.post({
    url: '/vision-api/auth/login',
    data: { username: params.userName, password: params.password }
  })
  return { token: createSessionMarker(), refreshToken: '' }
}
export const fetchGetUserInfo = () => request.get<Api.Auth.UserInfo>({ url: '/vision-api/auth/me' })
export const changeCurrentUserPassword = (data: Api.Auth.ChangePasswordParams) =>
  request.post({ url: '/vision-api/auth/password', data })
