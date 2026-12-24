import { useUserStore } from '@/store/modules/user'
import { getApplicationRequestSignal } from '@/utils/vision-platform'

export const VISION_API = '/vision-api'
let checkedAt = 0
let owner = ''
let pending: Promise<void> | undefined

/** 全站只使用同一份 Python Cookie 会话，无需交换后台令牌。 */
export async function ensureVisionSession(force = false): Promise<void> {
  const user = useUserStore()
  if (!user.isLogin) throw new Error('请先登录视觉平台')
  const marker = user.accessToken
  if (!force && owner === marker && Date.now() - checkedAt < 30_000) return
  if (pending && owner === marker) return pending
  owner = marker
  const signal = getApplicationRequestSignal()
  const operation = (async () => {
    const response = await fetch(VISION_API + '/auth/me', {
      credentials: 'same-origin',
      cache: 'no-store',
      signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)])
    })
    if (!response.ok) {
      if (response.status === 401 && user.accessToken === marker) user.logOut()
      throw new Error('登录会话已失效，请重新登录')
    }
    signal.throwIfAborted()
    const info = await response.json()
    if (user.accessToken === marker) {
      if (user.info.userId && String(user.info.userId) !== String(info.userId)) {
        user.logOut({ remote: true })
        throw new Error('当前浏览器已切换账号，请重新进入')
      }
      user.setUserInfo(info)
      checkedAt = Date.now()
    }
  })()
  pending = operation
  try {
    await operation
  } finally {
    if (pending === operation) pending = undefined
  }
}

export function endVisionSession() {
  checkedAt = 0
  owner = ''
  pending = undefined
  return fetch(VISION_API + '/auth/logout', {
    method: 'POST',
    credentials: 'same-origin',
    keepalive: true,
    signal: AbortSignal.timeout(2500)
  }).then(
    () => undefined,
    () => undefined
  )
}
