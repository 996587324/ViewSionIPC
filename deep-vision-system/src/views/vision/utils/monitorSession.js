import { reactive } from 'vue'
import { ensureVisionSession } from '@/api/vision-session'
import { getApplicationRequestSignal } from '@/utils/vision-platform'
import { visionSocketUrl } from './api'
import { cameraPool } from './visualWorkspace.mjs'

const acquireCamera = cameraPool((options) => navigator.mediaDevices.getUserMedia(options))

/** 每格独立会话，一帧完成才请求下一帧；关闭时同时释放 socket、定时器和摄像头引用。 */
export function monitorSession(onCapture) {
  const state = reactive({ status: 'stopped', message: '', result: null, received: 0 })
  let socket,
    camera,
    timer,
    generation = 0,
    signal,
    abort
  const video = document.createElement('video')
  video.muted = true
  video.playsInline = true
  const canvas = document.createElement('canvas')
  function stop(status = 'stopped', message = '') {
    generation++
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
    const old = socket
    socket = null
    old?.close()
    video.pause()
    video.srcObject = null
    camera?.release()
    camera = null
    state.status = status
    state.message = message
    state.received = 0
  }
  async function start(config) {
    stop()
    state.result = null
    state.status = 'connecting'
    const attempt = generation
    const active = () => generation === attempt
    try {
      signal = getApplicationRequestSignal()
      abort = () => stop()
      signal.addEventListener('abort', abort, { once: true })
      await ensureVisionSession()
      if (!active()) return
      if (config.source_id === 'webcam') {
        if (!navigator.mediaDevices?.getUserMedia)
          throw new Error('浏览器摄像头需要 HTTPS 或 localhost，并允许摄像头权限')
        const acquired = await acquireCamera(config.camera_device)
        if (!active()) {
          acquired.release()
          return
        }
        camera = acquired
        video.srcObject = camera.stream
        await video.play()
        if (!active()) return
      }
      const id = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`
      socket = new WebSocket(visionSocketUrl(`/ws/monitor/${id}`))
      const current = socket
      // 仅在收到服务器处理结果后再次采样，不积压历史摄像头帧。
      const sample = () => {
        if (!active() || current.readyState !== WebSocket.OPEN) return
        if (!video.videoWidth) {
          timer = setTimeout(sample, 100)
          return
        }
        canvas.width = video.videoWidth
        canvas.height = video.videoHeight
        canvas.getContext('2d').drawImage(video, 0, 0)
        current.send(JSON.stringify({ type: 'frame', data: canvas.toDataURL('image/jpeg', 0.85) }))
      }
      current.onopen = () => active() && current.send(JSON.stringify({ type: 'start', config }))
      current.onmessage = (event) => {
        if (!active()) return
        try {
          const data = JSON.parse(event.data)
          if (data.type === 'started') {
            state.status = 'running'
            if (camera) sample()
          }
          if (data.type === 'frame') {
            state.result = data
            state.received = Date.now()
            state.status = 'running'
            state.message = ''
          }
          if (data.type === 'busy') state.message = data.message
          if (['frame', 'busy'].includes(data.type) && camera)
            timer = setTimeout(sample, 1000 / config.max_fps)
          if (data.type === 'captured') onCapture(data.frame_id)
          if (data.type === 'capture_error') state.message = data.message
          if (['error', 'ended'].includes(data.type)) stop(data.type, data.message)
        } catch (error) {
          stop('error', error.message)
        }
      }
      current.onerror = () =>
        active() && stop('error', '监控连接失败，请检查登录状态、服务地址和会话数量')
      current.onclose = () => active() && stop('error', '连接已断开，请重新启动')
    } catch (error) {
      if (active()) stop('error', error.message)
    }
  }
  return {
    state,
    start,
    stop,
    capture() {
      if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'capture' }))
    }
  }
}
