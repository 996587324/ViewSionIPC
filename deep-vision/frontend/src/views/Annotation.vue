<template>
  <div class="annotation-page">
    <div v-if="fieldSample" class="field-banner">
      <span>现场样本 · {{ fieldSample.metadata.product }} / {{ fieldSample.metadata.station }} · 原判定 {{ fieldSample.metadata.verdict }} · 标注版本 {{ fieldSample.revision }}</span>
      <el-select v-model="fieldReason" style="width: 170px">
        <el-option v-for="(label, value) in fieldReasons" :key="value" :label="label" :value="value" />
      </el-select>
      <el-button :loading="fieldSaving" @click="saveField(false)">保存到平台</el-button>
      <el-button type="primary" :loading="fieldSaving" @click="saveField(true)">提交复核</el-button>
      <el-button @click="$router.push('/workcells?tab=samples')">返回现场样本</el-button>
      <span>请完整标注目标；无框表示已确认没有目标。现场预测和人工标签分别留存。</span>
    </div>
    <!-- 工具栏 -->
    <div class="toolbar">
      <div class="toolbar-left">
        <el-upload
          v-if="!route.query.sample"
          ref="uploadRef"
          :show-file-list="false"
          :before-upload="handleImageUpload"
          accept="image/*"
          multiple
        >
          <el-button type="primary">
            <el-icon><Upload /></el-icon>
            上传图片
          </el-button>
        </el-upload>
        
        <el-upload
          v-if="!route.query.sample"
          ref="videoUploadRef"
          :show-file-list="false"
          :before-upload="handleVideoUpload"
          accept="video/*"
        >
          <el-button type="success">
            <el-icon><VideoCamera /></el-icon>
            上传视频
          </el-button>
        </el-upload>
        
        <el-divider direction="vertical" />
        
        <el-button @click="undo" :disabled="!canUndo" title="撤销 (Ctrl+Z)">
          <el-icon><RefreshLeft /></el-icon>
          撤销
        </el-button>
        
        <el-button @click="redo" :disabled="!canRedo" title="重做 (Ctrl+Y)">
          <el-icon><RefreshRight /></el-icon>
          重做
        </el-button>
        
        <el-divider direction="vertical" />
        
        <el-button @click="openAIAssistDialog" :disabled="!currentImage" type="primary">
          <el-icon><MagicStick /></el-icon>
          AI辅助标注
        </el-button>
        
        <el-divider direction="vertical" />
        
        <el-button @click="saveAnnotations" :disabled="!currentImage">
          <el-icon><Download /></el-icon>
          保存标注
        </el-button>
        
        <el-button @click="showDataAugmentationDialog" :disabled="!currentImage || !!route.query.sample" type="warning">
          <el-icon><MagicStick /></el-icon>
          数据增强
        </el-button>
        <el-button @click="exportDataset" :disabled="imageList.length === 0">
          <el-icon><Files /></el-icon>
          导出数据集
        </el-button>
      </div>
      
      <div class="toolbar-center">
        <el-select v-model="currentTool" placeholder="选择工具" style="width: 140px">
          <el-option label="选择" value="select" />
          <el-option label="矩形框" value="rect" />
          <el-option label="多边形" value="polygon" :disabled="!!route.query.sample" />
          <el-option label="删除" value="delete" />
        </el-select>
        
        <el-select v-model="currentClass" placeholder="选择类别" style="width: 150px; margin-left: 10px">
          <el-option 
            v-for="(cls, index) in classList" 
            :key="index"
            :label="`${index}: ${cls}`" 
            :value="index" 
          />
        </el-select>
        
        <el-button @click="showClassDialog = true" type="text">
          <el-icon><Setting /></el-icon>
          编辑类别
        </el-button>
      </div>
      
      <div class="toolbar-right">
        <span v-if="currentImage">
          {{ currentImageIndex + 1 }} / {{ imageList.length }}
        </span>
      </div>
    </div>
    
    <!-- 主要内容区域 -->
    <div class="main-content">
      <!-- 左侧图片列表 -->
      <div class="sidebar">
        <div class="sidebar-header">
          <h3>图片列表 ({{ imageList.length }})</h3>
        </div>
        <div class="image-list">
          <div 
            v-for="(image, index) in imageList" 
            :key="index"
            class="image-item"
            :class="{ active: currentImageIndex === index }"
            @click="selectImage(index)"
          >
            <img :src="image.url" :alt="image.name" />
            <div class="image-info">
              <div class="image-name" :title="image.name">{{ image.name }}</div>
              <div class="annotation-count">
                标注: {{ image.annotations?.length || 0 }}
              </div>
            </div>
            <el-button 
              class="delete-image-btn"
              type="danger" 
              size="small"
              circle
              @click.stop="deleteImage(index)"
            >
              <el-icon><Close /></el-icon>
            </el-button>
          </div>
        </div>
      </div>
      
      <!-- 中间画布区域 -->
      <div class="canvas-area">
        <div class="canvas-container" v-if="currentImage">
          <!-- 多边形绘制提示 -->
          <div v-if="currentTool === 'polygon' && currentImage" class="polygon-tip">
            <el-alert 
              v-if="!isDrawingPolygon"
              title="点击画布开始绘制多边形"
              type="info"
              :closable="false"
              show-icon
            />
            <el-alert 
              v-else
              :title="`已标记 ${polygonPoints.length} 个点，点击起始点完成绘制（至少需要3个点）`"
              type="warning"
              :closable="false"
              show-icon
            >
              <template #default>
                <el-button size="small" type="danger" @click="cancelPolygon">取消 (Esc / 右键)</el-button>
              </template>
            </el-alert>
          </div>
          
          <canvas 
            ref="canvasRef"
            :width="canvasWidth"
            :height="canvasHeight"
            @mousedown="handleMouseDown"
            @mousemove="handleMouseMove"
            @mouseup="handleMouseUp"
            @contextmenu="handleRightClick"
            @wheel="handleWheel"
          ></canvas>
        </div>
        <div v-else class="empty-canvas">
          <el-empty description="请上传图片开始标注" />
        </div>
      </div>
      
      <!-- 右侧属性面板 -->
      <div class="properties-panel">
        <div class="panel-header">
          <h3>标注列表</h3>
        </div>
        <div class="annotations-list">
          <div 
            v-for="(annotation, index) in currentAnnotations" 
            :key="index"
            class="annotation-item"
            :class="{ selected: selectedAnnotation === index }"
            @click="selectAnnotation(index)"
          >
            <div class="annotation-header">
              <span class="class-label">
                {{ classList[annotation.class] }}
                <el-tag v-if="annotation.type === 'polygon'" size="small" type="success" style="margin-left: 5px;">多边形</el-tag>
                <el-tag v-else size="small" type="info" style="margin-left: 5px;">矩形</el-tag>
              </span>
              <el-button 
                type="danger" 
                size="small" 
                text
                @click.stop="deleteAnnotation(index)"
              >
                <el-icon><Delete /></el-icon>
              </el-button>
            </div>
            <div class="annotation-coords">
              <small v-if="annotation.type === 'polygon'">
                顶点数: {{ annotation.points?.length || 0 }}
              </small>
              <small v-else>
                x: {{ annotation.x.toFixed(3) }}, 
                y: {{ annotation.y.toFixed(3) }}, 
                w: {{ annotation.width.toFixed(3) }}, 
                h: {{ annotation.height.toFixed(3) }}
              </small>
            </div>
          </div>
        </div>
        
        <!-- 快捷键说明 -->
        <div class="shortcuts-help">
          <h4>快捷键</h4>
          <div class="shortcut-item">
            <kbd>A</kbd> <span>上一张</span>
          </div>
          <div class="shortcut-item">
            <kbd>D</kbd> <span>下一张</span>
          </div>
          <div class="shortcut-item">
            <kbd>Del</kbd> <span>删除选中</span>
          </div>
          <div class="shortcut-item">
            <kbd>1-9</kbd> <span>选择类别</span>
          </div>
          <div class="shortcut-item">
            <kbd>Esc</kbd> <span>取消绘制</span>
          </div>
          <div class="shortcut-item">
            <kbd>右键</kbd> <span>取消绘制</span>
          </div>
        </div>
        
        <!-- 多边形工具说明 -->
        <div v-if="currentTool === 'polygon'" class="tool-help">
          <h4>多边形工具使用说明</h4>
          <ul>
            <li>点击画布添加顶点</li>
            <li>点击起始点完成绘制</li>
            <li>右键或按Esc取消绘制</li>
            <li>至少需要3个顶点</li>
            <li>可拖动整个多边形移动</li>
          </ul>
        </div>
      </div>
    </div>
    
    <!-- 类别编辑对话框 -->
    <AnnotationClasses v-model="showClassDialog" v-model:classes="classForm.classes"
      @add="addClass" @remove="removeClass" @save="saveClasses" />

    <!-- 数据增强对话框 -->
    <el-dialog
      v-model="showAugmentationDialog"
      title="数据增强"
      width="600px"
      center
    >
      <div class="augmentation-config">
        <el-form :model="augmentationConfig" label-width="120px">
          <el-form-item label="增强数量">
            <el-input-number 
              v-model="augmentationConfig.count" 
              :min="1" 
              :max="50" 
              :step="1"
              controls-position="right"
            />
            <span style="margin-left: 10px; color: #909399;">
              将从当前图片生成 {{ augmentationConfig.count }} 张变体
            </span>
          </el-form-item>
          
          <el-form-item label="旋转">
            <el-switch v-model="augmentationConfig.rotation" />
            <span style="margin-left: 10px;">随机旋转 ±15°</span>
          </el-form-item>
          
          <el-form-item label="翻转">
            <el-switch v-model="augmentationConfig.flip" />
            <span style="margin-left: 10px;">水平/垂直翻转</span>
          </el-form-item>
          
          <el-form-item label="亮度调整">
            <el-switch v-model="augmentationConfig.brightness" />
            <span style="margin-left: 10px;">随机亮度变化</span>
          </el-form-item>
          
          <el-form-item label="对比度调整">
            <el-switch v-model="augmentationConfig.contrast" />
            <span style="margin-left: 10px;">随机对比度变化</span>
          </el-form-item>
          
          <el-form-item label="噪声添加">
            <el-switch v-model="augmentationConfig.noise" />
            <span style="margin-left: 10px;">添加轻微噪声</span>
          </el-form-item>
          
          <el-form-item label="缩放">
            <el-switch v-model="augmentationConfig.scale" />
            <span style="margin-left: 10px;">随机缩放 90%-110%</span>
          </el-form-item>
        </el-form>
        
        <div class="augmentation-preview" v-if="augmentationPreview.length > 0">
          <h4>预览效果</h4>
          <div class="preview-grid">
            <div v-for="(preview, index) in augmentationPreview" :key="index" class="preview-item">
              <img :src="preview" :alt="`预览${index + 1}`" />
            </div>
          </div>
        </div>
      </div>
      
      <template #footer>
        <el-button @click="generatePreview" :loading="isGeneratingPreview">
          生成预览
        </el-button>
        <el-button @click="showAugmentationDialog = false">取消</el-button>
        <el-button type="primary" @click="applyDataAugmentation" :loading="isApplyingAugmentation">
          应用增强
        </el-button>
      </template>
    </el-dialog>

    <!-- 视频帧提取对话框 -->
    <el-dialog
      v-model="showVideoFrameDialog"
      title="视频帧提取"
      width="600px"
      center
    >
      <div class="video-frame-config">
        <el-form :model="videoFrameConfig" label-width="120px">
          <el-form-item label="视频信息">
            <div class="video-info-display">
              <p><strong>文件名:</strong> {{ currentVideoInfo?.filename }}</p>
              <p><strong>时长:</strong> {{ formatDuration(currentVideoInfo?.duration) }}</p>
              <p><strong>帧率:</strong> {{ currentVideoInfo?.fps }} fps</p>
              <p><strong>总帧数:</strong> {{ currentVideoInfo?.frame_count }}</p>
              <p><strong>分辨率:</strong> {{ currentVideoInfo?.width }}x{{ currentVideoInfo?.height }}</p>
            </div>
          </el-form-item>
          
          <el-form-item label="提取间隔">
            <el-radio-group v-model="videoFrameConfig.intervalType">
              <el-radio label="fps">按帧率提取</el-radio>
              <el-radio label="count">按数量提取</el-radio>
            </el-radio-group>
          </el-form-item>
          
          <el-form-item v-if="videoFrameConfig.intervalType === 'fps'" label="每秒提取帧数">
            <el-input-number 
              v-model="videoFrameConfig.frameInterval" 
              :min="0.1" 
              :max="30" 
              :step="0.5"
              controls-position="right"
            />
            <span style="margin-left: 10px; color: #909399;">
              每秒提取 {{ videoFrameConfig.frameInterval }} 帧
            </span>
          </el-form-item>
          
          <el-form-item v-else label="总共提取帧数">
            <el-input-number 
              v-model="videoFrameConfig.maxFrames" 
              :min="1" 
              :max="500" 
              :step="10"
              controls-position="right"
            />
            <span style="margin-left: 10px; color: #909399;">
              从视频中均匀提取 {{ videoFrameConfig.maxFrames }} 帧
            </span>
          </el-form-item>
          
          <el-form-item>
            <el-alert
              type="info"
              :closable="false"
              show-icon
            >
              <template #default>
                <div>
                  预计提取约 <strong>{{ estimatedFrameCount }}</strong> 帧
                </div>
              </template>
            </el-alert>
          </el-form-item>
        </el-form>
      </div>
      
      <template #footer>
        <el-button @click="showVideoFrameDialog = false">取消</el-button>
        <el-button type="primary" @click="extractFrames" :loading="isExtractingFrames">
          开始提取
        </el-button>
      </template>
    </el-dialog>

    <!-- AI辅助标注对话框 -->
    <el-dialog
      v-model="showAIAssistDialog"
      title="AI辅助预标注"
      width="500px"
      center
    >
      <div class="ai-assist-config">
        <el-form :model="aiAssistConfig" label-width="120px">
          <el-form-item label="检测模型">
            <el-select v-model="aiAssistConfig.model" placeholder="选择模型">
              <el-option 
                v-for="model in availableModels" 
                :key="model.path" 
                :label="model.name" 
                :value="model.path" 
              />
            </el-select>
          </el-form-item>
          
          <el-form-item label="置信度阈值">
            <el-slider 
              v-model="aiAssistConfig.confidence" 
              :min="0.1" 
              :max="0.9" 
              :step="0.05"
              show-input
            />
            <span style="font-size: 12px; color: #909399;">
              置信度越高，检测越严格，标注框越少
            </span>
          </el-form-item>
          
          <el-form-item label="类别映射">
            <el-radio-group v-model="aiAssistConfig.classMode">
              <el-radio label="auto">自动添加COCO类别</el-radio>
              <el-radio label="manual">手动指定目标类别</el-radio>
            </el-radio-group>
          </el-form-item>
          
          <el-form-item label="目标类别" v-if="aiAssistConfig.classMode === 'manual'">
            <el-select 
              v-model="aiAssistConfig.targetClass" 
              placeholder="选择或输入类别"
              filterable
              allow-create
              default-first-option
            >
              <el-option 
                v-for="(cls, index) in classList" 
                :key="index" 
                :label="cls" 
                :value="index" 
              />
            </el-select>
            <span style="font-size: 12px; color: #909399; display: block; margin-top: 5px;">
              所有检测到的目标将统一标记为此类别
            </span>
          </el-form-item>
          
          <el-form-item label="处理方式">
            <el-radio-group v-model="aiAssistConfig.mode">
              <el-radio label="replace">替换现有标注</el-radio>
              <el-radio label="append">追加到现有标注</el-radio>
            </el-radio-group>
          </el-form-item>
          
          <el-alert
            type="info"
            :closable="false"
            show-icon
            style="margin-bottom: 15px;"
          >
            <template #default>
              <div v-if="aiAssistConfig.classMode === 'auto'">
                <strong>自动模式：</strong>检测到的COCO类别（person、car等）将自动添加到类别列表
              </div>
              <div v-else>
                <strong>手动模式：</strong>所有检测到的目标将统一标记为指定的类别，忽略COCO原始类别
              </div>
            </template>
          </el-alert>
        </el-form>
      </div>
      
      <template #footer>
        <el-button @click="showAIAssistDialog = false">取消</el-button>
        <el-button type="primary" @click="runAIAssist" :loading="isAIAssisting">
          <el-icon><MagicStick /></el-icon>
          开始检测
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { useAnnotationHistory } from '../composables/useAnnotationHistory'
import AnnotationClasses from '../components/annotation/AnnotationClasses.vue'
import { ref, reactive, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Upload, Download, Files, Setting, Delete, Plus, MagicStick, VideoCamera, Close, RefreshLeft, RefreshRight } from '@element-plus/icons-vue'
import { saveAs } from 'file-saver'
import { uploadAnnotationVideo, extractVideoFrames, aiAssistAnnotation } from '../utils/api'
import { getModels } from '../utils/api'
import api from '../utils/api'
import { toEditorBoxes, toFieldBoxes } from '../utils/fieldAnnotations.mjs'
import { useRoute, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'

const route = useRoute()
const fieldSample = ref(null)
const fieldSaving = ref(false)
const fieldReason = ref('correct')
const fieldReasons = { correct: '识别正确', missed: '漏检', 'false-positive': '误检', 'wrong-class': '类别错误', 'wrong-box': '框位置错误', 'image-quality': '图像质量问题', recipe: '配方问题', uncertain: '无法判断' }
let fieldBaseline = ''
const fieldState = () => JSON.stringify({ boxes: currentImage.value?.annotations, classes: classList.value, reason: fieldReason.value })
const confirmFieldLeave = async () => {
  if (!fieldSample.value || fieldState() === fieldBaseline) return true
  try { await ElMessageBox.confirm('现场样本有未保存的修改，确认离开？', '未保存标注'); return true }
  catch { return false }
}
onBeforeRouteLeave(confirmFieldLeave)
onBeforeRouteUpdate(async () => {
  if (!(await confirmFieldLeave())) return false
  // This editor owns a single field sample. Recreate it for another query.
  fieldSample.value = null
  await nextTick()
  return true
})
const saveField = async (submit) => {
  if (!fieldSample.value || fieldSaving.value || !currentImage.value) return
  if (!classList.value.length) { ElMessage.error('请先设置标注类别，并确认与后续训练数据集的标签顺序一致'); return }
  if (imageList.value.length !== 1 || currentImage.value.fieldSampleId !== fieldSample.value.id) {
    ElMessage.error('现场复核仅能保存当前原始样本，请重新打开此样本'); return
  }
  if (currentAnnotations.value.some(box => box.type === 'polygon' || box.points?.length)) {
    ElMessage.error('当前部署仅支持矩形检测标注，请改用矩形框'); return
  }
  fieldSaving.value = true
  try {
    if (submit && !currentAnnotations.value.length) {
      try { await ElMessageBox.confirm('当前没有任何标注框。请确认整图确实没有本数据集需要标注的目标，再提交为无目标样本。', '确认空标注') }
      catch { return }
    }
    const result = await api.put(`/edge/samples/${fieldSample.value.id}/annotation`, {
      revision: fieldSample.value.revision, classes: classList.value,
      boxes: toFieldBoxes(currentAnnotations.value, currentImage.value.width, currentImage.value.height),
      reason: fieldReason.value, submit
    })
    Object.assign(fieldSample.value, result)
    fieldBaseline = fieldState()
    ElMessage.success(submit ? '已提交，请由另一位管理员复核' : '标注已保存到平台')
  } finally { fieldSaving.value = false }
}
const loadFieldSample = async () => {
  if (!route.query.sample) return
  try {
    const sample = await api.get(`/edge/samples/${encodeURIComponent(route.query.sample)}`)
    const meta = sample.metadata
    const labels = sample.classes.length ? sample.classes : (meta.model_labels || [])
    const maxClass = Math.max(-1, ...meta.predictions.map(box => box.class_id))
    const classes = labels.length ? labels : Array.from({ length: maxClass + 1 }, (_, id) => meta.predictions.find(box => box.class_id === id)?.label || `class_${id}`)
    classList.value = classes; classForm.classes = [...classes]; currentClass.value = 0
    const boxes = sample.revision ? sample.labels : meta.predictions
    imageList.value = [{
      name: `${sample.record_id}.png`, fieldSampleId: sample.id,
      url: `/api/edge/samples/${sample.id}/image`, width: meta.width, height: meta.height,
      annotations: toEditorBoxes(boxes, meta.width, meta.height)
    }]
    fieldSample.value = sample; fieldReason.value = sample.reason || 'correct'
    await nextTick(); selectImage(0)
    fieldBaseline = fieldState()
    if (!classes.length) { showClassDialog.value = true; ElMessage.warning('此记录没有模型标签，请先设置标注类别') }
  } catch { ElMessage.error('现场样本加载失败，请返回样本列表重试') }
}

// 响应式数据
const canvasRef = ref(null)
const uploadRef = ref(null)
const videoUploadRef = ref(null)
const showClassDialog = ref(false)
const showAugmentationDialog = ref(false)
const showVideoFrameDialog = ref(false)
const showAIAssistDialog = ref(false)

// AI辅助标注相关
const isAIAssisting = ref(false)
const availableModels = ref([])
const aiAssistConfig = reactive({
  model: 'yolo11n.pt',
  confidence: 0.25,
  mode: 'replace', // 'replace' 或 'append'
  classMode: 'auto', // 'auto' 自动添加COCO类别，'manual' 手动指定类别
  targetClass: 0 // 手动模式下的目标类别索引
})

// 视频相关
const currentVideoInfo = ref(null)
const isExtractingFrames = ref(false)
const videoFrameConfig = reactive({
  intervalType: 'fps', // 'fps' 或 'count'
  frameInterval: 1, // 每秒提取1帧
  maxFrames: 100 // 最多提取100帧
})

// 计算预计提取的帧数
const estimatedFrameCount = computed(() => {
  if (!currentVideoInfo.value) return 0
  
  if (videoFrameConfig.intervalType === 'fps') {
    const totalSeconds = currentVideoInfo.value.duration
    const framesPerSecond = videoFrameConfig.frameInterval
    return Math.min(
      Math.floor(totalSeconds * framesPerSecond),
      videoFrameConfig.maxFrames
    )
  } else {
    return videoFrameConfig.maxFrames
  }
})

// 数据增强相关
const augmentationConfig = reactive({
  count: 10,
  rotation: true,
  flip: true,
  brightness: true,
  contrast: true,
  noise: false,
  scale: true
})
const augmentationPreview = ref([])
const isGeneratingPreview = ref(false)
const isApplyingAugmentation = ref(false)

// 画布相关
const canvasWidth = ref(800)
const canvasHeight = ref(600)
const scale = ref(1)
const offsetX = ref(0)
const offsetY = ref(0)

// 工具和类别
const currentTool = ref('rect')
const currentClass = ref(0)
const classList = ref(['person', 'car', 'bicycle'])

// 图片相关
const imageList = ref([])
const currentImageIndex = ref(-1)
const currentImage = computed(() => 
  currentImageIndex.value >= 0 ? imageList.value[currentImageIndex.value] : null
)

// 标注相关
const isDrawing = ref(false)
const startPoint = ref({ x: 0, y: 0 })
const selectedAnnotation = ref(-1)
const currentAnnotations = computed(() => 
  currentImage.value?.annotations || []
)

// 标注框编辑状态
const isDragging = ref(false)
const isResizing = ref(false)
const dragStartPos = ref({ x: 0, y: 0 })
const resizeHandle = ref('') // 'tl', 'tr', 'bl', 'br', 'l', 'r', 't', 'b'
const resizeStartAnnotation = ref(null)

// 多边形标注状态
const polygonPoints = ref([]) // 当前正在绘制的多边形的点
const isDrawingPolygon = ref(false)
const hoveredPointIndex = ref(-1) // 鼠标悬停的点索引

const { history, historyIndex, saveHistory, undo, redo, canUndo, canRedo } =
  useAnnotationHistory(currentImage, () => drawCanvas())

// 类别编辑表单
const classForm = reactive({
  classes: [...classList.value]
})

// 画布上下文
let ctx = null
let currentImageObj = null

// 方法
const handleImageUpload = (file) => {
  return new Promise((resolve) => {
    const reader = new FileReader()
    reader.onload = (e) => {
      const img = new Image()
      img.onload = () => {
        const imageData = {
          name: file.name,
          url: e.target.result,
          width: img.width,
          height: img.height,
          annotations: []
        }
        imageList.value.push(imageData)
        
        if (currentImageIndex.value === -1) {
          selectImage(0)
        }
        
        ElMessage.success(`已上传图片: ${file.name}`)
        resolve(false) // 阻止默认上传
      }
      img.src = e.target.result
    }
    reader.readAsDataURL(file)
  })
}

// 视频上传处理
const handleVideoUpload = async (file) => {
  try {
    ElMessage.info('正在上传视频，请稍候...')
    
    const response = await uploadAnnotationVideo(file, (progress) => {
      console.log(`上传进度: ${progress}%`)
    })
    
    currentVideoInfo.value = response
    showVideoFrameDialog.value = true
    
    ElMessage.success('视频上传成功，请配置帧提取参数')
    return false // 阻止默认上传
    
  } catch (error) {
    console.error('视频上传失败:', error)
    ElMessage.error('视频上传失败')
    return false
  }
}

// 提取视频帧
const extractFrames = async () => {
  if (!currentVideoInfo.value) return
  
  isExtractingFrames.value = true
  
  try {
    ElMessage.info('正在提取视频帧，请稍候...')
    
    // 计算实际的帧间隔参数
    let frameInterval = videoFrameConfig.frameInterval
    let maxFrames = videoFrameConfig.maxFrames
    
    if (videoFrameConfig.intervalType === 'count') {
      // 如果按数量提取，计算帧间隔
      const totalFrames = currentVideoInfo.value.frame_count
      frameInterval = Math.min(30, maxFrames * currentVideoInfo.value.fps / Math.max(1, totalFrames))
    }
    
    const response = await extractVideoFrames(
      currentVideoInfo.value.video_id,
      currentVideoInfo.value.video_path,
      frameInterval,
      maxFrames
    )
    
    // 将提取的帧添加到图片列表
    response.frames.forEach((frame, index) => {
      const imageData = {
        name: `${currentVideoInfo.value.filename}_frame_${frame.frame_index}.jpg`,
        url: frame.data,
        width: frame.width,
        height: frame.height,
        annotations: [],
        frameIndex: frame.frame_index,
        timestamp: frame.timestamp
      }
      imageList.value.push(imageData)
    })
    
    // 自动选择第一帧
    if (currentImageIndex.value === -1 && imageList.value.length > 0) {
      selectImage(0)
    }
    
    showVideoFrameDialog.value = false
    currentVideoInfo.value = null
    
    ElMessage.success(`成功提取 ${response.extracted_frames} 帧，已添加到图片列表`)
    
  } catch (error) {
    console.error('提取视频帧失败:', error)
    ElMessage.error('提取视频帧失败')
  } finally {
    isExtractingFrames.value = false
  }
}

// 格式化时长
const formatDuration = (seconds) => {
  if (!seconds) return '0:00'
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

// 显示AI辅助标注对话框
const openAIAssistDialog = () => {
  if (!currentImage.value) return
  showAIAssistDialog.value = true
}

// 执行AI辅助标注
const runAIAssist = async () => {
  if (!currentImage.value) return
  
  // 手动模式下验证是否选择了目标类别
  if (aiAssistConfig.classMode === 'manual' && 
      (aiAssistConfig.targetClass === null || aiAssistConfig.targetClass === undefined)) {
    ElMessage.warning('请选择或输入目标类别')
    return
  }
  
  isAIAssisting.value = true
  
  try {
    ElMessage.info('正在使用AI检测目标，请稍候...')
    
    // 从canvas获取base64图片数据
    const canvas = canvasRef.value
    if (!canvas) {
      ElMessage.error('Canvas未初始化')
      isAIAssisting.value = false
      return
    }
    
    // 获取图片的base64数据（不包括标注框）
    const imageData = currentImage.value.url
    
    // 调用AI辅助标注API
    const response = await aiAssistAnnotation(
      imageData,
      aiAssistConfig.model,
      aiAssistConfig.confidence
    )
    
    if (response.annotations && response.annotations.length > 0) {
      // 根据模式处理标注
      if (aiAssistConfig.mode === 'replace') {
        // 替换模式：清空现有标注
        currentImage.value.annotations = []
      }
      
      if (aiAssistConfig.classMode === 'auto') {
        // 自动模式：自动添加COCO类别
        const newClasses = new Set()
        
        // 添加AI检测到的标注
        response.annotations.forEach(ann => {
          // 检查类别是否已存在
          const className = ann.class_name || `class_${ann.class}`
          if (!classList.value.includes(className)) {
            newClasses.add(className)
          }
          
          // 找到或添加类别索引
          let classIndex = classList.value.indexOf(className)
          if (classIndex === -1) {
            classList.value.push(className)
            classIndex = classList.value.length - 1
          }
          
          currentImage.value.annotations.push({
            class: classIndex,
            x: ann.x,
            y: ann.y,
            width: ann.width,
            height: ann.height
          })
        })
        
        // 保存更新后的类别列表到localStorage
        if (newClasses.size > 0) {
          localStorage.setItem('annotationClasses', JSON.stringify(classList.value))
          ElMessage.info(`已自动添加 ${newClasses.size} 个COCO类别到类别列表`)
        }
      } else {
        // 手动模式：统一使用指定的类别
        let targetClassIndex = aiAssistConfig.targetClass
        
        // 如果是新输入的类别名称（字符串），添加到类别列表
        if (typeof targetClassIndex === 'string') {
          const newClassName = targetClassIndex
          if (!classList.value.includes(newClassName)) {
            classList.value.push(newClassName)
            localStorage.setItem('annotationClasses', JSON.stringify(classList.value))
            ElMessage.info(`已添加新类别: ${newClassName}`)
          }
          targetClassIndex = classList.value.indexOf(newClassName)
        }
        
        // 添加所有检测到的标注，统一使用目标类别
        response.annotations.forEach(ann => {
          currentImage.value.annotations.push({
            class: targetClassIndex,
            x: ann.x,
            y: ann.y,
            width: ann.width,
            height: ann.height
          })
        })
        
        ElMessage.success(`已将 ${response.annotations.length} 个目标标记为 "${classList.value[targetClassIndex]}"`)
      }
      
      // 保存历史记录
      saveHistory()
      
      // 重绘画布
      drawCanvas()
      
      showAIAssistDialog.value = false
      if (aiAssistConfig.classMode === 'auto') {
        ElMessage.success(`AI检测完成！检测到 ${response.annotations.length} 个目标`)
      }
    } else {
      ElMessage.warning('未检测到任何目标，请尝试降低置信度阈值')
    }
    
  } catch (error) {
    console.error('AI辅助标注失败:', error)
    ElMessage.error(error.response?.data?.detail || 'AI辅助标注失败，请检查模型是否存在')
  } finally {
    isAIAssisting.value = false
  }
}

// 加载可用模型列表
const loadAvailableModels = async () => {
  try {
    const response = await getModels()
    if (response && response.models) {
      availableModels.value = response.models
      // 设置默认模型：优先使用yolo11n.pt
      if (availableModels.value.length > 0) {
        const defaultModel = availableModels.value.find(m => m.name === 'yolo11n.pt') || availableModels.value[0]
        aiAssistConfig.model = defaultModel.path
      }
    }
  } catch (error) {
    console.error('加载模型列表失败:', error)
    // 如果加载失败，使用默认值
    availableModels.value = []
  }
}

const selectImage = async (index) => {
  if (index >= 0 && index < imageList.value.length) {
    currentImageIndex.value = index
    selectedAnnotation.value = -1
    
    // 初始化新图片的历史记录
    history.value = []
    historyIndex.value = -1
    saveHistory()
    
    // v-if mounts the canvas only after the new current image has rendered.
    await nextTick()
    await loadImageToCanvas()
  }
}

// 删除图片
const deleteImage = async (index) => {
  try {
    const result = await ElMessageBox.confirm(
      `确定要删除图片 "${imageList.value[index].name}" 吗？`,
      '删除确认',
      {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )
    
    if (result === 'confirm') {
      imageList.value.splice(index, 1)
      
      // 调整当前选中的图片索引
      if (imageList.value.length === 0) {
        currentImageIndex.value = -1
      } else if (currentImageIndex.value >= imageList.value.length) {
        currentImageIndex.value = imageList.value.length - 1
        loadImageToCanvas()
      } else if (currentImageIndex.value === index) {
        loadImageToCanvas()
      }
      
      ElMessage.success('图片已删除')
    }
  } catch (error) {
    // 用户取消删除
  }
}

const loadImageToCanvas = async () => {
  if (!currentImage.value || !canvasRef.value) return
  
  const canvas = canvasRef.value
  ctx = canvas.getContext('2d')
  
  const img = new Image()
  img.onload = () => {
    currentImageObj = img
    
    // 计算合适的缩放比例
    const maxWidth = 800
    const maxHeight = 600
    const scaleX = maxWidth / img.width
    const scaleY = maxHeight / img.height
    scale.value = Math.min(scaleX, scaleY, 1)
    
    canvasWidth.value = img.width * scale.value
    canvasHeight.value = img.height * scale.value
    
    nextTick(() => {
      drawCanvas()
    })
  }
  img.src = currentImage.value.url
}

const drawCanvas = () => {
  if (!ctx || !currentImageObj) return
  
  // 清空画布
  ctx.clearRect(0, 0, canvasWidth.value, canvasHeight.value)
  
  // 绘制图片
  ctx.drawImage(currentImageObj, 0, 0, canvasWidth.value, canvasHeight.value)
  
  // 绘制标注框
  currentAnnotations.value.forEach((annotation, index) => {
    drawAnnotation(annotation, index === selectedAnnotation.value)
  })
  
  // 绘制正在绘制中的多边形
  if (isDrawingPolygon.value && polygonPoints.value.length > 0) {
    const points = polygonPoints.value.map(p => ({
      x: p.x * canvasWidth.value,
      y: p.y * canvasHeight.value
    }))
    
    ctx.strokeStyle = '#ffff00'
    ctx.fillStyle = 'rgba(255, 255, 0, 0.1)'
    ctx.lineWidth = 2
    
    // 绘制已有的线段
    ctx.beginPath()
    ctx.moveTo(points[0].x, points[0].y)
    for (let i = 1; i < points.length; i++) {
      ctx.lineTo(points[i].x, points[i].y)
    }
    ctx.stroke()
    
    // 如果有足够的点，显示填充预览
    if (points.length >= 3) {
      ctx.fill()
    }
    
    // 绘制顶点
    points.forEach((point, index) => {
      ctx.fillStyle = '#ffff00'
      ctx.beginPath()
      ctx.arc(point.x, point.y, 5, 0, 2 * Math.PI)
      ctx.fill()
      
      // 第一个点用不同颜色标识
      if (index === 0) {
        ctx.strokeStyle = '#ff0000'
        ctx.lineWidth = 2
        ctx.stroke()
      }
    })
  }
}

const drawAnnotation = (annotation, isSelected = false) => {
  if (!ctx) return
  
  // 根据标注类型绘制
  if (annotation.type === 'polygon' && annotation.points && annotation.points.length > 0) {
    // 绘制多边形
    const points = annotation.points.map(p => ({
      x: p.x * canvasWidth.value,
      y: p.y * canvasHeight.value
    }))
    
    ctx.strokeStyle = isSelected ? '#ff0000' : '#00ff00'
    ctx.fillStyle = isSelected ? 'rgba(255, 0, 0, 0.1)' : 'rgba(0, 255, 0, 0.1)'
    ctx.lineWidth = isSelected ? 3 : 2
    
    // 绘制多边形填充
    ctx.beginPath()
    ctx.moveTo(points[0].x, points[0].y)
    for (let i = 1; i < points.length; i++) {
      ctx.lineTo(points[i].x, points[i].y)
    }
    ctx.closePath()
    ctx.fill()
    ctx.stroke()
    
    // 绘制顶点
    points.forEach((point, index) => {
      ctx.fillStyle = isSelected ? '#ff0000' : '#00ff00'
      ctx.beginPath()
      ctx.arc(point.x, point.y, isSelected ? 5 : 3, 0, 2 * Math.PI)
      ctx.fill()
    })
    
    // 绘制类别标签
    const label = classList.value[annotation.class] || `未定义 (${annotation.class})`
    ctx.fillStyle = isSelected ? '#ff0000' : '#00ff00'
    ctx.font = '14px Arial'
    const textWidth = ctx.measureText(label).width
    
    const firstPoint = points[0]
    ctx.fillRect(firstPoint.x, firstPoint.y - 20, textWidth + 8, 20)
    ctx.fillStyle = 'white'
    ctx.fillText(label, firstPoint.x + 4, firstPoint.y - 6)
    
  } else {
    // 绘制矩形框
    const x = annotation.x * canvasWidth.value
    const y = annotation.y * canvasHeight.value
    const width = annotation.width * canvasWidth.value
    const height = annotation.height * canvasHeight.value
    
    // 绘制边界框
    ctx.strokeStyle = isSelected ? '#ff0000' : '#00ff00'
    ctx.lineWidth = isSelected ? 3 : 2
    ctx.strokeRect(x, y, width, height)
    
    // 绘制类别标签
    const label = classList.value[annotation.class] || `未定义 (${annotation.class})`
    ctx.fillStyle = isSelected ? '#ff0000' : '#00ff00'
    ctx.font = '14px Arial'
    const textWidth = ctx.measureText(label).width
    
    ctx.fillRect(x, y - 20, textWidth + 8, 20)
    ctx.fillStyle = 'white'
    ctx.fillText(label, x + 4, y - 6)
    
    // 如果被选中，绘制调整手柄
    if (isSelected) {
      const handleSize = 6
      ctx.fillStyle = '#ff0000'
      
      // 四个角
      ctx.fillRect(x - handleSize/2, y - handleSize/2, handleSize, handleSize)
      ctx.fillRect(x + width - handleSize/2, y - handleSize/2, handleSize, handleSize)
      ctx.fillRect(x - handleSize/2, y + height - handleSize/2, handleSize, handleSize)
      ctx.fillRect(x + width - handleSize/2, y + height - handleSize/2, handleSize, handleSize)
      
      // 四条边的中点
      ctx.fillRect(x + width/2 - handleSize/2, y - handleSize/2, handleSize, handleSize)
      ctx.fillRect(x + width/2 - handleSize/2, y + height - handleSize/2, handleSize, handleSize)
      ctx.fillRect(x - handleSize/2, y + height/2 - handleSize/2, handleSize, handleSize)
      ctx.fillRect(x + width - handleSize/2, y + height/2 - handleSize/2, handleSize, handleSize)
    }
  }
}

const getCanvasCoordinates = (event) => {
  const canvas = canvasRef.value
  const rect = canvas.getBoundingClientRect()
  return {
    x: (event.clientX - rect.left) / canvasWidth.value,
    y: (event.clientY - rect.top) / canvasHeight.value
  }
}

// 检测鼠标是否在标注框的调整手柄上
const getResizeHandle = (coords, annotation) => {
  const handleSize = 8 / canvasWidth.value // 8像素的手柄大小
  const x = annotation.x
  const y = annotation.y
  const w = annotation.width
  const h = annotation.height
  
  // 四个角
  if (Math.abs(coords.x - x) < handleSize && Math.abs(coords.y - y) < handleSize) return 'tl'
  if (Math.abs(coords.x - (x + w)) < handleSize && Math.abs(coords.y - y) < handleSize) return 'tr'
  if (Math.abs(coords.x - x) < handleSize && Math.abs(coords.y - (y + h)) < handleSize) return 'bl'
  if (Math.abs(coords.x - (x + w)) < handleSize && Math.abs(coords.y - (y + h)) < handleSize) return 'br'
  
  // 四条边
  if (Math.abs(coords.x - x) < handleSize && coords.y >= y && coords.y <= y + h) return 'l'
  if (Math.abs(coords.x - (x + w)) < handleSize && coords.y >= y && coords.y <= y + h) return 'r'
  if (Math.abs(coords.y - y) < handleSize && coords.x >= x && coords.x <= x + w) return 't'
  if (Math.abs(coords.y - (y + h)) < handleSize && coords.x >= x && coords.x <= x + w) return 'b'
  
  return ''
}

// 检测鼠标是否在标注框内部
const isInsideAnnotation = (coords, annotation) => {
  if (annotation.type === 'polygon' && annotation.points) {
    // 使用射线法判断点是否在多边形内
    return isPointInPolygon(coords, annotation.points)
  } else {
    // 矩形判断
    return coords.x >= annotation.x && 
           coords.x <= annotation.x + annotation.width &&
           coords.y >= annotation.y && 
           coords.y <= annotation.y + annotation.height
  }
}

// 射线法判断点是否在多边形内
const isPointInPolygon = (point, polygonPoints) => {
  let inside = false
  for (let i = 0, j = polygonPoints.length - 1; i < polygonPoints.length; j = i++) {
    const xi = polygonPoints[i].x, yi = polygonPoints[i].y
    const xj = polygonPoints[j].x, yj = polygonPoints[j].y
    
    const intersect = ((yi > point.y) !== (yj > point.y)) &&
      (point.x < (xj - xi) * (point.y - yi) / (yj - yi) + xi)
    if (intersect) inside = !inside
  }
  return inside
}

// 检测鼠标是否在多边形顶点附近
const getNearbyPolygonPoint = (coords, annotation) => {
  if (annotation.type !== 'polygon' || !annotation.points) return -1
  
  const threshold = 10 / canvasWidth.value // 10像素的容差
  for (let i = 0; i < annotation.points.length; i++) {
    const point = annotation.points[i]
    const distance = Math.sqrt(
      Math.pow(coords.x - point.x, 2) + Math.pow(coords.y - point.y, 2)
    )
    if (distance < threshold) return i
  }
  return -1
}

const handleMouseDown = (event) => {
  if (!currentImage.value) return
  
  const coords = getCanvasCoordinates(event)
  
  if (currentTool.value === 'polygon') {
    // 多边形绘制模式
    if (!isDrawingPolygon.value) {
      // 开始绘制新多边形
      isDrawingPolygon.value = true
      polygonPoints.value = [coords]
      selectedAnnotation.value = -1
    } else {
      // 检查是否点击在起始点附近（完成多边形）
      const firstPoint = polygonPoints.value[0]
      const distance = Math.sqrt(
        Math.pow((coords.x - firstPoint.x) * canvasWidth.value, 2) + 
        Math.pow((coords.y - firstPoint.y) * canvasHeight.value, 2)
      )
      
      if (distance < 10 && polygonPoints.value.length >= 3) {
        // 完成多边形
        const annotation = {
          type: 'polygon',
          class: currentClass.value,
          points: [...polygonPoints.value]
        }
        currentImage.value.annotations.push(annotation)
        selectedAnnotation.value = currentImage.value.annotations.length - 1
        
        // 重置状态
        isDrawingPolygon.value = false
        polygonPoints.value = []
        
        saveHistory()
        drawCanvas()
        ElMessage.success('多边形标注已完成')
      } else {
        // 添加新点
        polygonPoints.value.push(coords)
        drawCanvas()
      }
    }
  } else if (currentTool.value === 'rect') {
    // 检查是否点击在已选中的标注框上
    if (selectedAnnotation.value >= 0) {
      const annotation = currentAnnotations.value[selectedAnnotation.value]
      
      // 只对矩形标注处理调整手柄
      if (annotation.type !== 'polygon') {
        // 检查是否点击在调整手柄上
        const handle = getResizeHandle(coords, annotation)
        if (handle) {
          isResizing.value = true
          resizeHandle.value = handle
          resizeStartAnnotation.value = { ...annotation }
          dragStartPos.value = coords
          return
        }
      }
      
      // 检查是否点击在标注框内部（拖动）
      if (isInsideAnnotation(coords, annotation)) {
        isDragging.value = true
        dragStartPos.value = coords
        return
      }
    }
    
    // 否则开始绘制新的标注框
    isDrawing.value = true
    startPoint.value = coords
    selectedAnnotation.value = -1
  } else if (currentTool.value === 'select') {
    selectAnnotationAt(coords)
  } else if (currentTool.value === 'delete') {
    deleteAnnotationAt(coords)
  }
}

const handleMouseMove = (event) => {
  const coords = getCanvasCoordinates(event)
  
  // 多边形绘制时显示实时预览线
  if (isDrawingPolygon.value && polygonPoints.value.length > 0) {
    drawCanvas()
    
    // 绘制从最后一个点到鼠标位置的预览线
    const lastPoint = polygonPoints.value[polygonPoints.value.length - 1]
    ctx.strokeStyle = '#ffff00'
    ctx.lineWidth = 2
    ctx.setLineDash([5, 5])
    ctx.beginPath()
    ctx.moveTo(lastPoint.x * canvasWidth.value, lastPoint.y * canvasHeight.value)
    ctx.lineTo(coords.x * canvasWidth.value, coords.y * canvasHeight.value)
    ctx.stroke()
    ctx.setLineDash([])
    
    // 如果鼠标靠近起始点，高亮起始点
    const firstPoint = polygonPoints.value[0]
    const distance = Math.sqrt(
      Math.pow((coords.x - firstPoint.x) * canvasWidth.value, 2) + 
      Math.pow((coords.y - firstPoint.y) * canvasHeight.value, 2)
    )
    if (distance < 10 && polygonPoints.value.length >= 3) {
      ctx.fillStyle = '#ff0000'
      ctx.beginPath()
      ctx.arc(firstPoint.x * canvasWidth.value, firstPoint.y * canvasHeight.value, 8, 0, 2 * Math.PI)
      ctx.fill()
    }
    
    return
  }
  
  // 处理拖动标注框
  if (isDragging.value && selectedAnnotation.value >= 0) {
    const annotation = currentAnnotations.value[selectedAnnotation.value]
    const dx = coords.x - dragStartPos.value.x
    const dy = coords.y - dragStartPos.value.y
    
    if (annotation.type === 'polygon' && annotation.points) {
      // 拖动多边形
      annotation.points = annotation.points.map(p => ({
        x: Math.max(0, Math.min(1, p.x + dx)),
        y: Math.max(0, Math.min(1, p.y + dy))
      }))
    } else {
      // 拖动矩形
      annotation.x = Math.max(0, Math.min(1 - annotation.width, annotation.x + dx))
      annotation.y = Math.max(0, Math.min(1 - annotation.height, annotation.y + dy))
    }
    
    dragStartPos.value = coords
    drawCanvas()
    return
  }
  
  // 处理调整标注框大小（仅矩形）
  if (isResizing.value && selectedAnnotation.value >= 0) {
    const annotation = currentAnnotations.value[selectedAnnotation.value]
    const start = resizeStartAnnotation.value
    const dx = coords.x - dragStartPos.value.x
    const dy = coords.y - dragStartPos.value.y
    
    switch (resizeHandle.value) {
      case 'tl':
        annotation.x = start.x + dx
        annotation.y = start.y + dy
        annotation.width = start.width - dx
        annotation.height = start.height - dy
        break
      case 'tr':
        annotation.y = start.y + dy
        annotation.width = start.width + dx
        annotation.height = start.height - dy
        break
      case 'bl':
        annotation.x = start.x + dx
        annotation.width = start.width - dx
        annotation.height = start.height + dy
        break
      case 'br':
        annotation.width = start.width + dx
        annotation.height = start.height + dy
        break
      case 'l':
        annotation.x = start.x + dx
        annotation.width = start.width - dx
        break
      case 'r':
        annotation.width = start.width + dx
        break
      case 't':
        annotation.y = start.y + dy
        annotation.height = start.height - dy
        break
      case 'b':
        annotation.height = start.height + dy
        break
    }
    
    // 确保宽高不为负
    if (annotation.width < 0) {
      annotation.x += annotation.width
      annotation.width = -annotation.width
    }
    if (annotation.height < 0) {
      annotation.y += annotation.height
      annotation.height = -annotation.height
    }
    
    // 限制在画布范围内
    annotation.x = Math.max(0, Math.min(1, annotation.x))
    annotation.y = Math.max(0, Math.min(1, annotation.y))
    annotation.width = Math.max(0.01, Math.min(1 - annotation.x, annotation.width))
    annotation.height = Math.max(0.01, Math.min(1 - annotation.y, annotation.height))
    
    drawCanvas()
    return
  }
  
  // 处理绘制新标注框
  if (isDrawing.value && currentTool.value === 'rect') {
    drawCanvas()
    
    // 绘制预览框
    const x = Math.min(startPoint.value.x, coords.x) * canvasWidth.value
    const y = Math.min(startPoint.value.y, coords.y) * canvasHeight.value
    const width = Math.abs(coords.x - startPoint.value.x) * canvasWidth.value
    const height = Math.abs(coords.y - startPoint.value.y) * canvasHeight.value
    
    ctx.strokeStyle = '#ffff00'
    ctx.lineWidth = 2
    ctx.strokeRect(x, y, width, height)
    return
  }
  
  // 更新鼠标样式
  if (currentTool.value === 'rect' && selectedAnnotation.value >= 0) {
    const annotation = currentAnnotations.value[selectedAnnotation.value]
    const handle = getResizeHandle(coords, annotation)
    
    if (handle) {
      const cursors = {
        'tl': 'nw-resize',
        'tr': 'ne-resize',
        'bl': 'sw-resize',
        'br': 'se-resize',
        'l': 'w-resize',
        'r': 'e-resize',
        't': 'n-resize',
        'b': 's-resize'
      }
      canvasRef.value.style.cursor = cursors[handle]
    } else if (isInsideAnnotation(coords, annotation)) {
      canvasRef.value.style.cursor = 'move'
    } else {
      canvasRef.value.style.cursor = 'crosshair'
    }
  }
}

const handleMouseUp = (event) => {
  // 结束拖动或调整
  if (isDragging.value || isResizing.value) {
    isDragging.value = false
    isResizing.value = false
    resizeHandle.value = ''
    resizeStartAnnotation.value = null
    saveHistory() // 保存历史记录
    return
  }
  
  // 处理绘制新标注框
  if (isDrawing.value && currentTool.value === 'rect') {
    const coords = getCanvasCoordinates(event)
    
    const x = Math.min(startPoint.value.x, coords.x)
    const y = Math.min(startPoint.value.y, coords.y)
    const width = Math.abs(coords.x - startPoint.value.x)
    const height = Math.abs(coords.y - startPoint.value.y)
    
    // 只有在有效大小时才创建标注
    if (width > 0.01 && height > 0.01) {
      const annotation = {
        class: currentClass.value,
        x: x,
        y: y,
        width: width,
        height: height
      }
      
      currentImage.value.annotations.push(annotation)
      selectedAnnotation.value = currentImage.value.annotations.length - 1
      saveHistory() // 保存历史记录
      drawCanvas()
    }
    
    isDrawing.value = false
  }
}

const selectAnnotationAt = (coords) => {
  for (let i = currentAnnotations.value.length - 1; i >= 0; i--) {
    const annotation = currentAnnotations.value[i]
    if (coords.x >= annotation.x && 
        coords.x <= annotation.x + annotation.width &&
        coords.y >= annotation.y && 
        coords.y <= annotation.y + annotation.height) {
      selectedAnnotation.value = i
      drawCanvas()
      return
    }
  }
  selectedAnnotation.value = -1
  drawCanvas()
}

const deleteAnnotationAt = (coords) => {
  for (let i = currentAnnotations.value.length - 1; i >= 0; i--) {
    const annotation = currentAnnotations.value[i]
    if (coords.x >= annotation.x && 
        coords.x <= annotation.x + annotation.width &&
        coords.y >= annotation.y && 
        coords.y <= annotation.y + annotation.height) {
      currentImage.value.annotations.splice(i, 1)
      selectedAnnotation.value = -1
      drawCanvas()
      return
    }
  }
}

const selectAnnotation = (index) => {
  selectedAnnotation.value = index
  drawCanvas()
}

const deleteAnnotation = (index) => {
  currentImage.value.annotations.splice(index, 1)
  selectedAnnotation.value = -1
  saveHistory() // 保存历史记录
  drawCanvas()
}

const handleWheel = (event) => {
  event.preventDefault()
  // TODO: 实现缩放功能
}

// 处理右键点击
const handleRightClick = (event) => {
  event.preventDefault() // 阻止默认右键菜单
  
  // 如果正在绘制多边形，右键取消
  if (isDrawingPolygon.value) {
    cancelPolygon()
  }
}

// 取消多边形绘制
const cancelPolygon = () => {
  isDrawingPolygon.value = false
  polygonPoints.value = []
  drawCanvas()
  ElMessage.info('已取消多边形绘制')
}

const saveAnnotations = () => {
  if (fieldSample.value) { saveField(false); return }
  if (!currentImage.value) return
  
  const annotations = currentImage.value.annotations
  const yoloFormat = annotations.map(ann => {
    // 转换为YOLO相对坐标格式
    const centerX = (ann.x + ann.width / 2) / currentImage.value.width
    const centerY = (ann.y + ann.height / 2) / currentImage.value.height
    const width = ann.width / currentImage.value.width
    const height = ann.height / currentImage.value.height
    
    return `${ann.class} ${centerX.toFixed(6)} ${centerY.toFixed(6)} ${width.toFixed(6)} ${height.toFixed(6)}`
  }).join('\n')
  
  const fileName = currentImage.value.name.replace(/\.[^/.]+$/, '') + '.txt'
  const blob = new Blob([yoloFormat], { type: 'text/plain' })
  saveAs(blob, fileName)
  
  ElMessage.success('标注文件已保存')
}

// 数据增强相关方法
const showDataAugmentationDialog = () => {
  if (!currentImage.value) return
  showAugmentationDialog.value = true
  augmentationPreview.value = []
}

const generatePreview = async () => {
  if (!currentImage.value) return
  
  isGeneratingPreview.value = true
  try {
    // 生成3个预览样本
    const previews = []
    for (let i = 0; i < 3; i++) {
      // 生成随机变换参数
      const transformParams = {
        rotation: augmentationConfig.rotation ? (Math.random() - 0.5) * 30 : 0,
        scaleX: 1,
        scaleY: 1,
        flipX: false,
        flipY: false
      }
      
      if (augmentationConfig.scale) {
        transformParams.scaleX = 0.9 + Math.random() * 0.2;
        transformParams.scaleY = 0.9 + Math.random() * 0.2;
      }
      
      if (augmentationConfig.flip) {
        if (Math.random() > 0.5) transformParams.flipX = true;
        if (Math.random() > 0.5) transformParams.flipY = true;
      }
      
      const augmentedImage = await applyImageAugmentation(currentImage.value.url, transformParams)
      previews.push(augmentedImage)
    }
    augmentationPreview.value = previews
    ElMessage.success('预览生成完成')
  } catch (error) {
    console.error('预览生成失败:', error)
    ElMessage.error('预览生成失败: ' + error.message)
  } finally {
    isGeneratingPreview.value = false
  }
}

const applyDataAugmentation = async () => {
  if (!currentImage.value) return
  
  isApplyingAugmentation.value = true
  try {
    const originalImage = currentImage.value
    const newImages = []
    
    // 生成增强图片
    for (let i = 0; i < augmentationConfig.count; i++) {
      // 生成随机变换参数
      const transformParams = {
        rotation: augmentationConfig.rotation ? (Math.random() - 0.5) * 30 : 0, // ±15度
        scaleX: 1,
        scaleY: 1,
        flipX: false,
        flipY: false
      }
      
      // 缩放变换
      if (augmentationConfig.scale) {
        transformParams.scaleX = 0.9 + Math.random() * 0.2; // 0.9-1.1
        transformParams.scaleY = 0.9 + Math.random() * 0.2;
      }
      
      // 翻转变换
      if (augmentationConfig.flip) {
        if (Math.random() > 0.5) transformParams.flipX = true;
        if (Math.random() > 0.5) transformParams.flipY = true;
      }
      
      const augmentedImageUrl = await applyImageAugmentation(originalImage.url, transformParams)
      
      // 变换标注坐标
      const transformedAnnotations = transformAnnotations(
        originalImage.annotations, 
        originalImage.width, 
        originalImage.height,
        transformParams
      )
      
      // 创建新的图片对象
      const newImage = {
        id: Date.now() + i,
        name: `${originalImage.name.replace(/\.[^/.]+$/, '')}_aug_${i + 1}.png`,
        url: augmentedImageUrl,
        width: originalImage.width,
        height: originalImage.height,
        annotations: transformedAnnotations
      }
      
      newImages.push(newImage)
    }
    
    // 添加到图片列表
    imageList.value.push(...newImages)
    
    ElMessage.success(`成功生成 ${augmentationConfig.count} 张增强图片`)
    showAugmentationDialog.value = false
    
  } catch (error) {
    console.error('数据增强失败:', error)
    ElMessage.error('数据增强失败: ' + error.message)
  } finally {
    isApplyingAugmentation.value = false
  }
}

// 标注坐标变换函数
const transformAnnotations = (annotations, imgWidth, imgHeight, transformParams) => {
  return annotations.map(annotation => {
    // 获取原始标注框的中心点和尺寸
    const centerX = annotation.x + annotation.width / 2
    const centerY = annotation.y + annotation.height / 2
    const width = annotation.width
    const height = annotation.height
    
    // 转换为中心点坐标系 (-0.5 到 0.5)
    let x = centerX - 0.5
    let y = centerY - 0.5
    
    // 应用旋转变换
    if (transformParams.rotation !== 0) {
      const cos = Math.cos(transformParams.rotation * Math.PI / 180)
      const sin = Math.sin(transformParams.rotation * Math.PI / 180)
      const newX = x * cos - y * sin
      const newY = x * sin + y * cos
      x = newX
      y = newY
    }
    
    // 应用缩放变换
    x *= transformParams.scaleX
    y *= transformParams.scaleY
    const newWidth = width * Math.abs(transformParams.scaleX)
    const newHeight = height * Math.abs(transformParams.scaleY)
    
    // 应用翻转变换
    if (transformParams.flipX) {
      x = -x
    }
    if (transformParams.flipY) {
      y = -y
    }
    
    // 转换回图像坐标系 (0 到 1)
    const newCenterX = x + 0.5
    const newCenterY = y + 0.5
    
    // 确保坐标在有效范围内
    if (newCenterX < 0 || newCenterX > 1 || newCenterY < 0 || newCenterY > 1 ||
        newWidth <= 0 || newWidth > 1 || newHeight <= 0 || newHeight > 1) {
      // 如果变换后超出范围，则返回null表示该标注应该被过滤掉
      return null
    }
    
    // 创建新的标注对象
    return {
      ...annotation,
      x: newCenterX - newWidth / 2,
      y: newCenterY - newHeight / 2,
      width: newWidth,
      height: newHeight
    }
  }).filter(annotation => annotation !== null) // 过滤掉超出范围的标注
}

// 图片增强处理函数
const applyImageAugmentation = async (imageUrl, transformParams) => {
  return new Promise((resolve) => {
    const img = new Image()
    img.crossOrigin = 'anonymous'
    
    img.onload = () => {
      const canvas = document.createElement('canvas')
      const ctx = canvas.getContext('2d')
      
      canvas.width = img.width
      canvas.height = img.height
      
      // 应用变换
      ctx.save()
      
      // 设置变换中心点
      const centerX = canvas.width / 2
      const centerY = canvas.height / 2
      ctx.translate(centerX, centerY)
      
      // 旋转
      if (transformParams.rotation) {
        const angle = transformParams.rotation * Math.PI / 180
        ctx.rotate(angle)
      }
      
      // 缩放和翻转
      const scaleX = transformParams.flipX ? -transformParams.scaleX : transformParams.scaleX
      const scaleY = transformParams.flipY ? -transformParams.scaleY : transformParams.scaleY
      ctx.scale(scaleX, scaleY)
      
      // 绘制图片
      ctx.drawImage(img, -img.width / 2, -img.height / 2)
      ctx.restore()
      
      resolve(canvas.toDataURL('image/png'))
    }
    
    img.src = imageUrl
  })
}

const exportDataset = async () => {
  if (imageList.value.length === 0) return
  
  try {
    const result = await ElMessageBox.confirm(
      '是否导出完整数据集？将包含所有图片和标注文件。',
      '导出数据集',
      {
        confirmButtonText: '导出',
        cancelButtonText: '取消'
      }
    )
    
    if (result === 'confirm') {
      // 创建ZIP文件
      const JSZip = (await import('jszip')).default
      const zip = new JSZip()
      
      // 计算数据分割（80%训练，20%验证）
      const totalImages = imageList.value.length
      const trainCount = Math.floor(totalImages * 0.8)
      const valCount = totalImages - trainCount
      
      // 随机打乱图片顺序
      const shuffledImages = [...imageList.value].sort(() => Math.random() - 0.5)
      const trainImages = shuffledImages.slice(0, trainCount)
      const valImages = shuffledImages.slice(trainCount)
      
      // 添加训练集
      for (const image of trainImages) {
        // 添加训练图片
        const imageBlob = await fetch(image.url).then(r => r.blob())
        zip.file(`train/images/${image.name}`, imageBlob)
        
        // 添加训练标注文件
        if (image.annotations.length > 0) {
          const annotations = image.annotations.map(ann => {
            // 检查坐标是否已经是相对坐标（0-1之间）
            let centerX, centerY, width, height
            
            if (ann.x <= 1 && ann.y <= 1 && ann.width <= 1 && ann.height <= 1) {
              // 已经是相对坐标，直接使用
              centerX = ann.x + ann.width / 2
              centerY = ann.y + ann.height / 2
              width = ann.width
              height = ann.height
            } else {
              // 像素坐标，需要转换为相对坐标
              centerX = (ann.x + ann.width / 2) / image.width
              centerY = (ann.y + ann.height / 2) / image.height
              width = ann.width / image.width
              height = ann.height / image.height
            }
            
            return `${ann.class} ${centerX.toFixed(6)} ${centerY.toFixed(6)} ${width.toFixed(6)} ${height.toFixed(6)}`
          }).join('\n')
          
          const labelFileName = image.name.replace(/\.[^/.]+$/, '') + '.txt'
          zip.file(`train/labels/${labelFileName}`, annotations)
        }
      }
      
      // 添加验证集
      for (const image of valImages) {
        // 添加验证图片
        const imageBlob = await fetch(image.url).then(r => r.blob())
        zip.file(`val/images/${image.name}`, imageBlob)
        
        // 添加验证标注文件
        if (image.annotations.length > 0) {
          const annotations = image.annotations.map(ann => {
            // 检查坐标是否已经是相对坐标（0-1之间）
            let centerX, centerY, width, height
            
            if (ann.x <= 1 && ann.y <= 1 && ann.width <= 1 && ann.height <= 1) {
              // 已经是相对坐标，直接使用
              centerX = ann.x + ann.width / 2
              centerY = ann.y + ann.height / 2
              width = ann.width
              height = ann.height
            } else {
              // 像素坐标，需要转换为相对坐标
              centerX = (ann.x + ann.width / 2) / image.width
              centerY = (ann.y + ann.height / 2) / image.height
              width = ann.width / image.width
              height = ann.height / image.height
            }
            
            return `${ann.class} ${centerX.toFixed(6)} ${centerY.toFixed(6)} ${width.toFixed(6)} ${height.toFixed(6)}`
          }).join('\n')
          
          const labelFileName = image.name.replace(/\.[^/.]+$/, '') + '.txt'
          zip.file(`val/labels/${labelFileName}`, annotations)
        }
      }
      
      // 创建测试集目录（即使为空）
      zip.file('test/images/.gitkeep', '')
      zip.file('test/labels/.gitkeep', '')
      
      // 添加类别配置文件
      const classConfig = classList.value.map((cls, index) => `${index}: ${cls}`).join('\n')
      zip.file('classes.txt', classConfig)
      
      // 创建YOLO格式的dataset.yaml配置文件
      // 注意：path字段在实际使用时需要用户根据解压位置调整为绝对路径
      const datasetYaml = `names:
${classList.value.map((cls, index) => `  ${index}: ${cls}`).join('\n')}
nc: ${classList.value.length}
path: /path/to/your/dataset  # 请解压后修改为实际的绝对路径
train: train
val: val
test: test
`
      zip.file('dataset.yaml', datasetYaml)
      
      // 添加README说明文件
      const readme = `# YOLO Dataset

## 数据集结构
\`\`\`
dataset/
├── train/
│   ├── images/     # 训练图片
│   └── labels/     # 训练标签 (.txt格式)
├── val/
│   ├── images/     # 验证图片
│   └── labels/     # 验证标签 (.txt格式)
├── test/
│   ├── images/     # 测试图片
│   └── labels/     # 测试标签 (.txt格式)
├── dataset.yaml   # 数据集配置文件
└── classes.txt    # 类别列表

## 标签格式 (YOLO格式)
每个图片对应一个同名的.txt标签文件，格式为:
class_id center_x center_y width height

其中坐标为相对坐标 (0-1之间)

## 数据集统计
- 训练集: ${trainCount} 张图片
- 验证集: ${valCount} 张图片
- 总计: ${totalImages} 张图片
- 类别数: ${classList.value.length}
- 类别: ${classList.value.join(', ')}

## 使用方法
1. 解压数据集到目标目录
2. 在YOLO训练脚本中指定dataset.yaml路径
3. 开始训练！
\`\`\`
`
      zip.file('README.md', readme)
      
      // 生成ZIP文件
      const zipBlob = await zip.generateAsync({ type: 'blob' })
      const timestamp = new Date().toISOString().slice(0, 19).replace(/:/g, '-')
      saveAs(zipBlob, `yolo_dataset_${timestamp}.zip`)
      
      ElMessage.success(`数据集导出成功！训练集${trainCount}张，验证集${valCount}张`)
    }
  } catch (error) {
    console.error('导出失败:', error)
    ElMessage.error('导出失败')
  }
}

const addClass = () => {
  classForm.classes.push('')
}

const removeClass = (index) => {
  if (classForm.classes.length > 1) {
    classForm.classes.splice(index, 1)
  }
}

const saveClasses = () => {
  const validClasses = classForm.classes.filter(cls => cls.trim())
  if (validClasses.length === 0) {
    ElMessage.warning('至少需要一个类别')
    return
  }
  
  classList.value = validClasses
  localStorage.setItem('annotationClasses', JSON.stringify(validClasses))
  showClassDialog.value = false
}

// 键盘事件处理
const handleKeyDown = (event) => {
  if (!currentImage.value) return
  
  // Ctrl+Z 撤销
  if (event.ctrlKey && event.key === 'z') {
    event.preventDefault()
    undo()
    return
  }
  
  // Ctrl+Y 重做
  if (event.ctrlKey && event.key === 'y') {
    event.preventDefault()
    redo()
    return
  }
  
  switch (event.key) {
    case 'a':
    case 'A':
      if (currentImageIndex.value > 0) {
        selectImage(currentImageIndex.value - 1)
      }
      break
    case 'd':
    case 'D':
      if (currentImageIndex.value < imageList.value.length - 1) {
        selectImage(currentImageIndex.value + 1)
      }
      break
    case 'Delete':
      if (selectedAnnotation.value >= 0) {
        deleteAnnotation(selectedAnnotation.value)
      }
      break
    case 'Escape':
      // 取消多边形绘制
      if (isDrawingPolygon.value) {
        cancelPolygon()
      }
      break
    default:
      // 数字键选择类别
      const num = parseInt(event.key)
      if (num >= 1 && num <= classList.value.length) {
        currentClass.value = num - 1
      }
      break
  }
}

// 生命周期
onMounted(() => {
  document.addEventListener('keydown', handleKeyDown)
  
  const savedClasses = localStorage.getItem('annotationClasses')
  if (savedClasses) {
    try {
      const parsedClasses = JSON.parse(savedClasses)
      if (Array.isArray(parsedClasses) && parsedClasses.length > 0) {
        classList.value = parsedClasses
        classForm.classes = [...parsedClasses]
      }
    } catch (e) {
      console.error('Failed to parse classes from localStorage', e)
      // 如果解析失败，可以选择保留默认值或清空
      localStorage.removeItem('annotationClasses')
    }
  }
  
  // 加载可用模型列表
  loadAvailableModels()
  loadFieldSample()
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeyDown)
})
watch(() => route.query.sample, () => loadFieldSample())
</script>

<style scoped>
.field-banner { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; padding: 12px 20px; background: #eff6ff; border-bottom: 1px solid #dbeafe; color: #334155; }
.annotation-page {
  height: 100vh;
  display: flex;
  flex-direction: column;
}

.toolbar {
  background: white;
  border-bottom: 1px solid #e4e7ed;
  padding: 10px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
}

.toolbar-left,
.toolbar-center,
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.main-content {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.sidebar {
  width: 250px;
  background: #f5f7fa;
  border-right: 1px solid #e4e7ed;
  display: flex;
  flex-direction: column;
}

.sidebar-header {
  padding: 15px;
  border-bottom: 1px solid #e4e7ed;
  background: white;
}

.sidebar-header h3 {
  margin: 0;
  color: #303133;
}

.image-list {
  flex: 1;
  overflow-y: auto;
  padding: 10px;
}

.image-item {
  display: flex;
  align-items: center;
  padding: 10px;
  background: white;
  border-radius: 4px;
  margin-bottom: 8px;
  cursor: pointer;
  transition: all 0.3s;
  position: relative;
}

.image-item:hover {
  background: #ecf5ff;
}

.image-item:hover .delete-image-btn {
  opacity: 1;
}

.image-item.active {
  background: #409eff;
  color: white;
}

.delete-image-btn {
  position: absolute;
  top: 5px;
  right: 5px;
  opacity: 0;
  transition: opacity 0.3s;
  z-index: 10;
}

.image-item.active .delete-image-btn {
  opacity: 0.8;
}

.image-item.active .delete-image-btn:hover {
  opacity: 1;
}

.image-item img {
  width: 50px;
  height: 50px;
  object-fit: cover;
  border-radius: 4px;
  margin-right: 10px;
}

.image-info {
  flex: 1;
  min-width: 0;
  padding-right: 30px;
}

.image-name {
  font-weight: bold;
  margin-bottom: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.annotation-count {
  font-size: 12px;
  opacity: 0.8;
}

.canvas-area {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f0f0f0;
  overflow: hidden;
}

.canvas-container {
  position: relative;
  max-width: 100%;
  max-height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.polygon-tip {
  width: 100%;
  max-width: 500px;
  order: 2;
}

.canvas-container canvas {
  border: 1px solid #ddd;
  background: white;
  cursor: crosshair;
  order: 1;
}

.empty-canvas {
  text-align: center;
  color: #909399;
}

.properties-panel {
  width: 300px;
  background: #f5f7fa;
  border-left: 1px solid #e4e7ed;
  display: flex;
  flex-direction: column;
}

.panel-header {
  padding: 15px;
  border-bottom: 1px solid #e4e7ed;
  background: white;
}

.panel-header h3 {
  margin: 0;
  color: #303133;
}

.annotations-list {
  flex: 1;
  overflow-y: auto;
  padding: 10px;
}

.annotation-item {
  background: white;
  border-radius: 4px;
  padding: 10px;
  margin-bottom: 8px;
  cursor: pointer;
  transition: all 0.3s;
}

.annotation-item:hover {
  background: #ecf5ff;
}

.annotation-item.selected {
  background: #409eff;
  color: white;
}

.annotation-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 5px;
}

.class-label {
  font-weight: bold;
}

.annotation-coords {
  font-size: 12px;
  opacity: 0.8;
}

.shortcuts-help {
  padding: 15px;
  border-top: 1px solid #e4e7ed;
  background: white;
}

.shortcuts-help h4 {
  margin: 0 0 10px 0;
  color: #303133;
}

.shortcut-item {
  display: flex;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: 12px;
}

.shortcut-item kbd {
  background: #f5f7fa;
  border: 1px solid #ddd;
  border-radius: 3px;
  padding: 2px 6px;
  font-family: monospace;
}

.tool-help {
  padding: 15px;
  border-top: 1px solid #e4e7ed;
  background: #fff9e6;
  margin-top: 10px;
}

.tool-help h4 {
  margin: 0 0 10px 0;
  color: #e6a23c;
  font-size: 14px;
}

.tool-help ul {
  margin: 0;
  padding-left: 20px;
}

.tool-help li {
  font-size: 12px;
  color: #606266;
  margin-bottom: 5px;
}

.class-editor .class-list {
  margin-bottom: 10px;
}

.class-item {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

@media (max-width: 1024px) {
  .sidebar {
    width: 200px;
  }
  
  .properties-panel {
    width: 250px;
  }
}

@media (max-width: 768px) {
  .main-content {
    flex-direction: column;
  }
  
  .sidebar,
  .properties-panel {
    width: 100%;
    height: 200px;
  }
  
  .canvas-area {
    height: 400px;
  }
}

/* 数据增强对话框样式 */
.augmentation-config {
  padding: 20px 0;
}

.augmentation-preview {
  margin-top: 20px;
  padding: 15px;
  background: #f5f7fa;
  border-radius: 8px;
}

.augmentation-preview h4 {
  margin: 0 0 15px 0;
  color: #303133;
  font-size: 16px;
}

.preview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.preview-item {
  text-align: center;
}

.preview-item img {
  max-width: 100%;
  max-height: 120px;
  border-radius: 4px;
  border: 2px solid #e4e7ed;
  object-fit: contain;
}

.el-form-item {
  margin-bottom: 18px;
}

.el-form-item__label {
  font-weight: 500;
}

/* 视频帧提取对话框样式 */
.video-frame-config {
  padding: 10px 0;
}

.video-info-display {
  background: #f5f7fa;
  padding: 15px;
  border-radius: 8px;
  line-height: 1.8;
}

.video-info-display p {
  margin: 5px 0;
  color: #606266;
}

.video-info-display strong {
  color: #303133;
  margin-right: 8px;
}

/* AI辅助标注对话框样式 */
.ai-assist-config {
  padding: 10px 0;
}
</style>
