<template>
  <div class="inference-page">
    <div class="page-header">
      <h1>模型推理</h1>
      <p>使用训练好的模型进行目标检测</p>
    </div>

    <!-- 推理模式选择 -->
    <div class="mode-selector">
      <el-segmented v-model="inferenceMode" :options="modeOptions" size="large" />
    </div>

    <div class="page-content">
      <!-- 实时推理模式 -->
      <div v-if="inferenceMode === 'realtime'" class="realtime-mode">
        <RealtimeInference />
      </div>

      <!-- 九宫格推理模式 -->
      <div v-else-if="inferenceMode === 'grid'" class="grid-mode">
        <GridInference @show-source-dialog="showRealtimeSourceDialog" />
      </div>

      <!-- 批量推理模式 -->
      <div v-else class="batch-mode">
        <el-row :gutter="20">
          <!-- 左侧配置面板 -->
          <el-col :xs="24" :lg="8">
            <el-card class="config-panel">
              <template #header>
                <span>推理配置</span>
              </template>

              <el-form :model="inferenceConfig" label-width="100px">
                <el-form-item label="选择模型">
                  <div class="model-selector-container">
                    <el-select
                      v-model="inferenceConfig.modelPath"
                      placeholder="选择模型"
                      filterable
                      class="model-selector"
                      popper-class="model-dropdown"
                    >
                      <el-option-group label="预训练模型">
                        <el-option
                          v-for="model in pretrainedModels"
                          :key="model.name"
                          :label="model.display_name || model.name"
                          :value="model.path || model.name"
                          class="simple-model-option"
                        >
                          <div class="simple-option-content">
                            <span class="model-name-simple">{{
                              model.display_name || model.name
                            }}</span>
                            <span class="model-size-simple">{{ formatFileSize(model.size) }}</span>
                          </div>
                        </el-option>
                      </el-option-group>
                      <el-option-group label="训练模型" v-if="trainedModels.length > 0">
                        <el-option
                          v-for="model in trainedModels"
                          :key="model.path"
                          :label="model.display_name"
                          :value="model.path"
                          class="custom-model-option"
                        >
                          <div class="model-option-content">
                            <div class="model-main-info">
                              <div class="model-name">
                                {{ model.display_name }}
                                <el-tag
                                  v-if="model.is_latest"
                                  type="success"
                                  size="small"
                                  class="latest-tag"
                                >
                                  最新
                                </el-tag>
                              </div>
                              <div class="model-meta">
                                {{ model.dataset }}{{ model.epochs }} •
                                {{ formatTime(model.modified_time) }}
                              </div>
                            </div>
                            <span class="model-size">
                              {{ formatFileSize(model.size) }}
                            </span>
                          </div>
                        </el-option>
                      </el-option-group>
                      <el-option-group label="自定义模型" v-if="customModels.length > 0">
                        <el-option
                          v-for="model in customModels"
                          :key="model.path"
                          :label="model.name"
                          :value="model.path"
                        />
                      </el-option-group>
                    </el-select>
                    <el-button
                      type="text"
                      size="small"
                      @click="loadAvailableModels"
                      class="refresh-btn"
                      :loading="isLoadingModels"
                    >
                      刷新模型列表
                    </el-button>
                  </div>
                </el-form-item>

                <el-form-item label="置信度阈值">
                  <el-slider
                    v-model="inferenceConfig.confidence"
                    :min="0.1"
                    :max="1"
                    :step="0.05"
                    show-input
                    input-size="small"
                  />
                </el-form-item>

                <el-form-item label="IoU阈值">
                  <el-slider
                    v-model="inferenceConfig.iouThreshold"
                    :min="0.1"
                    :max="1"
                    :step="0.05"
                    show-input
                    input-size="small"
                  />
                </el-form-item>

                <el-form-item label="最大检测数">
                  <el-input-number
                    v-model="inferenceConfig.maxDetections"
                    :min="1"
                    :max="1000"
                    controls-position="right"
                  />
                </el-form-item>

                <el-form-item>
                  <el-upload
                    ref="uploadRef"
                    :show-file-list="false"
                    :before-upload="handleImageUpload"
                    accept="image/*"
                    multiple
                  >
                    <el-button type="primary" :loading="isProcessing">
                      <el-icon><Upload /></el-icon>
                      上传图片
                    </el-button>
                  </el-upload>
                </el-form-item>

                <el-form-item v-if="uploadedImages.length > 0">
                  <el-button
                    @click="runBatchInference"
                    :loading="isProcessing"
                    :disabled="uploadedImages.length === 0"
                  >
                    <el-icon><VideoPlay /></el-icon>
                    批量推理
                  </el-button>
                  <el-button @click="clearImages">
                    <el-icon><Delete /></el-icon>
                    清空
                  </el-button>
                </el-form-item>
              </el-form>
            </el-card>

            <!-- 检测统计 -->
            <el-card class="stats-panel">
              <template #header>
                <span>检测统计</span>
              </template>

              <div class="stat-item">
                <span class="stat-label">已处理图片:</span>
                <span class="stat-value">{{ processedCount }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">总检测数:</span>
                <span class="stat-value">{{ totalDetections }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">平均置信度:</span>
                <span class="stat-value">{{ averageConfidence }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">处理时间:</span>
                <span class="stat-value">{{ processingTime }}ms</span>
              </div>
            </el-card>
          </el-col>

          <!-- 右侧结果展示 -->
          <el-col :xs="24" :lg="16">
            <el-card class="results-panel">
              <template #header>
                <div class="results-header">
                  <span>推理结果</span>
                  <div class="header-actions">
                    <el-button-group>
                      <el-button
                        :type="viewMode === 'grid' ? 'primary' : ''"
                        @click="viewMode = 'grid'"
                      >
                        <el-icon><Grid /></el-icon>
                      </el-button>
                      <el-button
                        :type="viewMode === 'list' ? 'primary' : ''"
                        @click="viewMode = 'list'"
                      >
                        <el-icon><List /></el-icon>
                      </el-button>
                    </el-button-group>

                    <el-button @click="downloadResults" :disabled="results.length === 0">
                      <el-icon><Download /></el-icon>
                      下载结果
                    </el-button>
                  </div>
                </div>
              </template>

              <!-- 网格视图 -->
              <div v-if="viewMode === 'grid'" class="grid-view">
                <div v-if="results.length === 0" class="empty-results">
                  <el-empty description="暂无推理结果，请上传图片进行检测" />
                </div>

                <el-row :gutter="20" v-else>
                  <el-col
                    :xs="24"
                    :sm="12"
                    :md="8"
                    :lg="6"
                    v-for="(result, index) in results"
                    :key="index"
                  >
                    <div class="result-card" @click="showResultDetail(result)">
                      <div class="result-image">
                        <img
                          :src="result.annotatedImageUrl || result.imageUrl"
                          :alt="result.fileName"
                        />
                        <div class="detection-overlay">
                          <span class="detection-count">{{ result.detections.length }} 个目标</span>
                        </div>
                        <div v-if="result.annotatedImageUrl" class="annotated-badge">
                          <el-tag type="success" size="small">已标注</el-tag>
                        </div>
                      </div>
                      <div class="result-info">
                        <div class="file-name">{{ result.fileName }}</div>
                        <div class="detection-summary">
                          <el-tag
                            v-for="detection in result.detections.slice(0, 3)"
                            :key="detection.id"
                            size="small"
                            class="detection-tag"
                          >
                            {{ detection.class }} ({{ (detection.confidence * 100).toFixed(1) }}%)
                          </el-tag>
                          <span v-if="result.detections.length > 3" class="more-text">
                            +{{ result.detections.length - 3 }} 更多
                          </span>
                        </div>
                      </div>
                    </div>
                  </el-col>
                </el-row>
              </div>

              <!-- 列表视图 -->
              <div v-if="viewMode === 'list'" class="list-view">
                <el-table :data="results" v-if="results.length > 0">
                  <el-table-column label="图片" width="120">
                    <template #default="{ row }">
                      <img :src="row.imageUrl" class="table-image" @click="showResultDetail(row)" />
                    </template>
                  </el-table-column>
                  <el-table-column prop="fileName" label="文件名" />
                  <el-table-column label="检测数量" width="100">
                    <template #default="{ row }">
                      {{ row.detections.length }}
                    </template>
                  </el-table-column>
                  <el-table-column label="主要目标" width="200">
                    <template #default="{ row }">
                      <el-tag
                        v-for="detection in row.detections.slice(0, 2)"
                        :key="detection.id"
                        size="small"
                        style="margin-right: 5px"
                      >
                        {{ detection.class }}
                      </el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column label="处理时间" width="100">
                    <template #default="{ row }"> {{ row.processingTime }}ms </template>
                  </el-table-column>
                  <el-table-column label="操作" width="120">
                    <template #default="{ row }">
                      <el-button size="small" @click="showResultDetail(row)">
                        <el-icon><View /></el-icon>
                        查看
                      </el-button>
                    </template>
                  </el-table-column>
                </el-table>

                <el-empty v-else description="暂无推理结果" />
              </div>
            </el-card>
          </el-col>
        </el-row>
      </div>
    </div>

    <!-- 结果详情对话框 -->
    <el-dialog
      v-model="showDetailDialog"
      :title="`检测结果 - ${selectedResult?.fileName}`"
      width="900px"
      top="5vh"
    >
      <div v-if="selectedResult" class="result-detail">
        <el-row :gutter="20">
          <el-col :xs="24" :md="16">
            <div class="detail-image">
              <div class="image-tabs">
                <el-tabs v-model="activeImageTab" type="card">
                  <el-tab-pane label="原始图片" name="original">
                    <img :src="selectedResult.imageUrl" :alt="selectedResult.fileName" />
                  </el-tab-pane>
                  <el-tab-pane
                    label="检测结果"
                    name="annotated"
                    v-if="selectedResult.annotatedImageUrl"
                  >
                    <img
                      :src="selectedResult.annotatedImageUrl"
                      :alt="selectedResult.fileName + '_annotated'"
                    />
                  </el-tab-pane>
                </el-tabs>
              </div>
            </div>
          </el-col>

          <el-col :xs="24" :md="8">
            <div class="detail-info">
              <h4>检测详情</h4>
              <div class="detection-list">
                <div
                  v-for="detection in selectedResult.detections"
                  :key="detection.id"
                  class="detection-item"
                >
                  <div class="detection-header">
                    <span class="detection-class">{{ detection.class }}</span>
                    <span class="detection-confidence">
                      {{ (detection.confidence * 100).toFixed(1) }}%
                    </span>
                  </div>
                  <div class="detection-coords">
                    <small>
                      位置: ({{ detection.bbox.x1.toFixed(0) }}, {{ detection.bbox.y1.toFixed(0) }})
                      - ({{ detection.bbox.x2.toFixed(0) }}, {{ detection.bbox.y2.toFixed(0) }})
                      <br />
                      大小: {{ detection.bbox.width.toFixed(0) }} ×
                      {{ detection.bbox.height.toFixed(0) }}
                      <br />
                      中心: ({{ detection.bbox.center_x.toFixed(0) }},
                      {{ detection.bbox.center_y.toFixed(0) }})
                    </small>
                  </div>
                </div>
              </div>
            </div>
          </el-col>
        </el-row>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
  import { Delete, Download, Grid, List, Upload, VideoPlay, View } from '@element-plus/icons-vue'
  import { ref, reactive, computed, onMounted, onUnmounted } from 'vue'
  import { ElMessage, ElNotification } from 'element-plus'
  import { predictImage, predictBatch, getModels, resourceUrl } from '../utils/api'
  import { saveAs } from 'file-saver'
  import RealtimeInference from '../components/RealtimeInference.vue'
  import GridInference from '../components/GridInference.vue'

  // 响应式数据
  const inferenceMode = ref('batch')
  const modeOptions = [
    { label: '批量推理', value: 'batch' },
    { label: '实时监控', value: 'realtime' },
    { label: '九宫格监控', value: 'grid' }
  ]

  const isProcessing = ref(false)
  const viewMode = ref('grid')
  const showDetailDialog = ref(false)
  const selectedResult = ref(null)
  const activeImageTab = ref('original')
  const uploadedImages = ref([])
  const results = ref([])
  const pendingImages = []
  let disposed = false
  let uploadGeneration = 0

  // 推理配置
  const inferenceConfig = reactive({
    modelPath: 'yolov8n.pt',
    confidence: 0.25,
    iouThreshold: 0.7,
    maxDetections: 100
  })

  // 模型列表
  const pretrainedModels = ref([])
  const trainedModels = ref([])
  const customModels = ref([])
  const isLoadingModels = ref(false)

  // 计算属性
  const processedCount = computed(() => results.value.length)
  const totalDetections = computed(() =>
    results.value.reduce((sum, result) => sum + result.detections.length, 0)
  )
  const averageConfidence = computed(() => {
    const allDetections = results.value.flatMap((result) => result.detections)
    if (allDetections.length === 0) return '0.0%'

    const avgConf =
      allDetections.reduce((sum, det) => sum + det.confidence, 0) / allDetections.length
    return (avgConf * 100).toFixed(1) + '%'
  })
  const processingTime = computed(() => {
    if (results.value.length === 0) return 0
    return Math.round(
      results.value.reduce((sum, result) => sum + result.processingTime, 0) / results.value.length
    )
  })

  // 方法
  const handleImageUpload = (file) => {
    const generation = uploadGeneration
    return new Promise((resolve) => {
      const reader = new FileReader()
      reader.onload = (e) => {
        if (!disposed && generation === uploadGeneration) {
          uploadedImages.value.push({ file, url: e.target.result, name: file.name })
          pendingImages.push({ file, url: e.target.result, generation })
          void processPendingImages()
        }

        resolve(false) // 阻止默认上传
      }
      reader.onerror = () => {
        if (!disposed && generation === uploadGeneration) ElMessage.error(`无法读取 ${file.name}`)
        resolve(false)
      }
      reader.onabort = () => resolve(false)
      reader.readAsDataURL(file)
    })
  }

  const processPendingImages = async () => {
    if (disposed || isProcessing.value || !pendingImages.length) return
    isProcessing.value = true
    try {
      while (!disposed && pendingImages.length) {
        await runSingleInference(pendingImages.shift())
      }
    } finally {
      isProcessing.value = false
    }
  }

  const runSingleInference = async ({ file, url: imageUrl, generation }) => {
    const startTime = Date.now()

    try {
      const config = {
        confidence: inferenceConfig.confidence,
        iou_threshold: inferenceConfig.iouThreshold,
        save_results: true
      }

      const result = await predictImage(file, inferenceConfig.modelPath, config)
      if (disposed || generation !== uploadGeneration) return
      const endTime = Date.now()

      // 处理真实检测结果
      const detections = result.results.detections || []

      // 获取标注图片URL
      let annotatedImageUrl = null
      if (result.results.annotated_images && result.results.annotated_images.length > 0) {
        annotatedImageUrl = resourceUrl(result.results.annotated_images[0].url)
      }

      const inferenceResult = {
        id: result.prediction_id,
        fileName: file.name,
        imageUrl: imageUrl,
        annotatedImageUrl: annotatedImageUrl,
        detections: detections,
        processingTime: endTime - startTime,
        timestamp: new Date(),
        modelUsed: result.results.model_used
      }

      results.value.unshift(inferenceResult)

      ElMessage.success(`推理完成，检测到 ${detections.length} 个目标`)
    } catch (error) {
      if (!disposed && generation === uploadGeneration) ElMessage.error(`${file.name} 推理失败`)
      console.error('推理错误:', error)
    }
  }

  const runBatchInference = async () => {
    if (isProcessing.value || uploadedImages.value.length === 0) return

    isProcessing.value = true
    try {
      const files = uploadedImages.value.map((img) => img.file)
      const config = {
        confidence: inferenceConfig.confidence,
        iou_threshold: inferenceConfig.iouThreshold,
        save_results: true
      }

      const result = await predictBatch(files, inferenceConfig.modelPath, config)

      ElMessage.success(`批量推理完成，处理了 ${result.results.processed_images} 张图片`)
    } catch (error) {
      ElMessage.error('批量推理失败')
    } finally {
      isProcessing.value = false
      void processPendingImages()
    }
  }

  const clearImages = () => {
    uploadGeneration++
    pendingImages.length = 0
    uploadedImages.value = []
    results.value = []
  }

  const showResultDetail = (result) => {
    selectedResult.value = result
    showDetailDialog.value = true
  }

  const downloadResults = () => {
    if (results.value.length === 0) return

    // 生成检测结果CSV
    const csvHeader = 'fileName,detectionCount,averageConfidence,processingTime\n'
    const csvData = results.value
      .map((result) => {
        const avgConf = result.detections.length
          ? result.detections.reduce((sum, det) => sum + det.confidence, 0) / result.detections.length
          : 0
        return `${result.fileName},${result.detections.length},${avgConf.toFixed(3)},${result.processingTime}`
      })
      .join('\n')

    const csvContent = csvHeader + csvData
    const blob = new Blob([csvContent], { type: 'text/csv' })
    saveAs(blob, `inference_results_${new Date().toISOString().split('T')[0]}.csv`)

    ElMessage.success('结果已下载')
  }

  const loadAvailableModels = async () => {
    try {
      isLoadingModels.value = true
      const modelsData = await getModels()

      // 分离不同类型的模型
      pretrainedModels.value = modelsData.models
        .filter((model) => model.type === 'pretrained')
        .map((model) => ({
          name: model.name,
          path: model.path,
          size: model.size,
          display_name: model.display_name
        }))

      trainedModels.value = modelsData.models
        .filter((model) => model.type === 'trained')
        .map((model) => ({
          name: model.name,
          path: model.path,
          size: model.size,
          display_name: model.display_name,
          experiment_name: model.experiment_name,
          weight_type: model.weight_type,
          dataset: model.dataset,
          epochs: model.epochs,
          is_latest: model.is_latest,
          modified_time: model.modified_time
        }))

      // 上传的自定义模型
      customModels.value = modelsData.models
        .filter((model) => model.type === 'uploaded')
        .map((model) => ({
          name: model.name,
          path: model.path,
          size: model.size,
          display_name: model.display_name,
          modified_time: model.modified_time
        }))

      // 自动选择最新训练的模型（如果有的话）
      if (trainedModels.value.length > 0 && trainedModels.value[0].is_latest) {
        inferenceConfig.modelPath = trainedModels.value[0].path
        ElMessage.success(`已自动选择最新训练的模型: ${trainedModels.value[0].display_name}`)
      }
    } catch (error) {
      console.error('加载模型列表失败:', error)
      ElMessage.error('加载模型列表失败')
    } finally {
      isLoadingModels.value = false
    }
  }

  const formatFileSize = (bytes) => {
    if (bytes === 0) return '0 B'
    const k = 1024
    const sizes = ['B', 'KB', 'MB', 'GB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  const formatTime = (timestamp) => {
    const date = new Date(timestamp * 1000)
    const now = new Date()
    const diffMs = now - date
    const diffMins = Math.floor(diffMs / 60000)
    const diffHours = Math.floor(diffMs / 3600000)
    const diffDays = Math.floor(diffMs / 86400000)

    if (diffMins < 60) {
      return `${diffMins}分钟前`
    } else if (diffHours < 24) {
      return `${diffHours}小时前`
    } else if (diffDays < 7) {
      return `${diffDays}天前`
    } else {
      return date.toLocaleDateString('zh-CN')
    }
  }

  const showRealtimeSourceDialog = () => {
    inferenceMode.value = 'realtime'
    ElMessage.info('请点击「选择视频源」，再选择「本地摄像头」。')
  }

  // 注意：已移除 mockDetections 函数，现在使用真实的YOLO检测结果

  // 训练完成事件监听
  const handleModelTrainingCompleted = (event) => {
    const projectName = event.detail?.projectName
    ElNotification({
      title: '新模型可用',
      message: projectName
        ? `训练完成！模型 "${projectName}" 已添加到可选列表`
        : '训练完成，模型列表已刷新',
      type: 'success',
      duration: 5000
    })

    // 自动刷新模型列表
    loadAvailableModels()
  }

  // 生命周期
  onMounted(() => {
    loadAvailableModels()

    // 监听训练完成事件
    window.addEventListener('modelTrainingCompleted', handleModelTrainingCompleted)
  })

  onUnmounted(() => {
    disposed = true
    pendingImages.length = 0
    // 清理事件监听器
    window.removeEventListener('modelTrainingCompleted', handleModelTrainingCompleted)
  })
</script>

<style scoped>
  .inference-page {
    padding: 20px;
    background: #f5f7fa;
  }

  .page-header {
    text-align: center;
    margin-bottom: 30px;
  }

  .page-header h1 {
    color: #303133;
    margin-bottom: 10px;
  }

  .page-header p {
    color: #606266;
    font-size: 16px;
  }

  .mode-selector {
    display: flex;
    justify-content: center;
    margin-bottom: 30px;
  }

  .realtime-mode,
  .batch-mode,
  .grid-mode {
    width: 100%;
  }

  .page-content {
    max-width: 1400px;
    margin: 0 auto;
  }

  .config-panel,
  .stats-panel,
  .results-panel {
    margin-bottom: 20px;
  }

  .stats-panel {
    margin-top: 20px;
  }

  .stat-item {
    display: flex;
    justify-content: space-between;
    margin-bottom: 10px;
    padding: 8px 0;
    border-bottom: 1px solid #f0f0f0;
  }

  .stat-label {
    color: #606266;
    font-size: 14px;
  }

  .stat-value {
    color: #303133;
    font-weight: bold;
  }

  .results-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .header-actions {
    display: flex;
    gap: 10px;
  }

  .grid-view {
    min-height: 400px;
  }

  .result-card {
    border: 1px solid #e4e7ed;
    border-radius: 8px;
    overflow: hidden;
    cursor: pointer;
    transition: all 0.3s ease;
    margin-bottom: 20px;
    background: white;
  }

  .result-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
  }

  .result-image {
    position: relative;
    height: 200px;
    overflow: hidden;
  }

  .result-image img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .detection-overlay {
    position: absolute;
    top: 10px;
    right: 10px;
    background: rgba(0, 0, 0, 0.7);
    color: white;
    padding: 4px 8px;
    border-radius: 4px;
    font-size: 12px;
  }

  .annotated-badge {
    position: absolute;
    top: 10px;
    left: 10px;
  }

  .image-tabs {
    width: 100%;
  }

  .image-tabs img {
    max-width: 100%;
    max-height: 400px;
    object-fit: contain;
    border-radius: 8px;
  }

  .result-info {
    padding: 15px;
  }

  .file-name {
    font-weight: bold;
    margin-bottom: 10px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .detection-summary {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    align-items: center;
  }

  .detection-tag {
    font-size: 11px;
  }

  .more-text {
    font-size: 12px;
    color: #909399;
  }

  .table-image {
    width: 80px;
    height: 60px;
    object-fit: cover;
    border-radius: 4px;
    cursor: pointer;
  }

  .empty-results {
    text-align: center;
    padding: 60px 20px;
  }

  .result-detail {
    padding: 10px 0;
  }

  .detail-image {
    text-align: center;
  }

  .detail-image img {
    max-width: 100%;
    max-height: 400px;
    border-radius: 8px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
  }

  .detail-info h4 {
    margin-bottom: 15px;
    color: #303133;
  }

  .detection-list {
    max-height: 300px;
    overflow-y: auto;
  }

  .detection-item {
    border: 1px solid #e4e7ed;
    border-radius: 6px;
    padding: 10px;
    margin-bottom: 8px;
    background: #f9f9f9;
  }

  .detection-header {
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
    color: #909399;
    font-size: 12px;
  }

  @media (max-width: 768px) {
    .inference-page {
      padding: 10px;
    }

    .results-header {
      flex-direction: column;
      gap: 10px;
      align-items: stretch;
    }

    .header-actions {
      justify-content: space-between;
    }

    .result-card {
      margin-bottom: 10px;
    }

    .result-image {
      height: 150px;
    }
  }

  /* 修复模型选择器遮挡问题 */
  .model-selector-container {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
  }

  .model-selector {
    flex: 1;
    width: 100% !important;
  }

  .refresh-btn {
    flex-shrink: 0;
    margin-left: 0 !important;
  }

  /* 下拉框样式 */
  :deep(.el-select-dropdown) {
    z-index: 9999 !important;
    max-width: 500px !important;
  }

  .model-dropdown {
    z-index: 9999 !important;
  }

  :deep(.el-select-dropdown .el-select-dropdown__item) {
    height: auto !important;
    padding: 8px 12px !important;
    line-height: 1.4 !important;
  }

  /* 简单模型选项样式 */
  .simple-model-option {
    height: auto !important;
    min-height: 36px !important;
    padding: 6px 12px !important;
  }

  .simple-option-content {
    display: flex;
    justify-content: space-between;
    align-items: center;
    width: 100%;
  }

  .model-name-simple {
    font-weight: 500;
    color: #303133;
  }

  .model-size-simple {
    color: #8492a6;
    font-size: 12px;
    font-weight: 500;
  }

  /* 复杂模型选项样式 */
  .custom-model-option {
    height: auto !important;
    min-height: 60px !important;
    padding: 10px 12px !important;
  }

  .model-option-content {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    width: 100%;
    gap: 12px;
  }

  .model-main-info {
    flex: 1;
    min-width: 0;
  }

  .model-name {
    font-weight: 600;
    font-size: 14px;
    color: #303133;
    margin-bottom: 4px;
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .model-meta {
    font-size: 11px;
    color: #909399;
    line-height: 1.2;
  }

  .model-size {
    color: #8492a6;
    font-size: 12px;
    white-space: nowrap;
    font-weight: 500;
  }

  .latest-tag {
    margin-left: 8px !important;
  }

  /* 确保下拉框有足够的最大高度和滚动 */
  :deep(.el-select-dropdown__wrap) {
    max-height: 350px !important;
    overflow-y: auto !important;
  }

  :deep(.el-select-dropdown__list) {
    padding: 4px 0 !important;
  }

  /* 优化选择器的宽度 */
  :deep(.el-form-item .el-select) {
    width: 100% !important;
  }

  /* 修复选项组标题的样式 */
  :deep(.el-select-group__title) {
    padding: 8px 12px !important;
    font-weight: 600 !important;
    color: #606266 !important;
    background-color: #f5f7fa !important;
    position: sticky !important;
    top: 0 !important;
    z-index: 10 !important;
  }

  /* 修复选项悬浮效果 */
  :deep(.el-select-dropdown__item:hover) {
    background-color: #f5f7fa !important;
  }

  /* 修复选中状态 */
  :deep(.el-select-dropdown__item.selected) {
    background-color: #ecf5ff !important;
    color: #409eff !important;
  }

  /* 确保下拉框不被其他元素遮挡 */
  :deep(.el-popper) {
    z-index: 9999 !important;
  }

  /* 修复配置面板的层级 */
  .config-panel {
    position: relative;
    z-index: 1;
  }
</style>
