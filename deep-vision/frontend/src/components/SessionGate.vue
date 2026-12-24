<template>
  <LoginPage v-if="loading || !user" v-model:username="username" v-model:password="password"
    :checking="loading" :submitting="submitting" :error="error" @submit="login" />
  <template v-else>
    <div class="account">
      <span>{{ user.username }} · {{ roles[user.role] }}</span>
      <el-button v-if="user.role === 'admin'" size="small" @click="openAdmin">用户与审计</el-button>
      <el-button size="small" @click="logout">退出登录</el-button>
    </div>
    <slot />
    <el-dialog v-model="adminOpen" title="用户与审计" width="min(900px, 95vw)">
      <p>当前为团队共享工作区。只读用户可查看资源，操作员可提交任务，管理员可上传模型及删除资源。</p>
      <el-form inline @submit.prevent="createUser">
        <el-form-item label="用户名"><el-input v-model="newUser.username" /></el-form-item>
        <el-form-item label="密码"><el-input v-model="newUser.password" type="password" placeholder="至少12位" /></el-form-item>
        <el-form-item label="角色"><el-select v-model="newUser.role" style="width: 120px"><el-option v-for="(label, role) in roles" :key="role" :label="label" :value="role" /></el-select></el-form-item>
        <el-button native-type="submit" :loading="submitting">创建用户</el-button>
      </el-form>
      <el-table :data="audit" max-height="350">
        <el-table-column prop="timestamp" label="时间" width="220" />
        <el-table-column prop="actor" label="用户" />
        <el-table-column prop="action" label="操作" />
        <el-table-column prop="resource" label="资源" />
        <el-table-column prop="status" label="状态" width="70" />
      </el-table>
    </el-dialog>
  </template>
</template>

<script setup>
import { ref, reactive, onMounted, onUnmounted, provide } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../utils/api'
import LoginPage from './auth/LoginPage.vue'
const user = ref(null)
provide('currentUser', user)
const loading = ref(true)
const submitting = ref(false)
const username = ref('admin')
const password = ref('')
const error = ref('')
const adminOpen = ref(false)
const audit = ref([])
const roles = { admin: '管理员', operator: '操作员', reader: '只读用户' }
const newUser = reactive({ username: '', password: '', role: 'reader' })
const expire = () => { user.value = null; adminOpen.value = false }
const login = async (rememberAccount = false) => {
  if (submitting.value) return
  submitting.value = true
  error.value = ''
  try {
    username.value = username.value.trim()
    user.value = await api.post('/auth/login', { username: username.value, password: password.value })
    password.value = ''
    try {
      if (rememberAccount) localStorage.setItem('deep-vision:remembered-account', username.value)
      else localStorage.removeItem('deep-vision:remembered-account')
    } catch { /* Storage is optional; do not turn a successful login into an error. */ }
  } catch (e) {
    error.value = e.response?.data?.detail || (e.response ? '登录失败，请稍后重试' : '无法连接服务，请检查网络后重试')
  } finally { submitting.value = false }
}
const logout = async () => { await api.post('/auth/logout'); expire() }
const openAdmin = async () => { audit.value = await api.get('/auth/audit'); adminOpen.value = true }
const createUser = async () => {
  submitting.value = true
  try { await api.post('/auth/users', newUser); newUser.password = ''; ElMessage.success('用户已创建'); await openAdmin() }
  finally { submitting.value = false }
}
onMounted(async () => {
  window.addEventListener('session-expired', expire)
  try { user.value = await api.get('/auth/me') } catch { /* Login form handles expiry. */ }
  finally { loading.value = false }
})
onUnmounted(() => window.removeEventListener('session-expired', expire))
</script>

<style scoped>
.account { display: flex; align-items: center; justify-content: flex-end; gap: 12px; padding: 8px 20px; background: #fff; border-bottom: 1px solid #eee; }
</style>
