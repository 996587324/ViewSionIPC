<template>
  <div class="realtime-inference">
    <div class="realtime-header">
      <h3>实时推理监控</h3>
      <div class="control-buttons">
        <el-button :disabled="isInitializing || isStreaming" @click="showSourceDialog = true">
          <el-icon><VideoCamera /></el-icon>
          选择视频源
        </el-button>

        <el-button
          v-if="!isStreaming"
          type="primary"
          @click="startStream"
          :loading="isInitializing"
          :disabled="!currentSource"
        >
          <el-icon><VideoPlay /></el-icon>
          开始监控
        </el-button>
        <el-button v-else type="danger" @click="stopStream()">
          <el-icon><VideoPause /></el-icon>
          停止监控
        </el-button>

        <el-button @click="showConfigDialog = true">
          <el-icon><Setting /></el-icon>
          配置
        </el-button>
      </div>
    </div>

    <div class="realtime-content">
      <el-row :gutter="20">
        <!-- 视频显示区域 -->
        <el-col :xs="24" :lg="16">
          <el-card class="video-panel">
            <template #header>
              <div class="panel-header">
                <div class="video-source-info">
                  <span>实时视频流</span>
                  <el-tag v-if="currentSource" type="info" size="small">
                    {{ currentSource.name }} ({{ currentSource.type }})
                  </el-tag>
                  <el-tag size="small" effect="plain">
                    {{ config.inference_mode === 'detect' ? '逐帧检测' : '目标跟踪' }}
                  </el-tag>
                </div>
                <div class="video-controls">
                  <el-switch
                    v-model="config.show_labels"
                    active-text="显示标注"
                    inactive-text="原始视频"
                    @change="updateConfig"
                  />
                </div>
              </div>
            </template>

            <div class="video-container">
              <video
                ref="videoElement"
                class="video-stream"
                :class="{ hidden: !isStreaming }"
                autoplay
                muted
                playsinline
              ></video>

              <canvas
                ref="canvasElement"
                class="video-canvas"
                :class="{ hidden: !isStreaming }"
              ></canvas>

              <div v-if="!isStreaming" class="video-placeholder">
                <el-empty description="点击开始监控按钮启动实时推理">
                  <el-icon size="64"><VideoCamera /></el-icon>
                </el-empty>
              </div>

              <!-- 检测信息叠加 -->
              <div v-if="isStreaming && currentDetections.length > 0" class="detection-overlay">
                <div class="detection-count"> 检测到 {{ currentDetections.length }} 个目标 </div>
              </div>
            </div>
          </el-card>
        </el-col>

        <!-- 统计和控制面板 -->
        <el-col :xs="24" :lg="8">
          <!-- 实时统计 -->
          <el-card class="stats-panel">
            <template #header>
              <span>实时统计</span>
            </template>

            <div class="stat-grid">
              <div class="stat-item">
                <div class="stat-value">{{ stats.frames_processed || 0 }}</div>
                <div class="stat-label">处理帧数</div>
              </div>
              <div class="stat-item">
                <div class="stat-value">{{ stats.total_detections || 0 }}</div>
                <div class="stat-label">总检测数</div>
              </div>
              <div class="stat-item">
                <div class="stat-value">{{ stats.current_fps || 0 }}fps</div>
                <div class="stat-label">当前帧率</div>
              </div>
              <div class="stat-item">
                <div class="stat-value">{{ stats.avg_inference_time || 0 }}ms</div>
                <div class="stat-label">平均推理时间</div>
              </div>
            </div>
          </el-card>

          <!-- 检测结果 -->
          <el-card class="detections-panel">
            <template #header>
              <span>当前检测结果</span>
            </template>

            <div class="detections-list">
              <div
                v-for="detection in currentDetections"
                :key="detection.id"
                class="detection-item"
              >
                <div class="detection-info">
                  <span class="detection-class">{{ detection.class }}</span>
                  <span class="detection-confidence">
                    {{ (detection.confidence * 100).toFixed(1) }}%
                  </span>
                </div>
                <div class="detection-coords">
                  位置: ({{ detection.bbox.center_x }}, {{ detection.bbox.center_y }})
                  <br />
                  大小: {{ detection.bbox.width }} × {{ detection.bbox.height }}
                </div>
              </div>

              <div v-if="currentDetections.length === 0" class="empty-detections">
                <el-empty description="暂无检测结果" />
              </div>
            </div>
          </el-card>

          <!-- 性能监控 -->
          <el-card class="performance-panel">
            <template #header>
              <span>性能监控</span>
            </template>

            <div class="performance-chart">
              <canvas ref="performanceChart" width="300" height="150"></canvas>
            </div>
          </el-card>
        </el-col>
      </el-row>
    </div>

    <!-- 配置对话框 -->
    <el-dialog v-model="showConfigDialog" title="实时推理配置" width="500px">
      <el-form :model="config" label-width="120px">
        <el-form-item label="选择模型">
          <el-select v-model="config.model_path" placeholder="选择模型">
            <el-option
              v-for="model in availableModels"
              :key="model.path"
              :label="model.display_name || model.name"
              :value="model.path"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="推理模式">
          <el-select
            v-model="config.inference_mode"
            :disabled="isStreaming || isInitializing"
            style="width: 100%"
          >
            <el-option label="逐帧检测（标签检查）" value="detect" />
            <el-option label="目标跟踪（显示跟踪 ID）" value="track" />
          </el-select>
        </el-form-item>

        <el-form-item label="置信度阈值">
          <el-slider
            v-model="config.confidence"
            :min="0.1"
            :max="1"
            :step="0.05"
            show-input
            input-size="small"
          />
        </el-form-item>

        <el-form-item label="IoU阈值">
          <el-slider
            v-model="config.iou_threshold"
            :min="0.1"
            :max="1"
            :step="0.05"
            show-input
            input-size="small"
          />
        </el-form-item>

        <el-form-item label="最大帧率">
          <el-input-number v-model="config.max_fps" :min="1" :max="30" controls-position="right" />
        </el-form-item>

        <el-form-item label="跳帧数">
          <el-input-number
            v-model="config.frame_skip"
            :min="1"
            :max="10"
            controls-position="right"
          />
        </el-form-item>

        <el-form-item label="显示选项">
          <el-checkbox v-model="config.show_labels">显示检测框</el-checkbox>
          <el-checkbox v-model="config.show_confidence">显示置信度</el-checkbox>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="showConfigDialog = false">取消</el-button>
        <el-button type="primary" @click="applyConfig">应用配置</el-button>
      </template>
    </el-dialog>

    <!-- 视频源选择对话框 -->
    <el-dialog v-model="showSourceDialog" title="选择视频源" width="800px">
      <div class="source-selection">
        <el-tabs v-model="activeSourceTab" type="card">
          <!-- 摄像头 -->
          <el-tab-pane label="摄像头" name="webcam">
            <div
              class="source-option"
              @click="selectSource({ id: 'webcam', name: '摄像头', type: 'webcam', url: '' })"
            >
              <el-icon size="48"><VideoCamera /></el-icon>
              <h4>本地摄像头</h4>
              <p>使用浏览器访问本地摄像头进行实时监控</p>
              <p v-if="!cameraContextReady">
                局域网 HTTP 地址无法访问摄像头。请使用 HTTPS，或在服务所在电脑通过 localhost 打开。
              </p>
            </div>
          </el-tab-pane>

          <!-- 监控探头 -->
          <el-tab-pane label="监控探头" name="rtsp">
            <div class="rtsp-config">
              <el-form :model="rtspConfig" label-width="100px">
                <el-form-item label="探头名称">
                  <el-input v-model="rtspConfig.name" placeholder="输入探头名称" />
                </el-form-item>
                <el-form-item label="RTSP地址">
                  <el-input
                    v-model="rtspConfig.url"
                    placeholder="rtsp://username:password@ip:port/path"
                  />
                </el-form-item>
                <el-form-item label="分辨率">
                  <el-select v-model="rtspConfig.resolution">
                    <el-option label="1920x1080" value="1920x1080" />
                    <el-option label="1280x720" value="1280x720" />
                    <el-option label="640x480" value="640x480" />
                  </el-select>
                </el-form-item>
                <el-form-item>
                  <el-button @click="testRtspConnection" :loading="testingRtsp">
                    测试连接
                  </el-button>
                  <el-button type="primary" @click="addRtspSource" :disabled="!rtspConfig.url">
                    添加探头
                  </el-button>
                </el-form-item>
              </el-form>

              <!-- 已添加的RTSP源 -->
              <div v-if="rtspSources.length > 0" class="existing-sources">
                <h4>已添加的监控探头</h4>
                <div class="source-list">
                  <div
                    v-for="source in rtspSources"
                    :key="source.id"
                    class="source-item"
                    @click="selectSource(source)"
                  >
                    <div class="source-info">
                      <el-icon><Monitor /></el-icon>
                      <div>
                        <div class="source-name">{{ source.name }}</div>
                        <div class="source-url">{{ source.url }}</div>
                      </div>
                    </div>
                    <el-button
                      size="small"
                      type="danger"
                      v-if="isAdmin"
                      @click.stop="deleteSource(source.id)"
                    >
                      删除
                    </el-button>
                  </div>
                </div>
              </div>
            </div>
          </el-tab-pane>

          <!-- 视频文件 -->
          <el-tab-pane label="视频文件" name="file">
            <div class="file-upload">
              <el-upload
                ref="videoUploadRef"
                :show-file-list="false"
                :before-upload="handleVideoUpload"
                accept="video/*"
                drag
              >
                <el-icon size="48"><VideoPlay /></el-icon>
                <div class="el-upload__text"> 将视频文件拖到此处，或<em>点击上传</em> </div>
                <div class="el-upload__tip"> 支持 MP4、AVI、MOV 等格式 </div>
              </el-upload>

              <!-- 已上传的视频文件 -->
              <div v-if="videoFiles.length > 0" class="existing-videos">
                <h4>已上传的视频文件</h4>
                <div class="video-list">
                  <div
                    v-for="video in videoFiles"
                    :key="video.id"
                    class="video-item"
                    @click="selectSource(video)"
                  >
                    <div class="video-info">
                      <el-icon><VideoPlay /></el-icon>
                      <div>
                        <div class="video-name">{{ video.name }}</div>
                        <div class="video-details">
                          {{ video.resolution }} • {{ formatDuration(video.duration) }} •
                          {{ formatFileSize(video.size) }}
                        </div>
                      </div>
                    </div>
                    <el-button
                      size="small"
                      type="danger"
                      v-if="isAdmin"
                      @click.stop="deleteSource(video.id)"
                    >
                      删除
                    </el-button>
                  </div>
                </div>
              </div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>

      <template #footer>
        <el-button @click="showSourceDialog = false">取消</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
  import { Monitor, Setting, VideoCamera, VideoPause, VideoPlay } from '@element-plus/icons-vue'
  import { ref, reactive, onMounted, onUnmounted, nextTick } from 'vue'
  import { ElMessage } from 'element-plus'
  import {
    getModels,
    getVideoSources,
    uploadVideoFile,
    addVideoSource,
    deleteVideoSource,
    testVideoSource,
    visionSocketUrl
  } from '../utils/api'
  import { ensureVisionSession } from '@/api/vision-session'
  import { useAccess } from '../composables/useAccess'
  const { isAdmin } = useAccess()

  // 响应式数据
  const isStreaming = ref(false)
  const isInitializing = ref(false)
  const cameraContextReady = window.isSecureContext
  let streamAttempt = 0
  const showConfigDialog = ref(false)
  const showSourceDialog = ref(false)
  const activeSourceTab = ref('webcam')
  const videoElement = ref(null)
  const canvasElement = ref(null)
  const performanceChart = ref(null)
  const videoUploadRef = ref(null)

  // WebSocket连接
  let websocket = null
  let sessionId = null

  // 媒体流相关
  let mediaStream = null
  let animationFrameId = null

  // 配置
  const config = reactive({
    model_path: 'yolov8n.pt',
    inference_mode: 'detect',
    confidence: 0.25,
    iou_threshold: 0.7,
    max_fps: 10,
    frame_skip: 1,
    show_labels: true,
    show_confidence: true,
    source_type: 'webcam',
    source_url: '',
    loop_video: true
  })

  // 当前选中的视频源
  const currentSource = ref(null)

  // RTSP配置
  const rtspConfig = reactive({
    name: '',
    url: '',
    resolution: '1280x720',
    fps: 30
  })

  // 视频源列表
  const rtspSources = ref([])
  const videoFiles = ref([])
  const testingRtsp = ref(false)

  // 统计数据
  const stats = reactive({
    frames_processed: 0,
    total_detections: 0,
    current_fps: 0,
    avg_inference_time: 0
  })

  // 当前检测结果
  const currentDetections = ref([])

  // 可用模型列表
  const availableModels = ref([])

  // 性能数据
  const performanceData = ref({
    fps: [],
    inferenceTime: [],
    timestamps: []
  })

  // 方法
  const generateSessionId = () => {
    return 'session_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9)
  }

  const loadAvailableModels = async () => {
    try {
      const response = await getModels()
      availableModels.value = response.models.filter(
        (model) => model.type === 'pretrained' || model.type === 'trained'
      )
    } catch (error) {
      console.error('加载模型列表失败:', error)
    }
  }

  const loadVideoSources = async () => {
    try {
      const response = await getVideoSources()
      const sources = response.sources || []

      // 分类视频源
      rtspSources.value = sources.filter((s) => s.type === 'rtsp' || s.type === 'http')
      videoFiles.value = sources.filter((s) => s.type === 'file')
    } catch (error) {
      console.error('加载视频源失败:', error)
    }
  }

  const selectSource = (source) => {
    currentSource.value = source

    // 更新配置
    config.source_type = source.type
    config.source_url = source.url || ''

    showSourceDialog.value = false
    ElMessage.success(`已选择视频源: ${source.name}`)
  }

  const handleVideoUpload = async (file) => {
    try {
      ElMessage.info('正在上传视频文件...')

      const response = await uploadVideoFile(file, (progress) => {
        // 可以显示上传进度
        console.log(`上传进度: ${progress}%`)
      })

      ElMessage.success('视频上传成功')

      // 刷新视频源列表
      await loadVideoSources()

      // 自动选择刚上传的视频
      const uploadedVideo = {
        id: response.video_id,
        name: response.video_info.name,
        type: 'file',
        url: response.video_info.path,
        duration: response.video_info.duration,
        resolution: `${response.video_info.width}x${response.video_info.height}`,
        size: response.video_info.size
      }

      selectSource(uploadedVideo)
    } catch (error) {
      console.error('视频上传错误:', error)
    }

    return false // 阻止默认上传
  }

  const testRtspConnection = async () => {
    if (!rtspConfig.url) {
      ElMessage.warning('请输入RTSP地址')
      return
    }

    testingRtsp.value = true

    try {
      const response = await testVideoSource({
        source_type: 'rtsp',
        source_url: rtspConfig.url,
        name: rtspConfig.name,
        resolution: rtspConfig.resolution,
        fps: rtspConfig.fps
      })

      if (response.status === 'success') {
        ElMessage.success('RTSP连接测试成功')
      } else {
        ElMessage.error(`连接测试失败: ${response.message}`)
      }
    } catch (error) {
      ElMessage.error('连接测试失败')
      console.error('RTSP测试错误:', error)
    } finally {
      testingRtsp.value = false
    }
  }

  const addRtspSource = async () => {
    if (!rtspConfig.url) {
      ElMessage.warning('请输入RTSP地址')
      return
    }

    try {
      const response = await addVideoSource({
        source_type: 'rtsp',
        source_url: rtspConfig.url,
        name: rtspConfig.name || 'RTSP源',
        resolution: rtspConfig.resolution,
        fps: rtspConfig.fps
      })

      // 重置表单
      rtspConfig.name = ''
      rtspConfig.url = ''
      rtspConfig.resolution = '1280x720'
      rtspConfig.fps = 30

      // 刷新视频源列表
      await loadVideoSources()
    } catch (error) {
      ElMessage.error('添加监控探头失败')
      console.error('添加RTSP源错误:', error)
    }
  }

  const deleteSource = async (sourceId) => {
    try {
      await deleteVideoSource(sourceId)

      // 如果删除的是当前选中的源，清除选择
      if (currentSource.value && currentSource.value.id === sourceId) {
        currentSource.value = null
        config.source_type = 'webcam'
        config.source_url = ''
      }

      // 刷新视频源列表
      await loadVideoSources()
    } catch (error) {
      ElMessage.error('删除视频源失败')
      console.error('删除视频源错误:', error)
    }
  }

  const formatDuration = (seconds) => {
    const hours = Math.floor(seconds / 3600)
    const minutes = Math.floor((seconds % 3600) / 60)
    const secs = Math.floor(seconds % 60)

    if (hours > 0) {
      return `${hours}:${minutes.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
    } else {
      return `${minutes}:${secs.toString().padStart(2, '0')}`
    }
  }

  const formatFileSize = (bytes) => {
    if (bytes === 0) return '0 B'
    const k = 1024
    const sizes = ['B', 'KB', 'MB', 'GB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  const startStream = async () => {
    if (isInitializing.value || isStreaming.value) return
    const source = currentSource.value
    if (!source) {
      ElMessage.warning('请先选择视频源')
      return
    }
    const localCamera = source.type === 'webcam'
    if (localCamera && !cameraContextReady) {
      ElMessage.error('本机摄像头需要 HTTPS。若浏览器和服务在同一台电脑，请用 localhost 打开。')
      return
    }
    if (localCamera && !navigator.mediaDevices?.getUserMedia) {
      ElMessage.error('当前浏览器无法请求摄像头，请检查浏览器和系统的相机权限。')
      return
    }
    const attempt = ++streamAttempt
    isInitializing.value = true
    try {
      await ensureVisionSession()
      if (attempt !== streamAttempt) return
      if (localCamera) {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {
            width: { ideal: 640 },
            height: { ideal: 480 }
          }
        })
        if (attempt !== streamAttempt) {
          stream.getTracks().forEach((track) => track.stop())
          return
        }
        mediaStream = stream
        const video = videoElement.value
        video.srcObject = stream
        await video.play()
        if (attempt !== streamAttempt) return
        canvasElement.value.width = video.videoWidth
        canvasElement.value.height = video.videoHeight
      } else {
        // 对于RTSP/HTTP/文件源，由服务器端处理
        // 只需要初始化canvas
        const canvas = canvasElement.value
        canvas.width = 640
        canvas.height = 480
      }

      // 建立WebSocket连接
      sessionId = generateSessionId()

      const socket = new WebSocket(visionSocketUrl(`/ws/realtime/${sessionId}`))
      websocket = socket

      socket.onopen = () => {
        if (socket !== websocket) return
        console.log('WebSocket连接已建立')
        isStreaming.value = true
        isInitializing.value = false

        // 根据视频源类型选择处理方式
        if (localCamera) {
          // 摄像头：前端捕获帧
          startFrameCapture()
        } else {
          // RTSP/HTTP/文件：启动服务器端流处理
          startServerStream()
        }

        ElMessage.success('实时监控已启动')
      }

      socket.onmessage = (event) => {
        if (socket !== websocket) return
        const data = JSON.parse(event.data)
        if (['inference_result', 'error'].includes(data.type)) framePending = false
        handleWebSocketMessage(data)
      }

      socket.onerror = (error) => {
        if (socket !== websocket) return
        console.error('WebSocket错误:', error)
        ElMessage.error('WebSocket连接错误')
        stopStream(false)
      }

      socket.onclose = () => {
        if (socket !== websocket) return
        ElMessage.warning(isStreaming.value ? '推理连接已断开' : '无法建立推理连接')
        stopStream(false)
      }
    } catch (error) {
      if (attempt !== streamAttempt) return
      console.error('启动实时监控失败:', error)
      const cameraErrors = {
        NotAllowedError: '摄像头权限未开启，请在浏览器站点设置和 Windows 相机隐私设置中允许访问。',
        NotFoundError: '未找到可用摄像头，请检查设备连接。',
        NotReadableError: '摄像头无法读取，请关闭正在使用它的应用后重试。',
        OverconstrainedError: '摄像头不支持当前采集参数。'
      }
      ElMessage.error(
        (localCamera && cameraErrors[error.name]) || error.message || '启动实时监控失败'
      )
      stopStream(false)
    }
  }

  const stopStream = (notify = true) => {
    streamAttempt++
    isStreaming.value = false
    isInitializing.value = false
    framePending = false
    clearTimeout(captureTimer)

    // 停止动画帧
    if (animationFrameId) {
      cancelAnimationFrame(animationFrameId)
      animationFrameId = null
    }

    // 关闭WebSocket
    if (websocket) {
      const socket = websocket
      websocket = null
      socket.close()
    }

    // 停止媒体流
    if (mediaStream) {
      mediaStream.getTracks().forEach((track) => track.stop())
      mediaStream = null
    }

    // 清理视频元素
    if (videoElement.value) {
      videoElement.value.srcObject = null
    }

    // 重置数据
    currentDetections.value = []

    if (notify) ElMessage.info('实时监控已停止')
  }

  let framePending = false
  let captureTimer
  const startFrameCapture = () => {
    let frameCount = 0
    // Create a temporary canvas for capturing frames to avoid interfering with the display canvas.
    const captureCanvas = document.createElement('canvas')
    const captureCtx = captureCanvas.getContext('2d', { willReadFrequently: true })

    const captureFrame = () => {
      if (!isStreaming.value || !websocket || websocket.readyState !== WebSocket.OPEN) {
        return
      }
      if (framePending || websocket.bufferedAmount > 1024 * 1024) {
        animationFrameId = requestAnimationFrame(captureFrame)
        return
      }

      const video = videoElement.value

      // Wait until the video is ready and has dimensions before capturing.
      if (currentSource.value.type === 'webcam' && (!video || video.videoWidth === 0)) {
        animationFrameId = requestAnimationFrame(captureFrame)
        return
      }

      // 跳帧处理
      frameCount++
      if (frameCount % config.frame_skip !== 0) {
        animationFrameId = requestAnimationFrame(captureFrame)
        return
      }

      let message = {
        type: 'frame',
        config: config
      }

      // 根据视频源类型处理
      if (currentSource.value.type === 'webcam') {
        // 摄像头：从前端捕获帧
        const video = videoElement.value

        // Ensure the capture canvas has the same dimensions as the video.
        if (
          captureCanvas.width !== video.videoWidth ||
          captureCanvas.height !== video.videoHeight
        ) {
          captureCanvas.width = video.videoWidth
          captureCanvas.height = video.videoHeight
        }

        // Draw the current video frame to the temporary canvas.
        captureCtx.drawImage(video, 0, 0, captureCanvas.width, captureCanvas.height)

        // Get image data from the temporary canvas.
        const imageData = captureCanvas.toDataURL('image/jpeg', 0.8)
        message.data = imageData
      } else {
        // RTSP/HTTP/文件：由服务器端处理，只发送配置
        // 服务器会根据source_type和source_url自动获取帧
      }

      try {
        websocket.send(JSON.stringify(message))
        framePending = true
      } catch (error) {
        console.error('发送帧数据失败:', error)
      }

      // 控制帧率
      const delay = 1000 / config.max_fps
      captureTimer = setTimeout(() => {
        animationFrameId = requestAnimationFrame(captureFrame)
      }, delay)
    }

    captureFrame()
  }

  const startServerStream = () => {
    if (!websocket || websocket.readyState !== WebSocket.OPEN) {
      return
    }

    // 发送启动服务器端视频流的消息
    const message = {
      type: 'start_server_stream',
      config: config
    }

    try {
      websocket.send(JSON.stringify(message))
      console.log('已启动服务器端视频流处理')
    } catch (error) {
      console.error('启动服务器端视频流失败:', error)
    }
  }

  const handleWebSocketMessage = (data) => {
    switch (data.type) {
      case 'inference_result':
        handleInferenceResult(data)
        break
      case 'error':
        ElMessage.error(data.message)
        break
      case 'config_updated':
        // ElMessage.success('配置已更新')
        break
      case 'server_stream_started':
        console.log('服务器端视频流已启动')
        break
    }
  }

  const handleInferenceResult = (data) => {
    // 更新检测结果
    currentDetections.value = data.detections || []

    // 更新统计数据
    if (data.stats) {
      Object.assign(stats, data.stats)
    }

    // 更新性能数据
    updatePerformanceData(data.stats.current_fps, data.inference_time)

    // 如果有标注图像，显示它
    if (data.annotated_image && config.show_labels) {
      displayAnnotatedImage(data.annotated_image)
    }
  }

  const displayAnnotatedImage = (base64Image) => {
    const canvas = canvasElement.value
    const ctx = canvas.getContext('2d')
    const img = new Image()

    img.onload = () => {
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    }

    img.src = base64Image
  }

  const updatePerformanceData = (fps, inferenceTime) => {
    const now = Date.now()

    performanceData.value.fps.push(fps)
    performanceData.value.inferenceTime.push(inferenceTime)
    performanceData.value.timestamps.push(now)

    // 保持最近50个数据点
    if (performanceData.value.fps.length > 50) {
      performanceData.value.fps.shift()
      performanceData.value.inferenceTime.shift()
      performanceData.value.timestamps.shift()
    }

    // 更新性能图表
    updatePerformanceChart()
  }

  const updatePerformanceChart = () => {
    const canvas = performanceChart.value
    if (!canvas) return

    const ctx = canvas.getContext('2d')
    const { fps, inferenceTime } = performanceData.value

    if (fps.length === 0) return

    // 清空画布
    ctx.clearRect(0, 0, canvas.width, canvas.height)

    // 绘制FPS曲线
    ctx.strokeStyle = '#409EFF'
    ctx.lineWidth = 2
    ctx.beginPath()

    const maxFps = Math.max(...fps, 10)
    const stepX = canvas.width / (fps.length - 1)

    fps.forEach((value, index) => {
      const x = index * stepX
      const y = canvas.height - (value / maxFps) * canvas.height

      if (index === 0) {
        ctx.moveTo(x, y)
      } else {
        ctx.lineTo(x, y)
      }
    })

    ctx.stroke()

    // 添加标签
    ctx.fillStyle = '#409EFF'
    ctx.font = '12px Arial'
    ctx.fillText('FPS', 10, 20)
  }

  const updateConfig = () => {
    if (websocket && websocket.readyState === WebSocket.OPEN) {
      const message = {
        type: 'config_update',
        config: config
      }
      websocket.send(JSON.stringify(message))
    }
  }

  const applyConfig = () => {
    updateConfig()
    showConfigDialog.value = false
  }

  // 生命周期
  onMounted(() => {
    loadAvailableModels()
    loadVideoSources()
  })

  onUnmounted(() => {
    stopStream(false)
  })
</script>

<style scoped>
  .realtime-inference {
    padding: 20px;
  }

  .realtime-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 20px;
  }

  .realtime-header h3 {
    margin: 0;
    color: #303133;
  }

  .control-buttons {
    display: flex;
    gap: 10px;
  }

  .video-panel {
    margin-bottom: 20px;
  }

  .panel-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .video-source-info {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .video-container {
    position: relative;
    width: 100%;
    height: 400px;
    max-height: 60vh;
    background: #f5f7fa;
    border-radius: 8px;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .video-stream,
  .video-canvas {
    width: 100%;
    height: 100%;
    object-fit: contain;
    position: absolute;
    top: 0;
    left: 0;
  }

  .video-stream.hidden,
  .video-canvas.hidden {
    display: none;
  }

  .video-placeholder {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    height: 100%;
    color: #909399;
  }

  .detection-overlay {
    position: absolute;
    top: 10px;
    right: 10px;
    background: rgba(0, 0, 0, 0.7);
    color: white;
    padding: 8px 12px;
    border-radius: 4px;
    font-size: 14px;
  }

  .stats-panel,
  .detections-panel,
  .performance-panel {
    margin-bottom: 20px;
  }

  .detections-panel {
    height: 400px;
  }

  .detections-panel .el-card__body {
    height: calc(100% - 60px);
    padding: 20px;
  }

  .stat-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 15px;
  }

  .stat-item {
    text-align: center;
    padding: 15px;
    background: #f9f9f9;
    border-radius: 8px;
  }

  .stat-value {
    font-size: 24px;
    font-weight: bold;
    color: #409eff;
    margin-bottom: 5px;
  }

  .stat-label {
    font-size: 12px;
    color: #909399;
  }

  .detections-list {
    height: 100%;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
  }

  .detection-item {
    padding: 10px;
    border: 1px solid #e4e7ed;
    border-radius: 6px;
    margin-bottom: 8px;
    background: #f9f9f9;
  }

  .detection-info {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 5px;
  }

  .detection-class {
    font-weight: bold;
    color: #303133;
  }

  .detection-confidence {
    color: #67c23a;
    font-weight: bold;
  }

  .detection-coords {
    font-size: 12px;
    color: #909399;
  }

  .empty-detections {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 200px;
  }

  .performance-chart {
    text-align: center;
  }

  .performance-chart canvas {
    border: 1px solid #e4e7ed;
    border-radius: 4px;
    background: white;
  }

  @media (max-width: 768px) {
    .realtime-header {
      flex-direction: column;
      gap: 15px;
      align-items: stretch;
    }

    .control-buttons {
      justify-content: center;
    }

    .video-container {
      height: 300px;
      max-height: 50vh;
    }

    .stat-grid {
      grid-template-columns: 1fr;
    }

    .detections-panel {
      height: 300px;
    }
  }

  /* 视频源选择样式 */
  .source-selection {
    min-height: 400px;
  }

  .source-option {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 40px;
    border: 2px dashed #dcdfe6;
    border-radius: 8px;
    cursor: pointer;
    transition: all 0.3s ease;
    text-align: center;
  }

  .source-option:hover {
    border-color: #409eff;
    background-color: #f0f9ff;
  }

  .source-option h4 {
    margin: 15px 0 10px;
    color: #303133;
  }

  .source-option p {
    color: #606266;
    margin: 0;
  }

  .rtsp-config {
    padding: 20px 0;
  }

  .existing-sources,
  .existing-videos {
    margin-top: 30px;
    padding-top: 20px;
    border-top: 1px solid #e4e7ed;
  }

  .existing-sources h4,
  .existing-videos h4 {
    margin: 0 0 15px;
    color: #303133;
  }

  .source-list,
  .video-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .source-item,
  .video-item {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 15px;
    border: 1px solid #e4e7ed;
    border-radius: 8px;
    cursor: pointer;
    transition: all 0.3s ease;
  }

  .source-item:hover,
  .video-item:hover {
    background-color: #f5f7fa;
    border-color: #409eff;
  }

  .source-info,
  .video-info {
    display: flex;
    align-items: center;
    gap: 12px;
    flex: 1;
  }

  .source-name,
  .video-name {
    font-weight: bold;
    color: #303133;
    margin-bottom: 4px;
  }

  .source-url,
  .video-details {
    font-size: 12px;
    color: #909399;
  }

  .file-upload {
    padding: 20px 0;
  }

  .file-upload .el-upload {
    width: 100%;
  }

  .file-upload .el-upload-dragger {
    width: 100%;
    height: 180px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
  }

  @media (max-width: 768px) {
    .source-selection {
      min-height: auto;
    }

    .source-option {
      padding: 20px;
    }

    .source-item,
    .video-item {
      flex-direction: column;
      align-items: stretch;
      gap: 10px;
    }

    .source-info,
    .video-info {
      justify-content: center;
      text-align: center;
    }
  }
</style>
