<template>
  <div class="monitor-page" v-loading="loading">
    <div class="page-bar">
      <div><h2>实时监控</h2><p>统一查看多路视频；每格独立配置模型，布局切换保留原位置。</p></div>
      <div class="actions">
        <ElSelect :model-value="workspace.layout" style="width: 125px" @change="changeLayout">
          <ElOption
            v-for="(size, key) in layoutSize"
            :key="key"
            :value="key"
            :label="`${size} 画面`"
          />
        </ElSelect>
        <ElButton type="primary" @click="startVisible">启动当前布局</ElButton>
        <ElButton @click="stopAll">全部停止</ElButton>
        <ElButton v-if="focus !== null" @click="focus = null">返回多画面</ElButton>
      </div>
    </div>
    <ElAlert
      title="当前为平台推理，不代表上位机生产结果。处理帧数与目标数不计入产量；双击画面可放大。"
      type="info"
      :closable="false"
    />
    <p class="summary"
      >运行 {{ running }} 路 · 已配置 {{ configured }} / 9 路 · 配置按当前账号保存</p
    >
    <div
      class="monitor-grid"
      :style="{
        gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
        gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))`
      }"
    >
      <section
        v-for="(cell, index) in workspace.cells"
        v-show="shown(index)"
        :key="index"
        class="monitor-cell"
      >
        <header
          ><strong>{{ index + 1 }} · {{ cell.name || '未配置画面' }}</strong
          ><div class="actions"
            ><ElTag
              v-if="fresh(index) && ['OK', 'NG', 'REVIEW'].includes(states[index].result.verdict)"
              :type="
                states[index].result.verdict === 'NG'
                  ? 'danger'
                  : states[index].result.verdict === 'REVIEW'
                    ? 'warning'
                    : 'success'
              "
              >{{
                states[index].result.verdict === 'REVIEW' ? '待复核' : states[index].result.verdict
              }}</ElTag
            ><ElTag :type="status(index).type">{{ status(index).label }}</ElTag></div
          ></header
        >
        <div class="picture" @dblclick="focus = focus === index ? null : index">
          <svg
            v-if="states[index].result"
            :viewBox="`0 0 ${states[index].result.image_width} ${states[index].result.image_height}`"
            :class="{ stale: !fresh(index) }"
          >
            <image :href="states[index].result.image" width="100%" height="100%" />
            <g v-if="fresh(index)">
              <DetectionOverlay
                :detections="states[index].result.detections || []"
                :width="states[index].result.image_width"
                :height="states[index].result.image_height"
                :size="cell.settings.label_size || 'large'"
              />
            </g>
          </svg>
          <div v-else class="placeholder">{{
            states[index].message || '配置视频源和模型后启动监控'
          }}</div>
          <span v-if="states[index].result && !fresh(index)" class="expired"
            >历史画面 · {{ states[index].message || '已停止或超过 5 秒未更新' }}</span
          >
        </div>
        <div class="cell-detail">
          <span
            v-if="fresh(index) && states[index].result.verdict === 'NG'"
            :title="
              states[index].result.rules
                .filter((rule) => rule.verdict === 'NG')
                .map((rule) => `${rule.name}：${rule.reason}`)
                .join('；')
            "
            class="warning"
            >{{
              states[index].result.rules
                .filter((rule) => rule.verdict === 'NG')
                .map((rule) => `${rule.name} ${rule.actual}/${rule.expected}`)
                .join('；')
            }}</span
          >
          <span
            >{{ cell.inference ? '平台推理' : '仅预览' }} ·
            {{ states[index].result?.model?.name || modelName(cell.settings.model_ref) }}</span
          >
          <span v-if="fresh(index)"
            >当前目标 {{ states[index].result.current_targets }} ·
            {{ states[index].result.fps }} fps · {{ states[index].result.duration_ms }} ms · 处理
            {{ states[index].result.frames_processed }} 帧</span
          >
          <span v-if="states[index].message" class="warning">{{ states[index].message }}</span>
        </div>
        <footer>
          <ElButton size="small" @click="configure(index)">配置</ElButton>
          <ElButton
            size="small"
            type="primary"
            :disabled="!cell.source_id || ['running', 'connecting'].includes(states[index].status)"
            @click="sessions[index].start(clone(cell))"
            >启动</ElButton
          >
          <ElButton
            size="small"
            :disabled="!['running', 'connecting'].includes(states[index].status)"
            @click="sessions[index].stop()"
            >停止</ElButton
          >
          <ElButton size="small" :disabled="!fresh(index)" @click="sessions[index].capture()"
            >此帧调试</ElButton
          >
        </footer>
      </section>
    </div>
    <ElDialog v-model="dialog" :title="`配置画面 ${editing + 1}`" width="640px" destroy-on-close>
      <ElForm v-if="draft" label-width="110px">
        <ElFormItem label="画面名称"
          ><ElInput v-model="draft.name" maxlength="100" placeholder="例如：WJCS01 标签相机"
        /></ElFormItem>
        <ElFormItem label="视频源"
          ><ElSelect v-model="draft.source_id" filterable
            ><ElOption
              v-for="source in sources"
              :key="source.id"
              :label="source.name"
              :value="source.id" /></ElSelect
        ></ElFormItem>
        <ElFormItem label="新增视频源"
          ><ElButton :loading="uploading" @click="videoInput.click()">上传视频</ElButton
          ><ElButton @click="sourceDialog = true">网络视频</ElButton></ElFormItem
        >
        <ElFormItem v-if="draft.source_id === 'webcam'" label="摄像头设备">
          <ElSelect v-model="draft.camera_device"
            ><ElOption label="浏览器默认摄像头" value="" /><ElOption
              v-for="device in cameras"
              :key="device.deviceId"
              :value="device.deviceId"
              :label="device.label || '摄像头设备'"
          /></ElSelect>
          <small>需要 HTTPS 或 localhost，并允许浏览器摄像头权限。</small>
        </ElFormItem>
        <ElFormItem label="推理开关"
          ><ElSwitch v-model="draft.inference" active-text="平台推理" inactive-text="仅预览"
        /></ElFormItem>
        <ElFormItem v-if="draft.inference" label="使用模型"
          ><ElSelect v-model="draft.settings.model_ref" filterable placeholder="请选择模型"
            ><ElOption
              v-for="model in models"
              :key="model.ref"
              :value="model.ref"
              :label="`${model.group} · ${model.name}`" /></ElSelect
        ></ElFormItem>
        <ElFormItem v-if="draft.inference" label="判定模式"
          ><ElTag>{{ draft.settings.mode === 'recipe' ? '配方规则' : '纯模型测试' }}</ElTag
          ><ElButton class="ml-2" @click="copyRecipe">采用视觉调试参数</ElButton
          ><ElButton @click="draft.settings.mode = 'model'">纯模型</ElButton></ElFormItem
        >
        <ElFormItem label="标注字体"
          ><ElSelect v-model="draft.settings.label_size"
            ><ElOption label="小" value="small" /><ElOption label="中" value="medium" /><ElOption
              label="大"
              value="large" /></ElSelect
        ></ElFormItem>
        <ElFormItem label="置信度"
          ><ElInputNumber v-model="draft.settings.confidence" :min="0.01" :max="1" :step="0.05"
        /></ElFormItem>
        <ElFormItem label="IoU 阈值"
          ><ElInputNumber v-model="draft.settings.iou" :min="0.01" :max="1" :step="0.05"
        /></ElFormItem>
        <ElFormItem label="最高处理帧率"
          ><ElInputNumber v-model="draft.max_fps" :min="1" :max="30" /><small
            >多路推理建议先使用每路 2～5 fps。</small
          ></ElFormItem
        >
        <ElFormItem label="循环播放文件"><ElSwitch v-model="draft.loop_video" /></ElFormItem>
        <ElAlert
          v-if="states[editing]?.status === 'running'"
          title="保存配置会停止本格监控，请按新参数重新启动。"
          type="warning"
          :closable="false"
        />
      </ElForm>
      <template #footer
        ><ElButton @click="dialog = false">取消</ElButton
        ><ElButton type="primary" :loading="saving" @click="saveCell">保存配置</ElButton></template
      >
    </ElDialog>
    <ElDialog v-model="sourceDialog" title="添加网络视频源" width="540px">
      <ElForm label-width="90px"
        ><ElFormItem label="名称"><ElInput v-model="network.name" /></ElFormItem
        ><ElFormItem label="类型"
          ><ElSelect v-model="network.source_type"
            ><ElOption label="RTSP" value="rtsp" /><ElOption
              label="HTTP 视频"
              value="http" /></ElSelect></ElFormItem
        ><ElFormItem label="地址"
          ><ElInput v-model="network.source_url" placeholder="rtsp://相机地址/..." /></ElFormItem
      ></ElForm>
      <ElAlert
        title="网络相机主机需先加入后端 VIDEO_ALLOWED_HOSTS 白名单。海康工业相机 SDK 采集仍由上位机负责。"
        type="info"
        :closable="false"
      />
      <template #footer
        ><ElButton :loading="uploading" type="primary" @click="createSource"
          >添加</ElButton
        ></template
      >
    </ElDialog>
    <input ref="videoInput" type="file" accept="video/*" hidden @change="uploadVideo" />
  </div>
</template>

<script setup>
  import { ref, computed, onMounted, onBeforeUnmount, onDeactivated } from 'vue'
  import DetectionOverlay from '../components/DetectionOverlay.vue'
  import { useRouter } from 'vue-router'
  import { ElMessage } from 'element-plus'
  import { getApplicationRequestSignal } from '@/utils/vision-platform'
  import api, { getVideoSources, uploadVideoFile, addVideoSource } from '../utils/api'
  import { monitorSession } from '../utils/monitorSession'
  import { layoutSize, clone, defaultWorkspace, isStale } from '../utils/visualWorkspace.mjs'

  const router = useRouter()
  const workspace = ref(defaultWorkspace()),
    revision = ref(0),
    loading = ref(true),
    saving = ref(false)
  const sources = ref([]),
    models = ref([]),
    cameras = ref([]),
    focus = ref(null),
    now = ref(Date.now())
  const dialog = ref(false),
    editing = ref(0),
    draft = ref(null),
    sourceDialog = ref(false),
    uploading = ref(false),
    videoInput = ref()
  const network = ref({
    name: '',
    source_type: 'rtsp',
    source_url: '',
    resolution: '1280x720',
    fps: 25
  })
  const sessions = Array.from({ length: 9 }, () =>
    monitorSession((frame) => router.push({ path: '/vision/inference', query: { frame } }))
  )
  const states = sessions.map((session) => session.state)
  const running = computed(
    () => states.filter((state) => ['running', 'connecting'].includes(state.status)).length
  )
  const configured = computed(() => workspace.value.cells.filter((cell) => cell.source_id).length)
  const columns = computed(() =>
    focus.value !== null || workspace.value.layout === '1x1'
      ? 1
      : workspace.value.layout === '2x2'
        ? 2
        : 3
  )
  const rows = computed(() =>
    focus.value !== null ? 1 : Math.ceil(layoutSize[workspace.value.layout] / columns.value)
  )
  const shown = (index) =>
    focus.value === null ? index < layoutSize[workspace.value.layout] : index === focus.value
  const fresh = (index) =>
    states[index].status === 'running' && !isStale(states[index].received, now.value)
  const modelName = (reference) =>
    models.value.find((model) => model.ref === reference)?.name || '未指定模型'
  function status(index) {
    const state = states[index]
    if (state.status === 'error') return { type: 'danger', label: '异常' }
    if (state.status === 'connecting') return { type: 'warning', label: '连接中' }
    if (state.status === 'running')
      return fresh(index)
        ? { type: 'success', label: '运行中' }
        : { type: 'warning', label: '等待新帧' }
    return { type: 'info', label: state.status === 'ended' ? '已结束' : '已停止' }
  }
  function stopAll() {
    sessions.forEach((session) => session.stop())
  }
  function startVisible() {
    workspace.value.cells.forEach((cell, index) => {
      if (
        shown(index) &&
        cell.source_id &&
        !['running', 'connecting'].includes(states[index].status)
      )
        sessions[index].start(clone(cell))
    })
  }
  async function persist(next) {
    saving.value = true
    try {
      const saved = await api.put('/monitor/workspace', { revision: revision.value, data: next })
      workspace.value = saved.data
      revision.value = saved.revision
      return true
    } catch {
      return false
    } finally {
      saving.value = false
    }
  }
  async function changeLayout(layout) {
    if (saving.value) return
    const next = clone(workspace.value)
    next.layout = layout
    if (await persist(next)) focus.value = null
  }
  async function configure(index) {
    editing.value = index
    draft.value = clone(workspace.value.cells[index])
    dialog.value = true
    cameras.value = (
      (await navigator.mediaDevices?.enumerateDevices?.().catch(() => [])) || []
    ).filter((device) => device.kind === 'videoinput' && device.deviceId)
  }
  async function saveCell() {
    if (!draft.value.source_id || (draft.value.inference && !draft.value.settings.model_ref))
      return ElMessage.warning('请选择视频源和推理模型')
    const next = clone(workspace.value)
    next.cells[editing.value] = clone(draft.value)
    if (await persist(next)) {
      sessions[editing.value].stop()
      dialog.value = false
      ElMessage.success('配置已保存')
    }
  }
  async function copyRecipe() {
    const config = await api.get('/visual-debug/workspace')
    draft.value.settings = clone(config.data.settings)
  }
  async function refreshSources() {
    sources.value = (await getVideoSources()).sources
  }
  async function uploadVideo(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    uploading.value = true
    try {
      const result = await uploadVideoFile(file)
      await refreshSources()
      draft.value.source_id = result.video_id
    } finally {
      uploading.value = false
    }
  }
  async function createSource() {
    uploading.value = true
    try {
      const result = await addVideoSource(network.value)
      await refreshSources()
      draft.value.source_id = result.source_id
      sourceDialog.value = false
    } finally {
      uploading.value = false
    }
  }
  const tick = setInterval(() => {
    now.value = Date.now()
  }, 1000)
  const signal = getApplicationRequestSignal()
  const abort = () => {
    stopAll()
    workspace.value = defaultWorkspace()
    models.value = []
    sources.value = []
    dialog.value = false
  }
  signal.addEventListener('abort', abort, { once: true })
  onMounted(async () => {
    try {
      const [saved, available] = await Promise.all([
        api.get('/monitor/workspace'),
        api.get('/visual-debug/models'),
        refreshSources()
      ])
      workspace.value = saved.data
      revision.value = saved.revision
      models.value = available
    } finally {
      loading.value = false
    }
  })
  onDeactivated(stopAll)
  onBeforeUnmount(() => {
    signal.removeEventListener('abort', abort)
    clearInterval(tick)
    stopAll()
  })
</script>

<style scoped>
  .monitor-page {
    padding: 20px;
    color: #263449;
  }
  .page-bar,
  .actions,
  header,
  footer {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .page-bar {
    justify-content: space-between;
    margin-bottom: 18px;
  }
  h2 {
    margin: 0 0 8px;
    font-size: 22px;
  }
  p,
  .cell-detail,
  small {
    color: #718096;
    font-size: 13px;
  }
  .summary {
    margin: 14px 0;
  }
  .monitor-grid {
    display: grid;
    gap: 16px;
    height: max(560px, calc(100dvh - 320px));
  }
  .monitor-cell {
    min-width: 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
    border: 1px solid #dfe5ee;
    background: #fff;
    border-radius: 10px;
    overflow: hidden;
  }
  header {
    justify-content: space-between;
    padding: 8px 12px;
  }
  footer {
    padding: 0 10px 10px;
  }
  .picture {
    flex: 1;
    min-height: 0;
    background: #f0f3f7;
    position: relative;
    display: grid;
    place-items: center;
    overflow: hidden;
  }
  svg {
    width: 100%;
    height: 100%;
    position: absolute;
  }
  .placeholder {
    padding: 20px;
    color: #8591a3;
    text-align: center;
  }
  .stale {
    opacity: 0.45;
  }
  .expired {
    position: absolute;
    bottom: 8px;
    background: #fff;
    padding: 5px 10px;
    font-size: 12px;
  }
  .cell-detail {
    padding: 6px 12px;
    min-height: 44px;
    display: flex;
    gap: 4px;
    flex-direction: column;
    overflow-wrap: anywhere;
    font-size: 12px;
  }
  .cell-detail span {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .warning {
    color: #b7791f;
  }
  .el-select {
    width: 100%;
  }
  small {
    display: block;
    width: 100%;
    margin-top: 5px;
  }
  @media (max-width: 800px) {
    .monitor-grid {
      grid-template-columns: 1fr !important;
      grid-template-rows: none !important;
      height: auto;
    }
    .picture {
      flex: none;
      min-height: 220px;
    }
  }
</style>
