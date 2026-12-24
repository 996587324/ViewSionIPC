<template>
  <section class="report-panel" v-loading="busy">
    <div class="report-actions">
      <strong>训练分析 Agent</strong>
      <el-button @click="load">刷新</el-button>
      <el-button v-if="canTrain" type="primary" :disabled="running" @click="generate">{{
        reports.length ? '重新生成报告' : '生成分析报告'
      }}</el-button>
      <AgentProviderSettings />
    </div>
    <el-alert
      v-if="running"
      :title="`报告${latest.status === 'pending' ? '排队中' : '生成中'}，不影响训练结果`"
      type="info"
      :closable="false"
    />
    <el-alert
      v-else-if="latest && ['failed', 'cancelled'].includes(latest.status)"
      :title="latest.message || '报告未生成，可单独重试'"
      type="warning"
      :closable="false"
    />
    <el-empty
      v-if="!reports.length"
      description="训练完成后会自动生成；历史训练可点击补生成。未配置大模型时仍会生成基础分析。"
    />
    <template v-if="report">
      <div class="report-actions">
        <el-select v-model="selected" style="width: 280px"
          ><el-option
            v-for="item in reports"
            :key="item.id"
            :value="item.id"
            :label="`版本${item.version} · ${new Date(item.created_at).toLocaleString()}`"
        /></el-select>
        <el-button v-if="canExport" @click="download('report.pdf')">下载 PDF</el-button>
        <el-button v-if="canExport" @click="download('report.json')">下载分析依据</el-button>
      </div>
      <el-descriptions :column="2" border>
        <el-descriptions-item v-for="(label, key) in metricNames" :key="key" :label="label">{{
          formatMetric(report.evidence.metrics[key])
        }}</el-descriptions-item>
        <el-descriptions-item label="实际训练轮数">{{
          report.evidence.epochs_completed
        }}</el-descriptions-item>
        <el-descriptions-item label="CSV最佳轮次">{{
          report.evidence.best_epoch ?? '未知'
        }}</el-descriptions-item>
      </el-descriptions>
      <h4>结果分析与下一步建议</h4>
      <ul
        ><li v-for="note in report.findings" :key="note">{{ note }}</li></ul
      >
      <h4>大模型解读</h4>
      <p v-if="report.ai_status !== 'completed'">{{
        report.ai_error || '未配置报告模型，当前为基于实际指标生成的基础分析。'
      }}</p>
      <div v-else class="ai-text">{{ report.ai_analysis }}</div>
      <el-collapse>
        <el-collapse-item title="训练参数与逐类别原始指标">
          <pre>{{
            JSON.stringify(
              { config: report.evidence.config, classes: report.evidence.class_metrics },
              null,
              2
            )
          }}</pre>
        </el-collapse-item>
        <el-collapse-item title="曲线、混淆矩阵与验证图片">
          <div v-for="name in report.plots" :key="name"
            ><p>{{ name }}</p
            ><el-image
              :src="plotUrl(name)"
              :preview-src-list="[plotUrl(name)]"
              fit="contain"
              style="width: 100%; max-height: 420px"
          /></div>
        </el-collapse-item>
      </el-collapse>
    </template>
  </section>
</template>

<script setup>
  import { computed, ref, watch, onUnmounted } from 'vue'
  import { saveAs } from 'file-saver'
  import { ElMessage } from 'element-plus'
  import api, { apiFetch, resourceUrl } from '../../utils/api'
  import { useAccess } from '../../composables/useAccess'
  import AgentProviderSettings from '../AgentProviderSettings.vue'
  const props = defineProps({ taskId: { type: String, required: true } })
  const { canTrain, canExport } = useAccess()
  const reports = ref([]),
    tasks = ref([]),
    selected = ref(''),
    busy = ref(false)
  let timer,
    generation = 0,
    disposed = false
  const report = computed(() => reports.value.find((r) => r.id === selected.value))
  const requestedReport = ref('')
  const latest = computed(() => tasks.value[0])
  const running = computed(() =>
    tasks.value.some((t) => ['pending', 'running', 'cancelling'].includes(t.status))
  )
  const metricNames = {
    'metrics/precision(B)': '精确率',
    'metrics/recall(B)': '召回率',
    'metrics/mAP50(B)': 'mAP50',
    'metrics/mAP50-95(B)': 'mAP50-95'
  }
  const formatMetric = (value) =>
    typeof value === 'number' ? `${(value * 100).toFixed(2)}%` : '未保存'
  async function load() {
    clearTimeout(timer)
    const token = ++generation
    try {
      const data = await api.get(`/agents/reports/${props.taskId}`)
      if (disposed || token !== generation) return
      reports.value = data.reports
      tasks.value = data.tasks
      if (requestedReport.value && reports.value.some((r) => r.id === requestedReport.value)) {
        selected.value = requestedReport.value
        requestedReport.value = ''
      }
      if (!reports.value.some((r) => r.id === selected.value))
        selected.value = reports.value[0]?.id || ''
      if (running.value) timer = setTimeout(load, 3000)
    } catch {
      /* 拦截器展示错误，保留已有报告。 */
    }
  }
  async function generate() {
    busy.value = true
    try {
      const task = await api.post(`/agents/reports/${props.taskId}`)
      requestedReport.value = task.task_id
      await load()
    } finally {
      busy.value = false
    }
  }
  const plotUrl = (name) => resourceUrl(`/api/agents/reports/files/${report.value.id}/${name}`)
  async function download(name) {
    try {
      const response = await apiFetch(`/api/agents/reports/files/${report.value.id}/${name}`)
      if (!response.ok) throw new Error('报告下载失败，请检查下载权限或刷新后重试')
      saveAs(
        await response.blob(),
        `训练报告_${props.taskId}_v${report.value.version}.${name.split('.').pop()}`
      )
    } catch (error) {
      ElMessage.error(error.message || '报告下载失败')
    }
  }
  watch(
    () => props.taskId,
    () => {
      selected.value = ''
      reports.value = []
      tasks.value = []
      load()
    },
    { immediate: true }
  )
  onUnmounted(() => {
    disposed = true
    generation++
    clearTimeout(timer)
  })
</script>

<style scoped>
  .report-panel {
    margin-top: 24px;
  }
  .report-actions {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    align-items: center;
    margin: 16px 0;
  }
  .ai-text {
    white-space: pre-wrap;
    line-height: 1.8;
  }
  li {
    margin-bottom: 8px;
  }
  pre {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
</style>
