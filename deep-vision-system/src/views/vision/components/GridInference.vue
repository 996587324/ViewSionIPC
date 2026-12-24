<template>
  <div class="grid-inference">
    <div class="grid-header">
      <div class="grid-info">
        <h3>九宫格实时监控</h3>
        <el-tag v-if="isGridActive" type="success" size="small">
          {{ activeSourcesCount }}/{{ totalGridCells }} 个视频源活跃
        </el-tag>
      </div>

      <div class="grid-controls">
        <el-button @click="showGridConfigDialog = true">
          <el-icon><Grid /></el-icon>
          配置九宫格
        </el-button>

        <el-button
          v-if="!isGridActive"
          type="primary"
          @click="startGrid"
          :loading="isInitializing"
          :disabled="configuredSources.length === 0"
        >
          <el-icon><VideoPlay /></el-icon>
          启动监控
        </el-button>

        <el-button v-else type="danger" @click="stopGrid">
          <el-icon><VideoPause /></el-icon>
          停止监控
        </el-button>

        <el-button @click="showStatsDialog = true" :disabled="!isGridActive">
          <el-icon><DataAnalysis /></el-icon>
          统计信息
        </el-button>
      </div>
    </div>

    <div class="grid-content">
      <!-- 九宫格视频显示 -->
      <div class="video-grid" :class="`grid-${gridSize.replace('x', '-')}`">
        <div
          v-for="(cell, index) in gridCells"
          :key="index"
          class="grid-cell"
          :class="{ active: cell.isActive, 'has-detections': cell.detections.length > 0 }"
        >
          <div class="cell-header">
            <span class="cell-title">{{ cell.source?.name || `格子 ${index + 1}` }}</span>
            <div class="cell-status">
              <el-tag v-if="cell.isActive" type="success" size="small">运行中</el-tag>
              <el-tag v-else type="info" size="small">未配置</el-tag>
            </div>
          </div>

          <div class="cell-content">
            <canvas
              :data-ref="`canvas_${index}`"
              class="cell-canvas"
              :class="{ hidden: !cell.isActive }"
            ></canvas>

            <div v-if="!cell.isActive" class="cell-placeholder">
              <el-icon size="32"><VideoCamera /></el-icon>
              <span>点击配置视频源</span>
            </div>

            <!-- 检测信息叠加 -->
            <div v-if="cell.detections.length > 0" class="cell-overlay">
              <span class="detection-count">{{ cell.detections.length }}</span>
            </div>

            <!-- 性能信息 -->
            <div v-if="cell.isActive" class="cell-stats">
              <span class="fps-info">{{ cell.stats.current_fps || 0 }}fps</span>
              <span class="time-info">{{ cell.stats.avg_inference_time || 0 }}ms</span>
            </div>
          </div>
        </div>
      </div>

      <!-- 全局统计面板 -->
      <div class="global-stats">
        <el-card class="stats-card">
          <template #header>
            <span>全局统计</span>
          </template>

          <div class="stats-grid">
            <div class="stat-item">
              <div class="stat-value">{{ globalStats.total_frames }}</div>
              <div class="stat-label">总处理帧数</div>
            </div>
            <div class="stat-item">
              <div class="stat-value">{{ globalStats.total_detections }}</div>
              <div class="stat-label">总检测数</div>
            </div>
            <div class="stat-item">
              <div class="stat-value">{{ globalStats.avg_fps }}fps</div>
              <div class="stat-label">平均帧率</div>
            </div>
            <div class="stat-item">
              <div class="stat-value">{{ globalStats.avg_inference_time }}ms</div>
              <div class="stat-label">平均推理时间</div>
            </div>
          </div>
        </el-card>
      </div>
    </div>

    <!-- 九宫格配置对话框 -->
    <el-dialog v-model="showGridConfigDialog" title="九宫格配置" width="900px" top="5vh">
      <div class="grid-config">
        <el-form :model="gridConfig" label-width="120px">
          <el-form-item label="九宫格大小">
            <el-radio-group v-model="gridConfig.grid_size" @change="updateGridSize">
              <el-radio value="2x2">2×2 (4个)</el-radio>
              <el-radio value="3x3">3×3 (9个)</el-radio>
              <el-radio value="2x3">2×3 (6个)</el-radio>
            </el-radio-group>
          </el-form-item>

          <el-form-item label="共享模型">
            <el-select v-model="gridConfig.shared_model" placeholder="选择模型">
              <el-option
                v-for="model in availableModels"
                :key="model.path"
                :label="model.display_name || model.name"
                :value="model.path"
              />
            </el-select>
          </el-form-item>

          <el-form-item label="置信度阈值">
            <el-slider
              v-model="gridConfig.shared_confidence"
              :min="0.1"
              :max="1"
              :step="0.05"
              show-input
              input-size="small"
            />
          </el-form-item>

          <el-form-item label="IoU阈值">
            <el-slider
              v-model="gridConfig.shared_iou_threshold"
              :min="0.1"
              :max="1"
              :step="0.05"
              show-input
              input-size="small"
            />
          </el-form-item>

          <el-form-item label="最大帧率">
            <el-input-number
              v-model="gridConfig.max_fps"
              :min="1"
              :max="15"
              controls-position="right"
            />
          </el-form-item>
        </el-form>

        <!-- 视频源配置网格 -->
        <div class="source-config-grid" :class="`config-grid-${gridSize.replace('x', '-')}`">
          <div
            v-for="(cell, index) in gridCells"
            :key="index"
            class="source-config-cell"
            @click="configureCell(index)"
          >
            <div class="config-cell-header">
              <span>格子 {{ index + 1 }}</span>
              <el-button
                v-if="cell.source"
                size="small"
                type="danger"
                @click.stop="clearCell(index)"
              >
                清空
              </el-button>
            </div>

            <div class="config-cell-content">
              <div v-if="cell.source" class="source-preview">
                <el-icon><VideoCamera /></el-icon>
                <div class="source-info">
                  <div class="source-name">{{ cell.source.name }}</div>
                  <div class="source-type">{{ cell.source.type }}</div>
                </div>
              </div>

              <div v-else class="source-placeholder">
                <el-icon size="24"><Plus /></el-icon>
                <span>点击添加视频源</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <template #footer>
        <el-button @click="showGridConfigDialog = false">取消</el-button>
        <el-button type="primary" @click="saveGridConfig">保存配置</el-button>
      </template>
    </el-dialog>

    <!-- 视频源选择对话框 -->
    <el-dialog v-model="showSourceSelectDialog" title="选择视频源" width="800px">
      <div class="source-selection">
        <el-tabs v-model="activeSourceTab" type="card">
          <!-- 摄像头 -->
          <el-tab-pane label="摄像头" name="webcam">
            <div class="source-option" @click="emit('show-source-dialog')">
              <el-icon size="48"><VideoCamera /></el-icon>
              <h4>本地摄像头</h4>
              <p>本机摄像头请在实时推理模式使用。点击切换。</p>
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
                    @click="selectSourceForCell(source)"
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
                    @click="selectSourceForCell(video)"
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
        <el-button @click="showSourceSelectDialog = false">取消</el-button>
      </template>
    </el-dialog>

    <!-- 统计信息对话框 -->
    <el-dialog v-model="showStatsDialog" title="九宫格统计信息" width="800px">
      <div class="detailed-stats">
        <el-row :gutter="20">
          <el-col :span="12">
            <el-card class="stats-summary">
              <template #header>
                <span>总体统计</span>
              </template>

              <div class="summary-stats">
                <div class="summary-item">
                  <span class="summary-label">活跃源数量:</span>
                  <span class="summary-value">{{ activeSourcesCount }}</span>
                </div>
                <div class="summary-item">
                  <span class="summary-label">总处理帧数:</span>
                  <span class="summary-value">{{ globalStats.total_frames }}</span>
                </div>
                <div class="summary-item">
                  <span class="summary-label">总检测数量:</span>
                  <span class="summary-value">{{ globalStats.total_detections }}</span>
                </div>
                <div class="summary-item">
                  <span class="summary-label">运行时长:</span>
                  <span class="summary-value">{{ formatDuration(gridRunningTime) }}</span>
                </div>
              </div>
            </el-card>
          </el-col>

          <el-col :span="12">
            <el-card class="performance-chart">
              <template #header>
                <span>性能趋势</span>
              </template>

              <canvas ref="gridPerformanceChart" width="300" height="200"></canvas>
            </el-card>
          </el-col>
        </el-row>

        <!-- 各格子详细统计 -->
        <el-card class="cells-stats">
          <template #header>
            <span>各格子统计</span>
          </template>

          <el-table :data="cellsStatsData" size="small">
            <el-table-column prop="position" label="位置" width="80" />
            <el-table-column prop="source_name" label="视频源" />
            <el-table-column prop="frames_processed" label="处理帧数" width="100" />
            <el-table-column prop="total_detections" label="检测数" width="80" />
            <el-table-column prop="current_fps" label="FPS" width="80" />
            <el-table-column prop="avg_inference_time" label="推理时间(ms)" width="120" />
          </el-table>
        </el-card>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
  import {
    DataAnalysis,
    Grid,
    Monitor,
    Plus,
    VideoCamera,
    VideoPause,
    VideoPlay
  } from '@element-plus/icons-vue'
  import { ref, reactive, computed, onMounted, onUnmounted, nextTick } from 'vue'
  import { ElMessage, ElNotification } from 'element-plus'
  import {
    getModels,
    getVideoSources,
    uploadVideoFile,
    addVideoSource,
    deleteVideoSource,
    testVideoSource,
    GridWebSocket,
    visionSocketUrl
  } from '../utils/api'
  import { ensureVisionSession } from '@/api/vision-session'
  import { useAccess } from '../composables/useAccess'
  const { isAdmin } = useAccess()

  // 响应式数据
  const isGridActive = ref(false)
  const isInitializing = ref(false)
  const showGridConfigDialog = ref(false)
  const showSourceSelectDialog = ref(false)
  const showStatsDialog = ref(false)
  const activeSourceTab = ref('available')
  const currentConfigCellIndex = ref(-1)

  // WebSocket连接
  let gridWebsocket = null
  let gridId = null

  // 九宫格配置
  const gridConfig = reactive({
    grid_name: '九宫格监控',
    grid_size: '3x3',
    shared_model: 'yolov8n.pt',
    shared_confidence: 0.25,
    shared_iou_threshold: 0.7,
    max_fps: 8,
    video_sources: []
  })

  // 网格大小和格子数据
  const gridSize = ref('3x3')
  const gridCells = ref([])
  const totalGridCells = computed(() => {
    const [rows, cols] = gridSize.value.split('x').map(Number)
    return rows * cols
  })

  // 可用资源
  const availableModels = ref([])
  const availableSources = ref([])
  const configuredSources = computed(() => gridCells.value.filter((cell) => cell.source))

  // 视频源管理（与RealtimeInference保持一致）
  const rtspSources = ref([])
  const videoFiles = ref([])
  const testingRtsp = ref(false)
  const videoUploadRef = ref(null)

  // RTSP配置
  const rtspConfig = reactive({
    name: '',
    url: '',
    resolution: '1280x720',
    fps: 30
  })

  // 统计数据
  const globalStats = reactive({
    total_frames: 0,
    total_detections: 0,
    avg_fps: 0,
    avg_inference_time: 0
  })

  const activeSourcesCount = computed(() => gridCells.value.filter((cell) => cell.isActive).length)

  const gridRunningTime = ref(0)
  const cellsStatsData = ref([])

  // 方法
  const generateGridId = () => {
    return 'grid_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9)
  }

  const initializeGrid = (size = '3x3') => {
    const [rows, cols] = size.split('x').map(Number)
    const cells = []

    for (let i = 0; i < rows * cols; i++) {
      cells.push({
        index: i,
        source: null,
        isActive: false,
        detections: [],
        stats: {
          frames_processed: 0,
          total_detections: 0,
          current_fps: 0,
          avg_inference_time: 0
        }
      })
    }

    gridCells.value = cells
    gridSize.value = size
  }

  const updateGridSize = (newSize) => {
    initializeGrid(newSize)
    gridConfig.video_sources = []
  }

  const configureCell = (index) => {
    currentConfigCellIndex.value = index
    showSourceSelectDialog.value = true
  }

  const clearCell = (index) => {
    gridCells.value[index].source = null
    gridCells.value[index].isActive = false
    gridCells.value[index].detections = []

    // 更新配置
    gridConfig.video_sources[index] = null
  }

  const selectSourceForCell = (source) => {
    const index = currentConfigCellIndex.value
    if (index >= 0 && index < gridCells.value.length) {
      gridCells.value[index].source = source
      gridConfig.video_sources[index] = source
    }

    showSourceSelectDialog.value = false
  }

  const saveGridConfig = () => {
    showGridConfigDialog.value = false
    ElMessage.success('九宫格配置已保存')
  }

  const startGrid = async () => {
    try {
      isInitializing.value = true

      if (configuredSources.value.length === 0) {
        ElMessage.warning('请至少配置一个视频源')
        return
      }

      // 建立WebSocket连接
      gridId = generateGridId()

      await ensureVisionSession()
      gridWebsocket = new WebSocket(visionSocketUrl(`/ws/grid/${gridId}`))

      gridWebsocket.onopen = async () => {
        console.log('九宫格WebSocket连接已建立')

        // 发送启动消息
        const message = {
          type: 'start_grid',
          config: {
            ...gridConfig,
            video_sources: gridConfig.video_sources.filter((source) => source !== null)
          }
        }

        gridWebsocket.send(JSON.stringify(message))
      }

      gridWebsocket.onmessage = (event) => {
        const data = JSON.parse(event.data)
        handleGridMessage(data)
      }

      gridWebsocket.onerror = (error) => {
        console.error('九宫格WebSocket错误:', error)
        ElMessage.error('九宫格连接错误')
        stopGrid()
      }

      gridWebsocket.onclose = () => {
        console.log('九宫格WebSocket连接已关闭')
        if (isGridActive.value) {
          ElMessage.warning('九宫格连接已断开')
          stopGrid()
        }
      }
    } catch (error) {
      console.error('启动九宫格失败:', error)
      ElMessage.error('启动九宫格监控失败')
      isInitializing.value = false
    }
  }

  const stopGrid = () => {
    isGridActive.value = false
    isInitializing.value = false

    // 发送停止消息
    if (gridWebsocket && gridWebsocket.readyState === WebSocket.OPEN) {
      gridWebsocket.send(JSON.stringify({ type: 'stop_grid' }))
    }

    // 关闭WebSocket
    if (gridWebsocket) {
      gridWebsocket.close()
      gridWebsocket = null
    }

    // 重置格子状态
    gridCells.value.forEach((cell) => {
      cell.isActive = false
      cell.detections = []
      cell.stats = {
        frames_processed: 0,
        total_detections: 0,
        current_fps: 0,
        avg_inference_time: 0
      }
    })

    // 重置全局统计
    Object.assign(globalStats, {
      total_frames: 0,
      total_detections: 0,
      avg_fps: 0,
      avg_inference_time: 0
    })

    ElMessage.info('九宫格监控已停止')
  }

  const handleGridMessage = (data) => {
    switch (data.type) {
      case 'grid_started':
        isGridActive.value = true
        isInitializing.value = false
        ElMessage.success(data.message)
        break

      case 'grid_stopped':
        isGridActive.value = false
        ElMessage.info(data.message)
        break

      case 'grid_cell_result':
        handleCellResult(data)
        break

      case 'error':
        ElMessage.error(data.message)
        break
    }
  }

  const handleCellResult = (data) => {
    const position = data.grid_position
    if (position < gridCells.value.length) {
      const cell = gridCells.value[position]

      // 更新检测结果
      cell.detections = data.detections || []
      cell.isActive = true

      // 更新统计
      if (data.stats) {
        Object.assign(cell.stats, data.stats)
      }

      // 显示标注图像
      if (data.annotated_image) {
        displayCellImage(position, data.annotated_image)
      }

      // 更新全局统计
      updateGlobalStats()
    }
  }

  const displayCellImage = (position, base64Image) => {
    nextTick(() => {
      const canvas = document.querySelector(`[data-ref="canvas_${position}"]`)
      if (canvas) {
        const ctx = canvas.getContext('2d')
        const img = new Image()

        img.onload = () => {
          canvas.width = canvas.offsetWidth
          canvas.height = canvas.offsetHeight
          ctx.clearRect(0, 0, canvas.width, canvas.height)
          ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
        }

        img.src = base64Image
      }
    })
  }

  const updateGlobalStats = () => {
    let totalFrames = 0
    let totalDetections = 0
    let totalFps = 0
    let totalInferenceTime = 0
    let activeCells = 0

    gridCells.value.forEach((cell) => {
      if (cell.isActive) {
        totalFrames += cell.stats.frames_processed
        totalDetections += cell.stats.total_detections
        totalFps += cell.stats.current_fps
        totalInferenceTime += cell.stats.avg_inference_time
        activeCells++
      }
    })

    globalStats.total_frames = totalFrames
    globalStats.total_detections = totalDetections
    globalStats.avg_fps = activeCells > 0 ? Math.round((totalFps / activeCells) * 10) / 10 : 0
    globalStats.avg_inference_time =
      activeCells > 0 ? Math.round((totalInferenceTime / activeCells) * 10) / 10 : 0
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

  const loadAvailableSources = async () => {
    try {
      const response = await getVideoSources()
      const sources = response.sources || []

      // 分类视频源
      availableSources.value = sources
      rtspSources.value = sources.filter((s) => s.type === 'rtsp' || s.type === 'http')
      videoFiles.value = sources.filter((s) => s.type === 'file')
    } catch (error) {
      console.error('加载视频源失败:', error)
    }
  }

  const handleVideoUpload = async (file) => {
    try {
      ElMessage.info('正在上传视频文件...')

      const response = await uploadVideoFile(file, (progress) => {
        console.log(`上传进度: ${progress}%`)
      })

      ElMessage.success('视频上传成功')

      // 刷新视频源列表
      await loadAvailableSources()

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

      selectSourceForCell(uploadedVideo)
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
      await loadAvailableSources()
    } catch (error) {
      ElMessage.error('添加监控探头失败')
      console.error('添加RTSP源错误:', error)
    }
  }

  const deleteSource = async (sourceId) => {
    try {
      await deleteVideoSource(sourceId)

      // 刷新视频源列表
      await loadAvailableSources()

      // 检查是否有格子使用了被删除的源
      gridCells.value.forEach((cell, index) => {
        if (cell.source && cell.source.id === sourceId) {
          clearCell(index)
        }
      })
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

  // 定义emits
  const emit = defineEmits(['show-source-dialog'])

  let runningTimer
  // 生命周期
  onMounted(() => {
    initializeGrid('3x3')
    loadAvailableModels()
    loadAvailableSources()

    // 定时更新运行时长
    runningTimer = setInterval(() => {
      if (isGridActive.value) {
        gridRunningTime.value++
      }
    }, 1000)
  })

  onUnmounted(() => {
    clearInterval(runningTimer)
    stopGrid()
  })
</script>

<style scoped>
  .grid-inference {
    padding: 20px;
  }

  .grid-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 30px;
  }

  .grid-info h3 {
    margin: 0 0 5px;
    color: #303133;
  }

  .grid-controls {
    display: flex;
    gap: 10px;
  }

  .grid-content {
    display: flex;
    flex-direction: column;
    gap: 20px;
  }

  /* 九宫格布局 */
  .video-grid {
    display: grid;
    gap: 10px;
    background: #f5f7fa;
    padding: 10px;
    border-radius: 8px;
    width: 100%;
    max-height: 80vh;
  }

  .grid-2-2 {
    grid-template-columns: repeat(2, 1fr);
    grid-template-rows: repeat(2, 1fr);
  }

  .grid-3-3 {
    grid-template-columns: repeat(3, 1fr);
    grid-template-rows: repeat(3, 1fr);
  }

  .grid-2-3 {
    grid-template-columns: repeat(3, 1fr);
    grid-template-rows: repeat(2, 1fr);
  }

  .grid-cell {
    background: white;
    border: 2px solid #e4e7ed;
    border-radius: 8px;
    overflow: hidden;
    aspect-ratio: 16/9;
    position: relative;
    transition: all 0.3s ease;
    min-height: 120px;
    max-height: 300px;
  }

  .grid-cell.active {
    border-color: #67c23a;
  }

  .grid-cell.has-detections {
    box-shadow: 0 0 10px rgba(103, 194, 58, 0.3);
  }

  .cell-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 8px 12px;
    background: #f9f9f9;
    border-bottom: 1px solid #e4e7ed;
    font-size: 12px;
  }

  .cell-title {
    font-weight: bold;
    color: #303133;
  }

  .cell-content {
    position: relative;
    height: calc(100% - 40px);
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .cell-canvas {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .cell-canvas.hidden {
    display: none;
  }

  .cell-placeholder {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    color: #909399;
    font-size: 12px;
  }

  .cell-overlay {
    position: absolute;
    top: 5px;
    right: 5px;
    background: rgba(103, 194, 58, 0.9);
    color: white;
    padding: 2px 6px;
    border-radius: 3px;
    font-size: 11px;
    font-weight: bold;
  }

  .cell-stats {
    position: absolute;
    bottom: 5px;
    left: 5px;
    display: flex;
    gap: 8px;
  }

  .fps-info,
  .time-info {
    background: rgba(0, 0, 0, 0.7);
    color: white;
    padding: 2px 6px;
    border-radius: 3px;
    font-size: 10px;
  }

  /* 全局统计面板 */
  .global-stats {
    width: 100%;
  }

  .stats-card {
    width: 100%;
  }

  .stats-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 15px;
  }

  .stat-item {
    text-align: center;
    padding: 15px;
    background: #f9f9f9;
    border-radius: 8px;
  }

  .stat-value {
    font-size: 20px;
    font-weight: bold;
    color: #409eff;
    margin-bottom: 5px;
  }

  .stat-label {
    font-size: 12px;
    color: #909399;
  }

  /* 配置对话框样式 */
  .source-config-grid {
    display: grid;
    gap: 10px;
    margin-top: 20px;
  }

  .config-grid-2-2 {
    grid-template-columns: repeat(2, 1fr);
  }

  .config-grid-3-3 {
    grid-template-columns: repeat(3, 1fr);
  }

  .config-grid-2-3 {
    grid-template-columns: repeat(3, 1fr);
  }

  .source-config-cell {
    border: 2px dashed #dcdfe6;
    border-radius: 8px;
    padding: 15px;
    cursor: pointer;
    transition: all 0.3s ease;
    min-height: 120px;
  }

  .source-config-cell:hover {
    border-color: #409eff;
    background-color: #f0f9ff;
  }

  .config-cell-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
    font-size: 12px;
    font-weight: bold;
    color: #606266;
  }

  .config-cell-content {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    height: 80px;
  }

  .source-preview {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .source-info {
    text-align: left;
  }

  .source-name {
    font-weight: bold;
    color: #303133;
    font-size: 14px;
  }

  .source-type {
    color: #909399;
    font-size: 12px;
  }

  .source-placeholder {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    color: #909399;
    font-size: 12px;
  }

  /* 视频源选择样式 - 与RealtimeInference保持一致 */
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

  /* 统计对话框 */
  .detailed-stats {
    padding: 10px 0;
  }

  .summary-stats {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .summary-item {
    display: flex;
    justify-content: space-between;
    padding: 8px 0;
    border-bottom: 1px solid #f0f0f0;
  }

  .summary-label {
    color: #606266;
    font-size: 14px;
  }

  .summary-value {
    color: #303133;
    font-weight: bold;
  }

  .cells-stats {
    margin-top: 20px;
  }

  /* 响应式设计 */
  @media (max-width: 1400px) {
    .video-grid {
      gap: 8px;
      padding: 8px;
    }

    .grid-cell {
      min-height: 100px;
      max-height: 250px;
    }

    .cell-header {
      padding: 6px 10px;
      font-size: 11px;
    }
  }

  @media (max-width: 1200px) {
    .grid-3-3 {
      grid-template-columns: repeat(2, 1fr);
      grid-template-rows: repeat(3, 1fr);
    }

    .config-grid-3-3 {
      grid-template-columns: repeat(2, 1fr);
    }

    .stats-grid {
      grid-template-columns: repeat(2, 1fr);
    }

    .video-grid {
      max-height: 70vh;
    }
  }

  @media (max-width: 992px) {
    .grid-2-2,
    .grid-3-3,
    .grid-2-3 {
      grid-template-columns: repeat(2, 1fr);
      grid-template-rows: auto;
    }

    .video-grid {
      max-height: 60vh;
    }

    .grid-cell {
      min-height: 80px;
      max-height: 200px;
    }
  }

  @media (max-width: 768px) {
    .grid-header {
      flex-direction: column;
      gap: 15px;
      align-items: stretch;
    }

    .grid-controls {
      justify-content: center;
      flex-wrap: wrap;
    }

    .video-grid {
      grid-template-columns: 1fr;
      grid-template-rows: repeat(auto, 1fr);
      max-height: 50vh;
      gap: 6px;
      padding: 6px;
    }

    .grid-cell {
      min-height: 60px;
      max-height: 150px;
    }

    .cell-header {
      padding: 4px 8px;
      font-size: 10px;
    }

    .cell-stats {
      bottom: 2px;
      left: 2px;
      gap: 4px;
    }

    .fps-info,
    .time-info {
      padding: 1px 4px;
      font-size: 9px;
    }

    .config-grid-2-2,
    .config-grid-3-3,
    .config-grid-2-3 {
      grid-template-columns: 1fr;
    }

    .stats-grid {
      grid-template-columns: repeat(2, 1fr);
    }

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

  @media (max-width: 480px) {
    .grid-inference {
      padding: 10px;
    }

    .video-grid {
      max-height: 40vh;
    }

    .grid-cell {
      min-height: 50px;
      max-height: 120px;
    }

    .stats-grid {
      grid-template-columns: 1fr;
    }

    .stat-value {
      font-size: 16px;
    }

    .stat-label {
      font-size: 10px;
    }
  }
</style>
