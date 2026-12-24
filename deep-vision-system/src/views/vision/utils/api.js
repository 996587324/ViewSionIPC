import axios from 'axios'
import { ElMessage } from 'element-plus'
import { VISION_API, ensureVisionSession } from '@/api/vision-session'
import { getApplicationRequestSignal } from '@/utils/vision-platform'

// 创建axios实例
const api = axios.create({
  baseURL: VISION_API,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json'
  }
})

// 请求拦截器
api.interceptors.request.use(
  async (config) => {
    config.signal ??= getApplicationRequestSignal()
    await ensureVisionSession()
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器
api.interceptors.response.use(
  (response) => {
    return response.data
  },
  async (error) => {
    if (error.response?.status === 401 && error.config && !error.config.visionRetried) {
      await ensureVisionSession(true)
      return api({ ...error.config, visionRetried: true })
    }
    const message = error.response?.data?.detail || error.message || '请求失败'
    if (!axios.isCancel(error) && !error.config?.suppressErrorMessage)
      ElMessage.error(typeof message === 'string' ? message : '请求参数有误')
    return Promise.reject(error)
  }
)

// API方法

// 健康检查
export const checkApiHealth = async () => {
  try {
    const response = await api.get('/health')
    return response.status === 'healthy'
  } catch {
    return false
  }
}

// 获取模型列表
export const getModels = () => {
  return api.get('/models')
}

// 获取任务列表
export const getTasks = () => {
  return api.get('/tasks')
}

/** @returns {Promise<import('../types/api').TaskStatus>} */
// 获取任务状态
export const getTaskStatus = (taskId) => {
  return api.get(`/status/${taskId}`)
}

// 获取数据集列表
export const getDatasets = (forceRefresh = false) =>
  api.get('/datasets', forceRefresh ? { params: { refresh: true, t: Date.now() } } : undefined)

function uploadProgress(onProgress) {
  if (!onProgress) return undefined
  return ({ loaded, total }) => {
    const percent = Number.isFinite(total) && total > 0 && Number.isFinite(loaded)
      ? Math.max(0, Math.min(100, Math.round((loaded / total) * 100)))
      : 0
    onProgress(percent)
  }
}

export const getAnnotationClasses = () => api.get('/annotation/classes')
export const putAnnotationClasses = (classes, revision) =>
  api.put('/annotation/classes', { classes, revision })

// 上传数据集
export const uploadDataset = (file, onProgress) => {
  const formData = new FormData()
  formData.append('file', file)

  return api.post('/upload/dataset', formData, {
    timeout: 3600000,
    headers: {
      'Content-Type': 'multipart/form-data'
    },
    onUploadProgress: uploadProgress(onProgress)
  })
}

// 开始训练
export const startTraining = (datasetId, config) => {
  return api.post('/train', config, {
    params: { dataset_id: datasetId }
  })
}

// 单张图片推理
export const predictImage = (file, modelPath = 'yolov8n.pt', config = {}) => {
  const formData = new FormData()
  formData.append('file', file)

  // 构建查询参数
  const params = new URLSearchParams()
  params.append('model_path', modelPath)

  // 添加配置参数到查询字符串
  Object.keys(config).forEach((key) => {
    if (config[key] !== undefined && config[key] !== null) {
      params.append(key, config[key])
    }
  })

  return api.post(`/predict?${params.toString()}`, formData, {
    headers: {
      'Content-Type': 'multipart/form-data'
    }
  })
}

// 批量图片推理
export const predictBatch = (files, modelPath = 'yolov8n.pt', config = {}) => {
  const formData = new FormData()

  files.forEach((file) => {
    formData.append('files', file)
  })

  // 构建查询参数
  const params = new URLSearchParams()
  params.append('model_path', modelPath)

  // 添加配置参数到查询字符串
  Object.keys(config).forEach((key) => {
    if (config[key] !== undefined && config[key] !== null) {
      params.append(key, config[key])
    }
  })

  return api.post(`/predict/batch?${params.toString()}`, formData, {
    headers: {
      'Content-Type': 'multipart/form-data'
    }
  })
}

// 导出模型
export const exportModel = async (modelPath, config, options = {}) => {
  // API health alone does not mean a compute worker is available.
  await api.get('/ready', { signal: options.signal })
  const submission = await api.post('/export', config, {
    params: { model_path: modelPath },
    signal: options.signal
  })
  options.onSubmitted?.(submission)
  return waitForTask(submission, options)
}

// 删除任务
export const deleteTask = (taskId) => {
  return api.delete(`/task/${taskId}`)
}

// 删除单个数据集
export const deleteDataset = (datasetId) => {
  return api.delete(`/datasets/${datasetId}`)
}

// 批量删除数据集
export const batchDeleteDatasets = (datasetIds) => {
  return api.post('/datasets/batch/delete', {
    dataset_ids: datasetIds
  })
}

// 下载模型
export const downloadModel = (modelName) => {
  return api.get(`/download/model/${modelName}`, {
    responseType: 'blob'
  })
}

// 实时推理相关API
export const getRealtimeStats = (sessionId) => {
  return api.get(`/realtime/stats/${sessionId}`)
}

export const listRealtimeSessions = () => {
  return api.get('/realtime/sessions')
}

export const stopRealtimeSession = (sessionId) => {
  return api.delete(`/realtime/session/${sessionId}`)
}

// 视频源管理API
export const uploadVideoFile = (file, onProgress) => {
  const formData = new FormData()
  formData.append('file', file)

  return api.post('/upload/video', formData, {
    headers: {
      'Content-Type': 'multipart/form-data'
    },
    onUploadProgress: uploadProgress(onProgress)
  })
}

export const getVideoSources = () => {
  return api.get('/video/sources')
}

export const addVideoSource = (config) => {
  return api.post('/video/source/add', config)
}

export const deleteVideoSource = (sourceId) => {
  return api.delete(`/video/source/${sourceId}`)
}

export const testVideoSource = (config) => {
  return api.post('/video/source/test', config)
}

// 数据标注视频相关API
export const uploadAnnotationVideo = (file, onProgress) => {
  const formData = new FormData()
  formData.append('file', file)

  return api.post('/annotation/video/upload', formData, {
    headers: {
      'Content-Type': 'multipart/form-data'
    },
    timeout: 120000, // 2分钟超时
    onUploadProgress: uploadProgress(onProgress)
  })
}

export const extractVideoFrames = (videoId, videoPath, frameInterval = 1, maxFrames = 100) => {
  return api
    .post('/annotation/video/extract-frames', null, {
      params: {
        video_id: videoId,
        video_path: videoPath,
        frame_interval: frameInterval,
        max_frames: maxFrames
      },
      timeout: 120000 // 2分钟超时
    })
    .then(waitForTask)
}

// AI辅助标注
export const aiAssistAnnotation = (imageData, modelPath = 'yolo11n.pt', confidence = 0.25) => {
  return api.post(
    '/annotation/ai-assist',
    {
      image_data: imageData,
      model_path: modelPath,
      confidence: confidence
    },
    {
      timeout: 30000 // 30秒超时
    }
  )
}

// 九宫格推理相关API
export const getGridSessions = () => {
  return api.get('/grid/sessions')
}

export const stopGridSession = (gridId) => {
  return api.delete(`/grid/session/${gridId}`)
}

// 九宫格WebSocket连接工具
export class GridWebSocket {
  constructor(gridId) {
    this.gridId = gridId
    this.websocket = null
    this.messageHandlers = {}
    this.isConnected = false
  }

  async connect() {
    await ensureVisionSession()
    return new Promise((resolve, reject) => {
      try {
        this.websocket = new WebSocket(visionSocketUrl(`/ws/grid/${this.gridId}`))

        this.websocket.onopen = () => {
          this.isConnected = true
          console.log(`九宫格WebSocket连接已建立: ${this.gridId}`)
          resolve()
        }

        this.websocket.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data)
            this.handleMessage(data)
          } catch (error) {
            console.error('解析九宫格WebSocket消息失败:', error)
          }
        }

        this.websocket.onerror = (error) => {
          console.error('九宫格WebSocket错误:', error)
          reject(error)
        }

        this.websocket.onclose = () => {
          this.isConnected = false
          console.log('九宫格WebSocket连接已关闭')
          if (this.messageHandlers['close']) {
            this.messageHandlers['close']()
          }
        }
      } catch (error) {
        reject(error)
      }
    })
  }

  disconnect() {
    if (this.websocket) {
      this.websocket.close()
      this.websocket = null
      this.isConnected = false
    }
  }

  send(message) {
    if (this.websocket && this.isConnected) {
      this.websocket.send(JSON.stringify(message))
    } else {
      console.warn('九宫格WebSocket未连接，无法发送消息')
    }
  }

  on(eventType, handler) {
    this.messageHandlers[eventType] = handler
  }

  handleMessage(data) {
    const handler = this.messageHandlers[data.type]
    if (handler) {
      handler(data)
    }
  }
}

// WebSocket连接工具
export class RealtimeWebSocket {
  constructor(sessionId) {
    this.sessionId = sessionId
    this.websocket = null
    this.messageHandlers = {}
    this.isConnected = false
  }

  async connect() {
    await ensureVisionSession()
    return new Promise((resolve, reject) => {
      try {
        this.websocket = new WebSocket(visionSocketUrl(`/ws/realtime/${this.sessionId}`))

        this.websocket.onopen = () => {
          this.isConnected = true
          console.log(`WebSocket连接已建立: ${this.sessionId}`)
          resolve()
        }

        this.websocket.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data)
            this.handleMessage(data)
          } catch (error) {
            console.error('解析WebSocket消息失败:', error)
          }
        }

        this.websocket.onerror = (error) => {
          console.error('WebSocket错误:', error)
          reject(error)
        }

        this.websocket.onclose = () => {
          this.isConnected = false
          console.log('WebSocket连接已关闭')
          if (this.messageHandlers['close']) {
            this.messageHandlers['close']()
          }
        }
      } catch (error) {
        reject(error)
      }
    })
  }

  disconnect() {
    if (this.websocket) {
      this.websocket.close()
      this.websocket = null
      this.isConnected = false
    }
  }

  send(message) {
    if (this.websocket && this.isConnected) {
      this.websocket.send(JSON.stringify(message))
    } else {
      console.warn('WebSocket未连接，无法发送消息')
    }
  }

  on(eventType, handler) {
    this.messageHandlers[eventType] = handler
  }

  handleMessage(data) {
    const handler = this.messageHandlers[data.type]
    if (handler) {
      handler(data)
    }
  }
}

export default api

/** @typedef {import('../types/api').TaskStatus} TaskStatus */
export const stopTask = (taskId) => api.post(`/stop/${encodeURIComponent(taskId)}`)
export function resourceUrl(url) {
  if (url?.startsWith('/api/')) return VISION_API + url.slice(4)
  if (url?.startsWith('/static/') || url?.startsWith('/download/')) return VISION_API + url
  return url
}

export function visionSocketUrl(path) {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}${VISION_API}${path}`
}
export async function waitForTask(submission, { signal, timeout = 86400000, onProgress } = {}) {
  if (!submission.task_id) return submission
  const start = Date.now()
  while (Date.now() - start < timeout) {
    signal?.throwIfAborted()
    const task = await api.get(`/status/${submission.task_id}`, { signal })
    onProgress?.(task)
    if (task.status === 'completed') return task.results
    if (['failed', 'cancelled'].includes(task.status)) throw new Error(task.message || '任务未完成')
    await new Promise((resolve, reject) => {
      const abort = () => {
        clearTimeout(timer)
        reject(signal.reason)
      }
      const timer = setTimeout(() => {
        signal?.removeEventListener('abort', abort)
        resolve()
      }, 1500)
      signal?.addEventListener('abort', abort, { once: true })
    })
  }
  throw new Error('等待任务超时，可在任务列表查看结果')
}
export async function apiFetch(url, options = {}) {
  const target = resourceUrl(url)
  if (!target.startsWith(VISION_API + '/')) return window.fetch(target, options)
  const request = {
    signal: getApplicationRequestSignal(),
    ...options,
    credentials: 'same-origin'
  }
  await ensureVisionSession()
  const response = await window.fetch(target, request)
  if (response.status !== 401) return response
  await ensureVisionSession(true)
  return window.fetch(target, request)
}

// 读取后端实际生效的数据集上传限制。
export const getDatasetLimits = () => api.get('/datasets/limits')
