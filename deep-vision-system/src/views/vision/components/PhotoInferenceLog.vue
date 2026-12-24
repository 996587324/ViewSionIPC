<template>
  <ElButton plain :size="size" :type="storageError ? 'warning' : ''" @click="openLog"
    >推理日志</ElButton
  >
  <ElDialog v-model="visible" title="本地推理日志" width="min(720px, 94vw)" append-to-body>
    <ElAlert
      v-if="storageError || loadError"
      :title="loadError || storageError"
      type="warning"
      show-icon
      :closable="false"
    />
    <div v-loading="loading" class="inference-log">
      <ElEmpty
        v-if="!entries.length && !loading"
        :description="loadError || '暂无推理记录'"
        :image-size="72"
      />
      <ElCollapse v-else-if="entries.length" v-model="expanded" accordion>
        <ElCollapseItem v-for="entry in entries" :key="entry.id" :name="entry.id">
          <template #title>
            <div class="log-heading">
              <div class="log-summary">
                <strong>{{ formatTime(entry.at) }}</strong>
                <span>{{ entry.source === 'continuous' ? '连续识别' : '拍照检测' }}</span>
                <span v-if="entry.result">{{ entry.result.detections?.length || 0 }} 个目标</span>
              </div>
              <ElTag :type="status(entry).type">{{ status(entry).label }}</ElTag>
            </div>
          </template>
          <template v-if="expanded === entry.id">
            <p>{{ entry.result?.model?.name || entry.modelName || entry.modelRef }}</p>
            <p v-if="entry.error">{{ entry.error }}</p>
            <template v-else-if="entry.result">
              <p>推理耗时 {{ entry.result.duration_ms }} ms</p>
              <ul v-if="entry.result.detections?.length" class="log-detections">
                <li v-for="(item, index) in entry.result.detections" :key="index">
                  <strong>{{ item.label }}</strong>
                  <span>{{ (item.confidence * 100).toFixed(1) }}%</span>
                  <span v-if="item.text?.text">线号 {{ item.text.text }}</span>
                </li>
              </ul>
              <RecipeDetectionResult :result="entry.result" read-only />
            </template>
          </template>
        </ElCollapseItem>
      </ElCollapse>
      <ElButton v-if="next !== null" class="log-more" :loading="loading" @click="loadLogs"
        >加载更早记录</ElButton
      >
    </div>
  </ElDialog>
</template>

<script setup>
  import { ref } from 'vue'
  import RecipeDetectionResult from './RecipeDetectionResult.vue'

  const props = defineProps({
    listLogs: { type: Function, required: true },
    storageError: String,
    size: String
  })
  const visible = ref(false)
  const loading = ref(false)
  const loadError = ref('')
  const entries = ref([])
  const next = ref(null)
  const expanded = ref('')
  const formatTime = (value) => new Date(value).toLocaleString()
  const statuses = {
    OK: { type: 'success', label: 'OK' },
    NG: { type: 'danger', label: 'NG' },
    REVIEW: { type: 'warning', label: '待复核' }
  }
  function status(entry) {
    if (entry.error) return { type: 'danger', label: '推理失败' }
    return statuses[entry.result?.verdict] || { type: 'info', label: '仅识别' }
  }
  function openLog() {
    visible.value = true
    entries.value = []
    next.value = null
    expanded.value = ''
    void loadLogs()
  }
  async function loadLogs() {
    if (loading.value) return
    loading.value = true
    loadError.value = ''
    try {
      const page = await props.listLogs(next.value)
      entries.value.push(...page.entries)
      next.value = page.next
    } catch {
      loadError.value = '无法读取浏览器中的推理日志，请关闭后重试。'
    } finally {
      loading.value = false
    }
  }
</script>

<style scoped>
  .inference-log {
    max-height: min(62vh, 600px);
    min-height: 100px;
    overflow: auto;
  }
  .log-heading,
  .log-summary {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .log-heading {
    flex: 1;
    justify-content: space-between;
    min-width: 0;
    padding-right: 8px;
  }
  .log-summary {
    flex-wrap: wrap;
    line-height: 1.4;
  }
  .log-summary span {
    color: var(--el-text-color-secondary);
  }
  .log-detections {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    padding: 8px 0;
  }
  .log-detections li {
    list-style: none;
    display: flex;
    gap: 6px;
    padding: 2px 8px;
    border: 1px solid var(--el-border-color-light);
    border-radius: 6px;
  }
  .log-more {
    margin-top: 12px;
  }
</style>
