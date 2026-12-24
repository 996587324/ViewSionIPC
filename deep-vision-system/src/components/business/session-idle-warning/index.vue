<template><span v-if="false" /></template>
<script setup lang="ts">
  // 定期核对服务器会话，停用账号或撤销权限后不继续显示旧授权。
  import { ensureVisionSession } from '@/api/vision-session'
  import { useUserStore } from '@/store/modules/user'
  const user = useUserStore()
  async function check() {
    if (!user.isLogin || document.hidden) return
    try {
      await ensureVisionSession(true)
    } catch {
      /* 网络失败由下一次核对恢复。 */
    }
  }
  const timer = window.setInterval(() => void check(), 60_000)
  window.addEventListener('focus', check)
  onBeforeUnmount(() => {
    window.clearInterval(timer)
    window.removeEventListener('focus', check)
  })
</script>
