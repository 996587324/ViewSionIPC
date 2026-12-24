<template>
  <AppLayout>
    <ArtPageContent v-if="ready" />
    <ElCard v-else class="m-5" shadow="never">
      <template v-if="error">
        <ElAlert :title="error" type="error" :closable="false" />
        <ElButton class="mt-4" @click="connect">重试</ElButton>
      </template>
      <ElSkeleton v-else :rows="3" animated />
    </ElCard>
  </AppLayout>
</template>

<script setup lang="ts">
  import { onMounted, onUnmounted, ref } from 'vue'
  import AppLayout from '@/views/index/index.vue'
  import { ensureVisionSession } from '@/api/vision-session'

  const ready = ref(false)
  const error = ref('')
  let timer: ReturnType<typeof setInterval> | undefined

  async function connect() {
    error.value = ''
    try {
      await ensureVisionSession()
      ready.value = true
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '无法连接视觉服务'
    }
  }

  function renew() {
    if (ready.value) void ensureVisionSession().catch(() => undefined)
  }

  onMounted(() => {
    void connect()
    timer = setInterval(renew, 30_000)
    window.addEventListener('focus', renew)
  })

  onUnmounted(() => {
    clearInterval(timer)
    window.removeEventListener('focus', renew)
  })
</script>
