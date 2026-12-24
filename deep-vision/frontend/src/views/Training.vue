<template>
  <div class="training-page">
    <div class="page-header">
      <h1>模型训练</h1>
      <p>配置和启动YOLO模型训练任务</p>
    </div>
    
    <div class="page-content">
      <el-row :gutter="20">
        <!-- 训练配置 -->
        <el-col :xs="24" :lg="16">
          <el-card class="config-card">
            <template #header>
              <div class="card-header">
                <span>训练配置</span>
                <el-button @click="loadPreset" type="text">
                  <el-icon><Folder /></el-icon>
                  加载预设
                </el-button>
              </div>
            </template>
            
            <el-form :model="trainingConfig" label-width="120px" class="training-form">
              <el-row :gutter="20">
                <el-col :xs="24" :sm="12">
                  <el-form-item label="数据集路径">
                    <el-input 
                      v-model="trainingConfig.datasetPath" 
                      placeholder="选择数据集路径"
                      readonly
                    >
                      <template #append>
                        <el-button @click="selectDataset">选择</el-button>
                      </template>
                    </el-input>
                  </el-form-item>
                </el-col>
                
                <el-col :xs="24" :sm="12">
                  <el-form-item label="预训练模型">
                    <el-select v-model="trainingConfig.modelName" placeholder="选择模型">
                      <el-option 
                        v-for="model in availableModels"
                        :key="model.name"
                        :label="model.name"
                        :value="model.name"
                      />
                    </el-select>
                  </el-form-item>
                </el-col>
              </el-row>
              
              <el-row :gutter="20">
                <el-col :xs="24" :sm="12">
                  <el-form-item label="训练轮数">
                    <el-input-number 
                      v-model="trainingConfig.epochs" 
                      :min="1" 
                      :max="1000"
                      controls-position="right"
                    />
                  </el-form-item>
                </el-col>
                
                <el-col :xs="24" :sm="12">
                  <el-form-item label="批次大小">
                    <el-input-number 
                      v-model="trainingConfig.batchSize" 
                      :min="1" 
                      :max="64"
                      controls-position="right"
                    />
                  </el-form-item>
                </el-col>
              </el-row>
              
              <el-row :gutter="20">
                <el-col :xs="24" :sm="12">
                  <el-form-item label="图片尺寸">
                    <el-select v-model="trainingConfig.imgSize">
                      <el-option label="320x320" :value="320" />
                      <el-option label="416x416" :value="416" />
                      <el-option label="512x512" :value="512" />
                      <el-option label="640x640" :value="640" />
                    </el-select>
                  </el-form-item>
                </el-col>
                
                <el-col :xs="24" :sm="12">
                  <el-form-item label="学习率">
                    <div class="param-input-group">
                      <el-input-number 
                        v-model="trainingConfig.learningRate" 
                        :min="0.0001" 
                        :max="0.1"
                        :step="0.001"
                        controls-position="right"
                        style="width: 200px;"
                      />
                      <el-dropdown @command="applyPreset" style="margin-left: 8px;">
                        <el-button type="text" size="small">
                          建议参数 <el-icon><ArrowDown /></el-icon>
                        </el-button>
                        <template #dropdown>
                          <el-dropdown-menu>
                            <el-dropdown-item disabled>场景优化</el-dropdown-item>
                            <el-dropdown-item command="portrait">人像检测</el-dropdown-item>
                            <el-dropdown-item command="vehicle">车辆检测</el-dropdown-item>
                            <el-dropdown-item command="safety_helmet">安全帽检测</el-dropdown-item>
                            <el-dropdown-item command="mask_detection">口罩检测</el-dropdown-item>
                            <el-dropdown-item command="animal_detection">动物检测</el-dropdown-item>
                            <el-dropdown-item command="waste_classification">垃圾分类</el-dropdown-item>
                            <el-dropdown-item command="crop_detection">农作物检测</el-dropdown-item>
                            <el-dropdown-item command="defect_detection">缺陷检测</el-dropdown-item>
                            <el-dropdown-item command="text_detection">文字检测</el-dropdown-item>
                            <el-dropdown-item command="qr_optimized">二维码优化</el-dropdown-item>
                            <el-dropdown-item disabled divided>按数据集大小</el-dropdown-item>
                            <el-dropdown-item command="small_dataset">小数据集</el-dropdown-item>
                            <el-dropdown-item command="general">通用检测</el-dropdown-item>
                            <el-dropdown-item command="large_dataset">大数据集</el-dropdown-item>
                            <el-dropdown-item disabled divided>训练策略</el-dropdown-item>
                            <el-dropdown-item command="fine_tune">微调模式</el-dropdown-item>
                            <el-dropdown-item command="high_precision">高精度模式</el-dropdown-item>
                            <el-dropdown-item command="fast_training">快速训练</el-dropdown-item>
                            <el-dropdown-item command="overfit_prevention">防过拟合</el-dropdown-item>
                          </el-dropdown-menu>
                        </template>
                      </el-dropdown>
                    </div>
                  </el-form-item>
                </el-col>
              </el-row>
              
              <el-row :gutter="20">
                <el-col :xs="24" :sm="12">
                  <el-form-item label="设备">
                    <el-select v-model="trainingConfig.device">
                      <el-option label="自动选择" value="auto" />
                      <el-option label="CPU" value="cpu" />
                      <el-option label="GPU 0" value="0" />
                      <el-option label="GPU 1" value="1" />
                    </el-select>
                  </el-form-item>
                </el-col>
                
                <el-col :xs="24" :sm="12">
                  <el-form-item label="项目名称">
                    <el-input v-model="trainingConfig.projectName" placeholder="输入项目名称" />
                  </el-form-item>
                </el-col>
              </el-row>
              
              <el-form-item label="训练类别">
                <el-select 
                  v-model="trainingConfig.classNames" 
                  multiple 
                  placeholder="从标注类别中选择"
                  style="width: 100%;"
                  filterable
                >
                  <el-option
                    v-for="item in annotationClasses"
                    :key="item"
                    :label="item"
                    :value="item"
                  />
                </el-select>
              </el-form-item>
              
              <el-form-item>
                <el-button 
                  type="primary" 
                  @click="startTraining"
                  :loading="isTraining"
                  :disabled="!canStartTraining"
                >
                  <el-icon><VideoPlay /></el-icon>
                  {{ isTraining ? '训练中...' : '开始训练' }}
                </el-button>
                <el-button @click="resetConfig">
                  <el-icon><RefreshRight /></el-icon>
                  重置配置
                </el-button>
              </el-form-item>
            </el-form>
          </el-card>
          
          <!-- 训练效果优化建议 -->
          <el-card class="tips-card">
            <template #header>
              <span>训练效果优化建议</span>
            </template>
            
            <div class="optimization-tips">
              <h4>预设参数适用场景</h4>
              
              <div class="preset-section">
                <h5>场景优化（推荐优先选择）</h5>
                <div class="preset-item">
                  <strong>人像检测</strong>
                  <p>适合：人脸识别、人体检测、人员计数、姿态识别</p>
                  <p>特点：标准学习率 + 中批次 + 充足轮数（120轮），适合学习人体特征</p>
                  <p>建议：准备200+张包含不同角度、光照、遮挡情况的人像样本</p>
                </div>
                
                <div class="preset-item">
                  <strong>车辆检测</strong>
                  <p>适合：车辆识别、车牌检测、交通流量统计、停车场管理</p>
                  <p>特点：标准参数 + 较多轮数（150轮），应对多种车型和场景</p>
                  <p>建议：包含不同车型、角度、天气（晴天/雨天/夜间）的样本</p>
                </div>
                
                <div class="preset-item">
                  <strong>安全帽检测</strong>
                  <p>适合：施工现场安全监控、工人工装检测、安全合规监督</p>
                  <p>特点：标准参数快速收敛（100轮），适合实时监控场景</p>
                  <p>建议：包含佩戴/未佩戴两类样本，多角度、不同距离的现场图片</p>
                </div>
                
                <div class="preset-item">
                  <strong>口罩检测</strong>
                  <p>适合：疫情防控、公共场所卫生监督、健康码核验</p>
                  <p>特点：快速训练（80轮），满足实时监控需求</p>
                  <p>建议：包含正确佩戴、错误佩戴、未佩戴三类，人脸正面、侧面等多角度</p>
                </div>
                
                <div class="preset-item">
                  <strong>动物检测</strong>
                  <p>适合：野生动物保护、宠物识别、动物行为分析、畜牧监控</p>
                  <p>特点：充足轮数（120轮）学习动物特征，适应复杂环境</p>
                  <p>建议：包含不同姿态、环境的样本，推荐配合红外相机、夜视设备数据</p>
                </div>
                
                <div class="preset-item">
                  <strong>垃圾分类</strong>
                  <p>适合：垃圾自动分类、智能回收站、环保监督、资源回收</p>
                  <p>特点：较多轮数（150轮）处理复杂类别，多类别识别</p>
                  <p>建议：每个垃圾类别100+张样本，包含不同光照、背景的图片</p>
                </div>
                
                <div class="preset-item">
                  <strong>农作物检测</strong>
                  <p>适合：作物生长监测、病虫害识别、产量预估、智慧农业</p>
                  <p>特点：中等学习率 + 小批次（150轮），关注细节特征</p>
                  <p>建议：包含不同生长阶段、病害类型的样本，推荐多时段采集数据</p>
                </div>
                
                <div class="preset-item">
                  <strong>缺陷检测</strong>
                  <p>适合：工业质检、表面瑕疵、裂纹、划痕、污渍检测</p>
                  <p>特点：低学习率 + 小批次 + 大量轮数（200轮），捕捉细微特征</p>
                  <p>要求：高质量标注 + 充足样本，建议每种缺陷类型100+张</p>
                </div>
                
                <div class="preset-item">
                  <strong>文字检测</strong>
                  <p>适合：场景文字、标识牌、文档OCR前处理、招牌识别</p>
                  <p>特点：中等学习率 + 适中批次，平衡速度与精度</p>
                  <p>建议：包含多种字体、大小、角度、光照条件的文字样本</p>
                </div>
                
                <div class="preset-item">
                  <strong>二维码优化</strong>
                  <p>适合：二维码、条码、小目标检测</p>
                  <p>特点：低学习率 + 小批次 + 适中轮数，确保小目标精确识别</p>
                </div>
              </div>
              
              <div class="preset-section">
                <h5>按数据集大小选择</h5>
                <div class="preset-item">
                  <strong>小数据集（&lt;100张）</strong>
                  <p>适合：初期原型、POC验证、样本稀缺场景</p>
                  <p>建议：配合数据增强（AI辅助标注、视频拆帧）扩充样本</p>
                </div>
                
                <div class="preset-item">
                  <strong>通用检测（100-1000张）</strong>
                  <p>适合：大多数目标检测任务、标准业务场景</p>
                  <p>特点：平衡训练速度与精度，适合快速上线</p>
                </div>
                
                <div class="preset-item">
                  <strong>大数据集（1000+张）</strong>
                  <p>适合：生产环境、高精度要求、多类别复杂场景</p>
                  <p>要求：建议使用GPU加速，训练时间2-6小时</p>
                </div>
              </div>
              
              <div class="preset-section">
                <h5>特殊训练策略</h5>
                <div class="preset-item">
                  <strong>微调模式</strong>
                  <p>适合：已有相似场景模型、迁移学习</p>
                  <p>特点：极小学习率保护预训练权重，快速收敛</p>
                </div>
                
                <div class="preset-item">
                  <strong>高精度模式</strong>
                  <p>适合：生产部署、追求最佳mAP指标</p>
                  <p>特点：300轮充分学习，训练时间1-3小时</p>
                </div>
                
                <div class="preset-item">
                  <strong>快速训练</strong>
                  <p>适合：快速验证、原型开发、参数调试</p>
                  <p>特点：小尺寸 + 大批次，10-30分钟完成</p>
                </div>
                
                <div class="preset-item">
                  <strong>防过拟合</strong>
                  <p>适合：小数据集但标注质量高的场景</p>
                  <p>策略：低学习率 + 小批次 + 数据增强</p>
                </div>
              </div>
              
              <div class="key-tips">
                <h4>关键优化要点</h4>
                <ul>
                  <li><strong>数据质量 &gt; 数量：</strong>标注准确性比图片数量更重要，建议先精标100张再扩展</li>
                  <li><strong>类别平衡：</strong>确保每个类别样本数量相近，避免类别不平衡导致偏向性预测</li>
                  <li><strong>数据增强：</strong>使用AI辅助标注或视频拆帧增加样本多样性，提升模型泛化能力</li>
                  <li><strong>模型选择：</strong>小数据集用yolov8n/yolo11n（快速），大数据集用yolov8s/m（精准）</li>
                  <li><strong>训练监控：</strong>实时查看训练日志，关注mAP50、mAP50-95指标变化趋势</li>
                  <li><strong>防止过拟合：</strong>如训练集精度高但验证集低，需降低学习率或减少训练轮数</li>
                  <li><strong>充分训练：</strong>如果各项指标还在上升，可适当增加训练轮数直至收敛</li>
                </ul>
              </div>
            </div>
          </el-card>
        </el-col>
        
        <!-- 训练状态 -->
        <el-col :xs="24" :lg="8">
          <el-card class="status-card">
            <template #header>
              <div class="card-header">
                <span>训练状态</span>
                <el-button @click="refreshTasks" :loading="loadingTasks">
                  <el-icon><Refresh /></el-icon>
                </el-button>
              </div>
            </template>
            
            <div class="training-tasks">
              <div v-if="activeTasks.length === 0" class="empty-tasks">
                <el-empty description="暂无训练任务" />
              </div>
              
              <div v-for="task in activeTasks" :key="task.id" class="task-item">
                <div class="task-header">
                  <span class="task-name">{{ task.name }}</span>
                  <el-tag :type="getTaskTagType(task.status)" size="small">
                    {{ getTaskStatusText(task.status) }}
                  </el-tag>
                </div>
                
                <div class="task-progress">
                  <el-progress 
                    :percentage="task.progress" 
                    :status="getProgressStatus(task.status)"
                    :stroke-width="8"
                  />
                </div>
                
                <div class="task-info">
                  <small>{{ task.message }}</small>
                </div>
                
                <div class="task-actions">
                  <el-button size="small" @click="viewTaskDetail(task)">
                    <el-icon><View /></el-icon>
                    详情
                  </el-button>
                  <el-button 
                    v-if="canSubmit && ['pending', 'running'].includes(task.status)"
                    size="small" 
                    type="danger" 
                    @click="stopTask(task)"
                  >
                    <el-icon><VideoPause /></el-icon>
                    停止
                  </el-button>
                </div>
              </div>
            </div>
          </el-card>
          
          <!-- 系统资源 -->
          <ResourceStatus />
        </el-col>
      </el-row>
    </div>
    
    <!-- 数据集选择对话框 -->
    <el-dialog v-model="showDatasetDialog" width="900px">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span>选择数据集</span>
          <el-button 
            type="primary" 
            size="small" 
            @click="loadDatasetList(true)"
            :loading="isLoadingDatasets"
          >
            刷新列表
          </el-button>
        </div>
      </template>
      <el-table 
        :data="datasetList" 
        @row-click="selectDatasetRow"
        highlight-current-row
        :row-class-name="getRowClassName"
      >
        <el-table-column width="50">
          <template #default="{ row }">
            <el-radio 
              v-model="selectedDatasetId" 
              :label="row.id"
              @change="selectDatasetRow(row)"
            >
              <span></span>
            </el-radio>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="数据集名称" min-width="200">
          <template #default="{ row }">
            <div class="dataset-name">
              <el-tag v-if="row.type === 'default'" type="info" size="small">默认</el-tag>
              <el-tag v-else type="success" size="small">上传</el-tag>
              <span style="margin-left: 8px;">{{ row.name }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="image_count" label="图片数" width="80" align="center">
          <template #default="{ row }">
            <el-tag 
              :type="(row.image_count || row.imageCount || 0) > 0 ? 'success' : 'info'" 
              size="small"
              effect="dark"
              style="min-width: 40px; text-align: center;"
            >
              {{ row.image_count || row.imageCount || 0 }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="label_count" label="标注数" width="80" align="center">
          <template #default="{ row }">
            <el-tag 
              :type="(row.label_count || row.labelCount || 0) > 0 ? 'warning' : 'info'" 
              size="small"
              effect="dark"
              style="min-width: 40px; text-align: center;"
            >
              {{ row.label_count || row.labelCount || 0 }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="size" label="大小" width="100" align="center">
          <template #default="{ row }">
            {{ formatFileSize(row.size || 0) }}
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag 
              :type="row.status === 'ready' ? 'success' : 'info'" 
              size="small"
            >
              {{ row.status === 'ready' ? '就绪' : '默认' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      
      <div v-if="selectedDatasetInfo" class="selected-info" style="margin-top: 15px; padding: 10px; background: #f0f9ff; border-radius: 4px;">
        <h4 style="margin: 0 0 8px 0; color: #1f2937;">已选择数据集:</h4>
        <p style="margin: 0; color: #6b7280;">
          <strong>{{ selectedDatasetInfo.name }}</strong> - 
          {{ selectedDatasetInfo.image_count || selectedDatasetInfo.imageCount || 0 }} 张图片, 
          {{ formatFileSize(selectedDatasetInfo.size || 0) }}
        </p>
      </div>
      
      <template #footer>
        <el-button @click="showDatasetDialog = false">取消</el-button>
        <el-button @click="loadDatasetList(true)" :loading="isLoadingDatasets" type="info">
          刷新列表
        </el-button>
        <el-button 
          type="primary" 
          @click="confirmDatasetSelection"
          :disabled="!selectedDatasetId"
        >
          确定选择
        </el-button>
      </template>
    </el-dialog>
    
    <!-- 任务详情对话框 -->
    <el-dialog 
      v-model="showTaskDialog" 
      :title="`训练详情 - ${selectedTask?.name}`"
      width="800px"
    >
      <div v-if="selectedTask" class="task-detail">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="任务ID">{{ selectedTask.id }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ getTaskStatusText(selectedTask.status) }}</el-descriptions-item>
          <el-descriptions-item label="进度">{{ selectedTask.progress }}%</el-descriptions-item>
          <el-descriptions-item label="开始时间">{{ formatDate(selectedTask.startTime) }}</el-descriptions-item>
        </el-descriptions>
        
        <div class="training-log" style="margin-top: 20px;">
          <h4>训练日志</h4>
          <el-scrollbar height="200px">
            <div class="log-content">
              <div v-for="(log, index) in selectedTask.logs" :key="index" class="log-line">
                {{ log }}
              </div>
            </div>
          </el-scrollbar>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute } from 'vue-router'
import { startTraining as apiStartTraining, getTasks, getModels, getDatasets, stopTask as apiStopTask } from '../utils/api'

import { useTaskMonitor } from '../composables/useTaskMonitor'
import ResourceStatus from '../components/training/ResourceStatus.vue'
const { watchTask } = useTaskMonitor()
import { useAccess } from '../composables/useAccess'
const { canSubmit } = useAccess()
const route = useRoute()

// 响应式数据
const isTraining = ref(false)
const loadingTasks = ref(false)
const showDatasetDialog = ref(false)
const showTaskDialog = ref(false)
const selectedTask = ref(null)
const selectedDatasetId = ref('')
const selectedDatasetInfo = ref(null)
const annotationClasses = ref([])

// 训练配置
const trainingConfig = reactive({
  datasetPath: '',
  modelName: 'yolov8n.pt',
  epochs: 100,
  batchSize: 16,
  imgSize: 640,
  learningRate: 0.01,
  device: 'auto',
  projectName: '',
  classNames: []
})

// 可用模型
const availableModels = ref([])

// 预设训练参数
const trainingPresets = {
  // ===== 特定场景优化 =====
  qr_optimized: {
    name: '二维码优化',
    description: '专门针对二维码/条码识别优化的参数',
    params: {
      learningRate: 0.0005,
      batchSize: 2,
      epochs: 50,
      imgSize: 640,
      device: 'cpu'
    },
    tips: '基于成功模型验证的参数，适合二维码、条码等小目标检测'
  },
  portrait: {
    name: '人像检测',
    description: '人脸、人体、人员计数等场景',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 120,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合人脸识别、人体姿态、人员统计等应用\n• 标准学习率确保特征学习\n• 中等批次平衡训练效果\n• 充足轮数学习人体特征\n• 建议数据集：200+张包含不同角度、光照的人像'
  },
  vehicle: {
    name: '车辆检测',
    description: '汽车、车牌、交通监控场景',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 150,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合车辆识别、车牌检测、交通流量统计\n• 适中参数应对多种车型\n• 较多轮数学习细节特征\n• 建议配合夜间、雨天等多场景数据'
  },
  defect_detection: {
    name: '缺陷检测',
    description: '工业质检、表面瑕疵检测',
    params: {
      learningRate: 0.001,
      batchSize: 8,
      epochs: 200,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合工业产品缺陷、表面划痕、裂纹检测\n• 低学习率捕捉细微特征\n• 较小批次关注细节\n• 大量轮数充分学习\n• 要求：高质量标注 + 充足样本'
  },
  text_detection: {
    name: '文字检测',
    description: '文本识别、OCR前处理',
    params: {
      learningRate: 0.005,
      batchSize: 8,
      epochs: 100,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合场景文字、标识牌、文档文字检测\n• 中等学习率平衡速度与精度\n• 适中批次处理变化文字\n• 建议包含多种字体、角度样本'
  },
  safety_helmet: {
    name: '安全帽检测',
    description: '施工安全监控、工装检测',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 100,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合施工现场安全监控、工人是否佩戴安全帽/工装检测\n• 标准参数快速收敛\n• 建议包含佩戴/未佩戴两类样本\n• 推荐多角度、不同距离的现场图片'
  },
  mask_detection: {
    name: '口罩检测',
    description: '疫情防控、卫生监督',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 80,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合口罩佩戴检测、公共场所卫生监督\n• 快速训练满足实时监控需求\n• 建议包含正确佩戴、错误佩戴、未佩戴三类\n• 推荐人脸正面、侧面等多角度样本'
  },
  animal_detection: {
    name: '动物检测',
    description: '野生动物监测、宠物识别',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 120,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合野生动物保护、宠物识别、动物行为分析\n• 充足轮数学习动物特征\n• 建议包含不同姿态、环境的样本\n• 推荐配合红外相机、夜视设备数据'
  },
  waste_classification: {
    name: '垃圾分类',
    description: '智能分拣、环保监督',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 150,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合垃圾自动分类、智能回收站、环保监督\n• 较多轮数处理复杂类别\n• 建议每个垃圾类别100+张样本\n• 推荐包含不同光照、背景的图片'
  },
  crop_detection: {
    name: '农作物检测',
    description: '智慧农业、病虫害识别',
    params: {
      learningRate: 0.005,
      batchSize: 8,
      epochs: 150,
      imgSize: 640,
      device: 'auto'
    },
    tips: '适合作物生长监测、病虫害识别、产量预估\n• 中等学习率适应农业场景\n• 较小批次关注细节特征\n• 建议包含不同生长阶段、病害类型的样本'
  },
  
  // ===== 按数据集大小 =====
  small_dataset: {
    name: '小数据集',
    description: '适合训练数据较少的场景（<100张）',
    params: {
      learningRate: 0.001,
      batchSize: 4,
      epochs: 100,
      device: 'cpu'
    },
    tips: '适合少于100张图片的小数据集训练\n• 增加训练轮数避免欠拟合\n• 较小批次防止过拟合\n• 建议配合数据增强使用'
  },
  general: {
    name: '通用检测',
    description: '通用目标检测的标准参数',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 100,
      device: 'auto'
    },
    tips: '适合大多数目标检测任务的标准配置\n• 适用于100-1000张图片\n• 平衡训练速度与精度'
  },
  large_dataset: {
    name: '大数据集',
    description: '适合1000+图片的大规模训练',
    params: {
      learningRate: 0.01,
      batchSize: 32,
      epochs: 150,
      imgSize: 640,
      device: 'auto'
    },
    tips: '大规模数据集训练配置\n• 大批次充分利用数据\n• 充足轮数确保收敛\n• 强烈建议使用GPU\n• 训练时间：2-6小时'
  },
  
  // ===== 特殊训练策略 =====
  fine_tune: {
    name: '微调模式',
    description: '在预训练模型基础上进行微调',
    params: {
      learningRate: 0.0001,
      batchSize: 8,
      epochs: 30,
      device: 'auto'
    },
    tips: '适合在已有模型基础上进行微调训练\n• 极小学习率保护预训练权重\n• 较少轮数防止过拟合\n• 推荐用于相似场景的迁移学习'
  },
  high_precision: {
    name: '高精度模式',
    description: '追求最高精度，训练时间较长',
    params: {
      learningRate: 0.01,
      batchSize: 16,
      epochs: 300,
      imgSize: 640,
      device: 'auto'
    },
    tips: '追求最佳精度的训练配置\n• 大量训练轮数充分学习\n• 适合生产环境部署\n• 建议使用GPU加速\n• 训练时间：1-3小时（取决于数据集大小）'
  },
  fast_training: {
    name: '快速训练',
    description: '快速验证模型效果',
    params: {
      learningRate: 0.01,
      batchSize: 32,
      epochs: 50,
      imgSize: 416,
      device: 'auto'
    },
    tips: '快速训练验证模型可行性\n• 较小图片尺寸加速训练\n• 大批次提高训练效率\n• 适合原型开发和快速迭代\n• 训练时间：10-30分钟'
  },
  overfit_prevention: {
    name: '防过拟合',
    description: '数据量少但质量高的场景',
    params: {
      learningRate: 0.0005,
      batchSize: 4,
      epochs: 80,
      device: 'cpu'
    },
    tips: '防止小数据集过拟合的策略\n• 低学习率缓慢学习\n• 小批次增加泛化能力\n• 建议启用数据增强\n• 定期验证防止过拟合'
  }
}

// 数据集列表
const datasetList = ref([])
const isLoadingDatasets = ref(false)

// 活跃任务
const activeTasks = ref([])

// 计算属性
const canStartTraining = computed(() => {
  return canSubmit.value && trainingConfig.datasetPath &&
         trainingConfig.projectName && 
         !isTraining.value
  // 移除类别数量检查，允许使用数据集已有配置
})

// 方法
const selectDataset = () => {
  showDatasetDialog.value = true
}

const selectDatasetRow = (row) => {
  selectedDatasetId.value = row.id
  selectedDatasetInfo.value = row
}

const getRowClassName = ({ row }) => {
  return selectedDatasetId.value === row.id ? 'selected-row' : ''
}

const confirmDatasetSelection = () => {
  const selectedDataset = datasetList.value.find(d => d.id === selectedDatasetId.value)
  if (selectedDataset) {
    trainingConfig.datasetPath = selectedDataset.path
    showDatasetDialog.value = false
    ElMessage.success(`已选择数据集: ${selectedDataset.name}`)
  }
}

const startTraining = async () => {
  if (!canStartTraining.value) {
    ElMessage.warning('请完善训练配置')
    return
  }
  
  isTraining.value = true
  
  try {
    const config = {
      model_name: trainingConfig.modelName,
      epochs: trainingConfig.epochs,
      batch_size: trainingConfig.batchSize,
      img_size: trainingConfig.imgSize,
      device: trainingConfig.device,
      learning_rate: trainingConfig.learningRate,
      class_names: trainingConfig.classNames,
      project_name: trainingConfig.projectName
    }
    
    const result = await apiStartTraining(selectedDatasetId.value, config)
    
    ElMessage.success('训练任务已启动')
    
    // 添加到任务列表
    const newTask = {
      id: result.task_id,
      name: trainingConfig.projectName,
      status: 'running',
      progress: 0,
      message: '训练准备中...',
      startTime: new Date(),
      logs: ['训练任务已启动...']
    }
    
    activeTasks.value.unshift(newTask)
    
    // 开始监控任务进度
    monitorTask(result.task_id)
    
  } catch (error) {
    ElMessage.error('启动训练失败')
  } finally {
    isTraining.value = false
  }
}

const monitorTask = (taskId) => watchTask(taskId, (status) => {
  const task = activeTasks.value.find(t => t.id === taskId)
  if (!task) return
  const previous = task.status
  Object.assign(task, { status: status.status, progress: status.progress, message: status.message })
  if (task.logs.at(-1) !== status.message) task.logs.push(status.message)
  if (status.status === 'completed' && previous !== 'completed') {
    ElMessage.success(`训练完成：${task.name}`)
    window.dispatchEvent(new CustomEvent('modelTrainingCompleted', { detail: { taskId } }))
  }
})

const resetConfig = () => {
  Object.assign(trainingConfig, {
    datasetPath: '',
    modelName: 'yolov8n.pt',
    epochs: 100,
    batchSize: 16,
    imgSize: 640,
    learningRate: 0.01,
    device: 'auto',
    projectName: '',
    classNames: []  // 不设置默认类别
  })
}

const refreshTasks = async () => {
  loadingTasks.value = true
  try {
    const response = await getTasks()
    activeTasks.value = response.tasks.filter(t => t.kind === 'training').map(t => ({
      ...t, id: t.task_id, name: t.config?.training?.project_name || t.task_id,
      startTime: new Date(t.created_at), logs: [t.message || '']
    }))
    activeTasks.value.filter(t => ['pending', 'running', 'cancelling'].includes(t.status)).forEach(t => monitorTask(t.id))
  } catch (error) {
    ElMessage.error('刷新任务列表失败')
  } finally {
    loadingTasks.value = false
  }
}

const viewTaskDetail = (task) => {
  selectedTask.value = task
  showTaskDialog.value = true
}

const stopTask = async (task) => {
  try {
    await ElMessageBox.confirm('确定要停止这个训练任务吗？', '停止确认')
    
    const status = await apiStopTask(task.id)
    task.status = status.status
    task.message = status.message
    task.logs.push(`[${new Date().toLocaleTimeString()}] 训练任务已停止`)
    
    ElMessage.success('训练任务已停止')
  } catch (error) {
    // 用户取消
  }
}

const loadPreset = () => {
  // TODO: 实现预设配置加载
  ElMessage.info('预设配置功能开发中...')
}

const getTaskTagType = (status) => {
  const typeMap = {
    'pending': 'info',
    'cancelling': 'warning',
    'running': 'warning',
    'completed': 'success',
    'failed': 'danger',
    'cancelled': 'info'
  }
  return typeMap[status] || 'info'
}

const getTaskStatusText = (status) => {
  const textMap = {
    'pending': '等待中',
    'cancelling': '正在取消',
    'running': '运行中',
    'completed': '已完成',
    'failed': '失败',
    'cancelled': '已取消'
  }
  return textMap[status] || status
}

const getProgressStatus = (taskStatus) => {
  if (taskStatus === 'failed') return 'exception'
  if (taskStatus === 'completed') return 'success'
  return undefined
}

const formatFileSize = (bytes) => {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
}

const formatDate = (date) => {
  return new Date(date).toLocaleString('zh-CN')
}

// 应用预设参数
const applyPreset = (presetKey) => {
  const preset = trainingPresets[presetKey]
  if (!preset) return
  
  // 应用预设参数
  Object.assign(trainingConfig, preset.params)
  
  // 显示提示信息
  ElMessage.success(`已应用"${preset.name}"预设参数`)
  
  // 显示详细说明
  ElMessageBox.alert(
    `${preset.tips}
    
应用的参数:
• 学习率: ${preset.params.learningRate}
• 批次大小: ${preset.params.batchSize}  
• 训练轮数: ${preset.params.epochs}
• 设备: ${preset.params.device}`,
    preset.name,
    {
      confirmButtonText: '确定',
      type: 'info'
    }
  )
}

const loadDatasetList = async (forceRefresh = false) => {
  try {
    isLoadingDatasets.value = true
    
    // 添加时间戳防止缓存
    const timestamp = forceRefresh ? `?t=${Date.now()}` : ''
    const response = await getDatasets(timestamp)
    datasetList.value = response.datasets || []
    
    console.log('数据集列表加载成功:', datasetList.value)
    
    // 强制触发响应式更新
    datasetList.value = [...datasetList.value]
    
    if (forceRefresh) {
      // ElMessage.success(`已刷新数据集列表，共${datasetList.value.length}个数据集`)
    }
    
    return datasetList.value
  } catch (error) {
    console.error('加载数据集列表失败:', error)
    ElMessage.error('加载数据集列表失败')
    return []
  } finally {
    isLoadingDatasets.value = false
  }
}

// 处理路由参数中的数据集选择
const handleDatasetFromRoute = () => {
  if (route.query.datasetId) {
    const dataset = datasetList.value.find(d => d.id === route.query.datasetId)
    if (dataset) {
      trainingConfig.datasetPath = dataset.path
      trainingConfig.projectName = `${dataset.name}_training`
      selectedDatasetId.value = dataset.id
      selectedDatasetInfo.value = dataset
      ElMessage.success(`已自动选择数据集: ${dataset.name}`)
    }
  }
}

// 生命周期
onMounted(() => {
  refreshTasks()
  // 强制刷新数据集列表
  loadDatasetList(true).then(() => {
    // 数据集加载完成后处理路由参数
    handleDatasetFromRoute()
  })
  
  // 加载可用模型
  getModels().then(response => {
    if (response && response.models) {
      // 显示预训练模型和上传的自定义模型
      availableModels.value = response.models
        .filter(m => m.type === 'pretrained' || m.type === 'uploaded')
        .map(m => ({
          name: m.name,
          size: formatFileSize(m.size),
          type: m.type
        }));
    }
  }).catch(error => {
    ElMessage.error('加载模型列表失败')
    console.error('Failed to load models:', error)
  })

  // 加载标注类别
  const savedClasses = localStorage.getItem('annotationClasses')
  if (savedClasses) {
    try {
      const parsedClasses = JSON.parse(savedClasses)
      if (Array.isArray(parsedClasses) && parsedClasses.length > 0) {
        annotationClasses.value = parsedClasses
        // 不自动选择类别，让用户手动选择
        // trainingConfig.classNames = [...parsedClasses]
      }
    } catch (e) {
      console.error('Failed to parse annotation classes from localStorage', e)
    }
  }
  

})
</script>

<style scoped>
.training-page {
  padding: 20px;
  min-height: 100vh;
  background: #f5f7fa;
}

.page-header {
  text-align: center;
  margin-bottom: 30px;
}

/* 训练效果优化建议卡片 */
.tips-card {
  margin-top: 20px;
}

.optimization-tips h4 {
  color: #303133;
  font-size: 16px;
  font-weight: 600;
  margin-bottom: 16px;
  padding-bottom: 8px;
  border-bottom: 2px solid #409eff;
}

.preset-section {
  margin-bottom: 24px;
}

.preset-section h5 {
  color: #606266;
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 12px;
  padding-left: 8px;
  border-left: 3px solid #409eff;
}

.preset-item {
  background: #f8f9fa;
  padding: 12px 16px;
  border-radius: 6px;
  margin-bottom: 12px;
  border-left: 3px solid #e4e7ed;
  transition: all 0.3s;
}

.preset-item:hover {
  border-left-color: #409eff;
  box-shadow: 0 2px 8px rgba(64, 158, 255, 0.1);
}

.preset-item strong {
  display: block;
  color: #409eff;
  font-size: 14px;
  margin-bottom: 6px;
}

.preset-item p {
  color: #606266;
  font-size: 13px;
  line-height: 1.6;
  margin: 4px 0;
}

.key-tips {
  background: #fff9e6;
  padding: 16px;
  border-radius: 6px;
  border: 1px solid #ffd666;
}

.key-tips h4 {
  color: #faad14;
  border-bottom-color: #ffd666;
}

.key-tips ul {
  margin: 12px 0 0 0;
  padding-left: 20px;
}

.key-tips li {
  color: #606266;
  font-size: 13px;
  line-height: 1.8;
  margin-bottom: 8px;
}

.key-tips li strong {
  color: #faad14;
}

.page-header h1 {
  color: #303133;
  margin-bottom: 10px;
}

.page-header p {
  color: #606266;
  font-size: 16px;
}

.page-content {
  max-width: 1400px;
  margin: 0 auto;
}

.config-card,
.status-card,
.resource-card {
  margin-bottom: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.training-form {
  padding: 10px 0;
}

.training-tasks {
  max-height: 400px;
  overflow-y: auto;
}

.task-item {
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  padding: 15px;
  margin-bottom: 10px;
  background: white;
}

.task-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}

.task-name {
  font-weight: bold;
  color: #303133;
}

.task-progress {
  margin: 10px 0;
}

.task-info {
  margin: 10px 0;
  color: #606266;
}

.task-actions {
  text-align: right;
}

.resource-card {
  margin-top: 20px;
}

.resource-item {
  margin-bottom: 15px;
}

.resource-label {
  margin-bottom: 8px;
  color: #606266;
  font-size: 14px;
}

.empty-tasks {
  text-align: center;
  padding: 20px;
}

.task-detail {
  padding: 10px 0;
}

.training-log h4 {
  margin-bottom: 10px;
  color: #303133;
}

.log-content {
  background: #f5f7fa;
  padding: 10px;
  border-radius: 4px;
  font-family: monospace;
  font-size: 12px;
}

.log-line {
  margin-bottom: 5px;
  color: #606266;
}

/* 数据集选择样式 */
.dataset-name {
  display: flex;
  align-items: center;
}

.selected-info {
  margin-top: 15px;
  padding: 12px;
  background: #f0f9ff;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
}

.selected-info h4 {
  margin: 0 0 8px 0;
  color: #1f2937;
  font-size: 14px;
}

.selected-info p {
  margin: 0;
  color: #6b7280;
  font-size: 13px;
}

/* 表格行选中样式 */
:deep(.selected-row) {
  background-color: #ecf5ff !important;
}

:deep(.selected-row:hover) {
  background-color: #d4edda !important;
}

:deep(.el-table__row) {
  cursor: pointer;
}

:deep(.el-table__row:hover) {
  background-color: #f5f7fa;
}

/* 数量显示样式 - 已简化，只保留标签 */

/* 参数输入组样式 */
.param-input-group {
  display: flex;
  align-items: center;
  gap: 8px;
}

@media (max-width: 768px) {
  .training-page {
    padding: 10px;
  }
  
  .training-form .el-col {
    margin-bottom: 10px;
  }
}
</style>
