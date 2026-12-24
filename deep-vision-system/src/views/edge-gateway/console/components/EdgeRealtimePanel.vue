<template>
  <div class="edge-realtime-panel">
    <EdgeRealtimeTestForm ref="testForm" @sent="handleSent" />
    <el-radio-group v-model="view"
      ><el-radio-button value="latest">最新快照</el-radio-button
      ><el-radio-button value="history">每日接收记录</el-radio-button></el-radio-group
    >
    <EdgeRealtimeReceiveHistoryPanel v-if="view === 'history'" :active="active" />
    <EdgeRealtimeSnapshotTable
      v-show="view === 'latest'"
      ref="snapshotTable"
      :active="active"
      @show-json="emit('show-json', $event)"
    />
  </div>
</template>

<script setup lang="ts">
  import EdgeRealtimeReceiveHistoryPanel from './realtime/EdgeRealtimeReceiveHistoryPanel.vue'
  const view = ref('latest')
  import { ref } from 'vue'
  import type { JsonDialogPayload, RefreshablePanel } from './shared'
  import EdgeRealtimeSnapshotTable from './realtime/EdgeRealtimeSnapshotTable.vue'
  import EdgeRealtimeTestForm from './realtime/EdgeRealtimeTestForm.vue'

  defineProps<{ active: boolean }>()

  const emit = defineEmits<{
    'show-json': [payload: JsonDialogPayload]
  }>()

  const testForm = ref<RefreshablePanel>()
  const snapshotTable = ref<RefreshablePanel>()

  const handleSent = async () => {
    await snapshotTable.value?.refresh()
  }

  const refresh = async () => {
    await Promise.all([testForm.value?.refresh(), snapshotTable.value?.refresh()])
  }

  defineExpose({ refresh })
</script>

<style scoped lang="scss">
  .edge-realtime-panel {
    display: flex;
    flex-direction: column;
    gap: 24px;
  }
</style>
