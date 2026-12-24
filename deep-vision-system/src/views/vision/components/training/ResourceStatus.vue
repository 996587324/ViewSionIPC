<template>
  <el-card>
    <template #header>系统资源</template>
    <p v-if="!metrics">资源数据暂不可用</p>
    <template v-else>
      <p>CPU：{{ metrics.cpu_percent?.toFixed(1) }}%</p>
      <p>内存：{{ metrics.memory_percent?.toFixed(1) }}%</p>
      <p>推理缓存：{{ metrics.cached_models }}；活动视频流：{{ metrics.video_sessions }}</p>
      <p>GPU：{{ metrics.gpu || '暂不可用' }}</p>
    </template>
  </el-card>
</template>
<script setup>
  import { ref, onMounted, onUnmounted } from 'vue'
  import api from '../../utils/api'
  const metrics = ref(null)
  let timer
  let disposed = false
  const refresh = async () => {
    try {
      const result = await api.get('/metrics')
      if (!disposed) metrics.value = result
    } catch {
      if (!disposed) metrics.value = null
    }
    if (!disposed) timer = setTimeout(refresh, 5000)
  }
  onMounted(refresh)
  onUnmounted(() => {
    disposed = true
    clearTimeout(timer)
  })
</script>
