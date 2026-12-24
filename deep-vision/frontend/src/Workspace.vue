<template>
  <div id="app">
    <!-- 顶部导航栏 -->
    <el-header class="header">
      <div class="nav-container">
        <div class="logo">
          <el-icon><Camera /></el-icon>
          <span>视觉训练平台</span>
        </div>
        
        <el-menu 
          mode="horizontal" 
          :default-active="activeMenu"
          class="nav-menu"
          @select="handleMenuSelect"
        >
          <el-menu-item index="/">
            <el-icon><House /></el-icon>
            <span>首页</span>
          </el-menu-item>
          <el-menu-item index="/annotation">
            <el-icon><Edit /></el-icon>
            <span>数据标注</span>
          </el-menu-item>
          <el-menu-item index="/dataset">
            <el-icon><Folder /></el-icon>
            <span>数据集管理</span>
          </el-menu-item>
          <el-menu-item index="/training">
            <el-icon><Setting /></el-icon>
            <span>模型训练</span>
          </el-menu-item>
          <el-menu-item index="/models">
            <el-icon><Box /></el-icon>
            <span>模型中心</span>
          </el-menu-item>
          <el-menu-item index="/inference">
            <el-icon><View /></el-icon>
            <span>模型推理</span>
          </el-menu-item>
          <el-menu-item index="/workcells">
            <el-icon><Monitor /></el-icon>
            <span>工位联动</span>
          </el-menu-item>
        </el-menu>
        
        <div class="header-actions">
          <el-button @click="checkApiStatus" :loading="checking">
            <el-icon><Connection /></el-icon>
            {{ apiStatus }}
          </el-button>
        </div>
      </div>
    </el-header>
    
    <!-- 主内容区域 -->
    <el-main class="main-content">
      <router-view />
    </el-main>
    
    <!-- 底部状态栏 -->
    <el-footer class="footer">
      <div class="status-bar">
        <span>YOLO API状态: </span>
        <el-tag :type="apiConnected ? 'success' : 'danger'" size="small">
          {{ apiConnected ? '已连接' : '未连接' }}
        </el-tag>
        <span class="ml-4">版本: 1.0.0</span>
      </div>
    </el-footer>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { checkApiHealth } from './utils/api'

const router = useRouter()
const route = useRoute()

// 响应式数据
const apiConnected = ref(false)
const checking = ref(false)

// 计算属性
const activeMenu = computed(() => route.path)
const apiStatus = computed(() => 
  checking.value ? '检查中...' : (apiConnected.value ? '已连接' : '未连接')
)

// 方法
const handleMenuSelect = (index) => {
  router.push(index)
}

const checkApiStatus = async () => {
  checking.value = true
  try {
    const isConnected = await checkApiHealth()
    apiConnected.value = isConnected
    
    if (isConnected) {
      // ElMessage.success('API连接正常')
    } else {
      ElMessage.warning('API连接失败，请检查后端服务')
    }
  } catch (error) {
    console.error('API状态检查失败:', error)
    apiConnected.value = false
    ElMessage.error('API连接检查失败')
  } finally {
    checking.value = false
  }
}

let healthTimer
// 生命周期
onMounted(() => {
  checkApiStatus()
  
  // 定期检查API状态
  healthTimer = setInterval(checkApiStatus, 30000) // 每30秒检查一次
})
onUnmounted(() => clearInterval(healthTimer))
</script>

<style scoped>
#app {
  height: 100vh;
  display: flex;
  flex-direction: column;
}

.header {
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  padding: 0;
  height: 60px;
  line-height: 60px;
}

.nav-container {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 100%;
  max-width: 1400px;
  margin: 0 auto;
  padding: 0 20px;
}

.logo {
  display: flex;
  align-items: center;
  font-size: 18px;
  font-weight: bold;
  color: #409eff;
}

.logo .el-icon {
  margin-right: 8px;
  font-size: 24px;
}

.nav-menu {
  flex: 1;
  border-bottom: none;
  margin: 0 40px;
}

.nav-menu .el-menu-item {
  height: 60px;
  line-height: 60px;
}

.header-actions {
  display: flex;
  align-items: center;
}

.main-content {
  flex: 1;
  padding: 0;
  overflow-y: auto;
}

.footer {
  background: #f5f7fa;
  border-top: 1px solid #e4e7ed;
  padding: 0 20px;
  height: 40px;
  line-height: 40px;
}

.status-bar {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  color: #909399;
}

.ml-4 {
  margin-left: 16px;
}
</style>
