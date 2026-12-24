/** 视觉平台自身的名称、缓存和请求生命周期，与外部身份平台无关。 */
import { ref } from 'vue'

export const applicationDisplayName = ref(import.meta.env.VITE_APP_NAME?.trim() || '视觉训练平台')
let controller = new AbortController()

export const getApplicationName = () => applicationDisplayName.value
export const applicationStorageKey = (key: string) => `vision-platform:v1:${key}`
export const getApplicationRequestSignal = () => controller.signal
export function cancelApplicationRequests() {
  controller.abort()
  controller = new AbortController()
}
export function setApplicationName(name: string) {
  applicationDisplayName.value =
    import.meta.env.VITE_APP_NAME?.trim() || name.trim() || '视觉训练平台'
}

/** 仅用于丢弃账号切换前的响应；此标记不是凭据，也不发给服务端。 */
export function createSessionMarker() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, '0')
  ).join('')
}
