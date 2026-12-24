<template>
  <el-button @click="open">工艺 MCP 接入</el-button>
  <el-dialog
    v-model="visible"
    title="当前系统的工艺 MCP 接入"
    width="min(760px, 94vw)"
    append-to-body
    @closed="connection = ''"
  >
    <p
      >使用 Streamable
      HTTP，操作和资源范围跟随本人在当前系统的角色授权。凭证过期或退出登录后需重新获取。</p
    >
    <p v-if="expires">本次凭证有效至 {{ expires }}</p>
    <el-input :model-value="connection" type="textarea" readonly :rows="12" />
  </el-dialog>
</template>
<script setup lang="ts">
  import { ref } from 'vue'
  import { ElMessage } from 'element-plus'
  import { applicationRequest } from '@/utils/system-applications/client'
  import { getApiUrl } from '@/utils/runtime-config'
  const visible = ref(false)
  const connection = ref('')
  const expires = ref('')
  async function open() {
    try {
      const result = await applicationRequest<{
        token: string
        endpoint: string
        expiresAtUtc: string
      }>('/api/system-applications/process-mcp-token', {})
      connection.value = JSON.stringify(
        {
          mcpServers: {
            'process-board': {
              type: 'streamableHttp',
              url: new URL(getApiUrl(result.endpoint), window.location.origin).href,
              headers: { Authorization: `Bearer ${result.token}` }
            }
          }
        },
        null,
        2
      )
      expires.value = new Date(result.expiresAtUtc).toLocaleString()
      visible.value = true
    } catch (e) {
      ElMessage.error((e as Error).message)
    }
  }
</script>
