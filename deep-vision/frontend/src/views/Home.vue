<template>
  <div class="home">
    <!-- 欢迎横幅 -->
    <div class="welcome-banner">
      <div class="banner-content">
        <h1>视觉训练平台</h1>
        <p>一站式目标检测数据集制作、模型训练和推理平台</p>
        <div class="banner-actions">
          <el-button type="primary" size="large" @click="$router.push('/annotation')">
            <el-icon><Edit /></el-icon>
            开始标注
          </el-button>
          <el-button size="large" @click="$router.push('/training')">
            <el-icon><Setting /></el-icon>
            模型训练
          </el-button>
        </div>
      </div>
    </div>
    
    <!-- 功能卡片 -->
    <div class="feature-cards">
      <div class="container">
        <h2>主要功能</h2>
        <el-row :gutter="24">
          <el-col :xs="24" :sm="12" :md="6" v-for="feature in features" :key="feature.name">
            <el-card class="feature-card" @click="$router.push(feature.path)">
              <div class="feature-icon">
                <el-icon :size="40">
                  <component :is="feature.icon" />
                </el-icon>
              </div>
              <h3>{{ feature.name }}</h3>
              <p>{{ feature.description }}</p>
              <div class="feature-stats">
                <span>{{ feature.stats }}</span>
              </div>
            </el-card>
          </el-col>
        </el-row>
      </div>
    </div>
    
    <!-- 系统状态 -->
    <div class="system-status">
      <div class="container">
        <h2>系统状态</h2>
        <el-row :gutter="24">
          <el-col :xs="24" :sm="12" :md="8">
            <el-card>
              <div class="status-item">
                <div class="status-icon">
                  <el-icon :color="apiConnected ? '#67c23a' : '#f56c6c'">
                    <Connection />
                  </el-icon>
                </div>
                <div class="status-info">
                  <h4>API服务</h4>
                  <p>{{ apiConnected ? '正常运行' : '连接失败' }}</p>
                </div>
              </div>
            </el-card>
          </el-col>
          
          <el-col :xs="24" :sm="12" :md="8">
            <el-card>
              <div class="status-item">
                <div class="status-icon">
                  <el-icon color="#409eff">
                    <Files />
                  </el-icon>
                </div>
                <div class="status-info">
                  <h4>可用模型</h4>
                  <p>{{ modelCount }} 个</p>
                </div>
              </div>
            </el-card>
          </el-col>
          
          <el-col :xs="24" :sm="12" :md="8">
            <el-card>
              <div class="status-item">
                <div class="status-icon">
                  <el-icon color="#e6a23c">
                    <Timer />
                  </el-icon>
                </div>
                <div class="status-info">
                  <h4>运行任务</h4>
                  <p>{{ runningTasks }} 个</p>
                </div>
              </div>
            </el-card>
          </el-col>
        </el-row>
      </div>
    </div>
    
    <!-- 快速开始指南 -->
    <div class="quick-start">
      <div class="container">
        <h2>快速开始</h2>
        <el-steps :active="0" align-center>
          <el-step title="上传图片" description="选择需要标注的图片文件">
            <template #icon>
              <el-icon><Upload /></el-icon>
            </template>
          </el-step>
          <el-step title="绘制标注" description="在图片上绘制目标边界框">
            <template #icon>
              <el-icon><Edit /></el-icon>
            </template>
          </el-step>
          <el-step title="导出数据集" description="生成YOLO格式的训练数据">
            <template #icon>
              <el-icon><Download /></el-icon>
            </template>
          </el-step>
          <el-step title="训练模型" description="使用标注数据训练YOLO模型">
            <template #icon>
              <el-icon><Setting /></el-icon>
            </template>
          </el-step>
        </el-steps>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { getModels, getTasks, checkApiHealth } from '../utils/api'

// 响应式数据
const apiConnected = ref(false)
const modelCount = ref(0)
const runningTasks = ref(0)

// 功能卡片数据
const features = [
  {
    name: '数据标注',
    description: '直观的图形界面，支持边界框绘制和类别标记',
    icon: 'Edit',
    path: '/annotation',
    stats: '支持多种格式'
  },
  {
    name: '数据集管理',
    description: '统一管理标注数据，支持导入导出和格式转换',
    icon: 'Folder',
    path: '/dataset',
    stats: 'YOLO格式'
  },
  {
    name: '模型训练',
    description: '一键启动YOLO模型训练，实时监控训练进度',
    icon: 'Setting',
    path: '/training',
    stats: '支持自定义参数'
  },
  {
    name: '模型推理',
    description: '使用训练好的模型进行目标检测和结果可视化',
    icon: 'View',
    path: '/inference',
    stats: '实时检测'
  }
]

// 方法
const loadSystemStatus = async () => {
  try {
    // 检查API连接
    apiConnected.value = await checkApiHealth()
    
    if (apiConnected.value) {
      // 获取模型数量
      const modelsData = await getModels()
      modelCount.value = modelsData.total_models || 0
      
      // 获取运行任务数量
      const tasksData = await getTasks()
      runningTasks.value = tasksData.tasks?.filter(task => task.status === 'running').length || 0
    }
  } catch (error) {
    console.error('加载系统状态失败:', error)
  }
}

// 生命周期
onMounted(() => {
  loadSystemStatus()
})
</script>

<style scoped>
.home {
  min-height: 100%;
  background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
}

.welcome-banner {
  background: linear-gradient(135deg, #1e3c72 0%, #2a5298 50%, #3a7bd5 100%);
  color: white;
  padding: 100px 20px;
  text-align: center;
  position: relative;
  overflow: hidden;
}

.welcome-banner::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: radial-gradient(circle at 20% 50%, rgba(255, 255, 255, 0.1) 0%, transparent 50%),
              radial-gradient(circle at 80% 80%, rgba(255, 255, 255, 0.08) 0%, transparent 50%);
  pointer-events: none;
}

.banner-content {
  position: relative;
  z-index: 1;
}

.banner-content h1 {
  font-size: 3.5em;
  margin-bottom: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 15px;
  font-weight: 700;
  text-shadow: 0 2px 10px rgba(0, 0, 0, 0.2);
  letter-spacing: 2px;
}

.banner-content p {
  font-size: 1.3em;
  margin-bottom: 50px;
  opacity: 0.95;
  font-weight: 300;
}

.banner-actions {
  display: flex;
  gap: 20px;
  justify-content: center;
  flex-wrap: wrap;
}

.feature-cards {
  padding: 80px 20px;
  background: white;
}

.container {
  max-width: 1200px;
  margin: 0 auto;
}

.container h2 {
  text-align: center;
  margin-bottom: 40px;
  color: #303133;
  font-size: 2em;
}

.feature-card {
  text-align: center;
  cursor: pointer;
  transition: all 0.3s ease;
  height: 100%;
  margin-bottom: 20px;
}

.feature-card:hover {
  transform: translateY(-5px);
  box-shadow: 0 8px 25px rgba(0,0,0,0.1);
}

.feature-icon {
  color: #3a7bd5;
  margin-bottom: 20px;
  transition: transform 0.3s ease;
}

.feature-card:hover .feature-icon {
  transform: scale(1.1);
}

.feature-card h3 {
  color: #303133;
  margin-bottom: 15px;
}

.feature-card p {
  color: #606266;
  margin-bottom: 20px;
  line-height: 1.6;
}

.feature-stats {
  color: #909399;
  font-size: 0.9em;
}

.system-status {
  padding: 80px 20px;
  background: linear-gradient(to bottom, #f5f7fa 0%, #ffffff 100%);
}

.status-item {
  display: flex;
  align-items: center;
  gap: 15px;
  padding: 5px 0;
}

.status-icon {
  font-size: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.status-info h4 {
  margin: 0 0 8px 0;
  color: #303133;
}

.status-info p {
  margin: 0;
  color: #606266;
}

.quick-start {
  padding: 80px 20px;
  background: white;
}

.quick-start .el-steps {
  max-width: 800px;
  margin: 0 auto;
}

@media (max-width: 768px) {
  .banner-content h1 {
    font-size: 2em;
    flex-direction: column;
    gap: 10px;
  }
  
  .banner-actions {
    flex-direction: column;
    align-items: center;
  }
  
  .feature-cards,
  .system-status,
  .quick-start {
    padding: 40px 20px;
  }
}
</style>
