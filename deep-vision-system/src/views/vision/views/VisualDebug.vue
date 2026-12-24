<template>
  <div class="debug-page" v-loading="loading">
    <div class="page-bar"
      ><div
        ><h2>视觉调试</h2><p>先验证模型，再验证配方；区域支持百分比，结果坐标为原图像素。</p></div
      ><div class="actions"
        ><span class="muted">{{ saveState }}</span
        ><ElButton @click="saveWorkspace">保存配置</ElButton
        ><ElButton @click="router.push('/vision/monitor')">实时监控</ElButton></div
      ></div
    >
    <ElAlert
      title="网页执行平台侧 ONNX / PT 测试。机器人偏移、标定及定位对齐方案仍在上位机验收；测试结果不会计入生产数据。"
      type="info"
      :closable="false"
    />
    <RecipeRoiEditor
      v-if="
        sourceMode === 'image' &&
        frame &&
        (settings.inference_mode === 'crop' || settings.mode === 'recipe')
      "
      :image="displayImage"
      :width="displayWidth"
      :height="displayHeight"
      v-model:crops="settings.crops"
      :crop-title="settings.inference_mode === 'whole' ? '端子组区域' : '裁剪区域'"
      :allow-rules="false"
    />
    <RecipeDetectionResult :result="activeResult" />
    <div class="debug-layout">
      <aside class="panel">
        <h3>模型与配方</h3>
        <ElForm label-position="top" :disabled="busy || liveActive">
          <ElFormItem label="测试模型"
            ><ElSelect v-model="settings.model_ref" filterable placeholder="选择模型"
              ><ElOption
                v-for="model in models"
                :key="model.ref"
                :label="`${model.group} · ${model.name}`"
                :value="model.ref" /></ElSelect
            ><small>部署前请选择已发布 ONNX，核对与上位机相同版本。</small></ElFormItem
          >
          <ElFormItem label="标注字体"
            ><ElSelect v-model="settings.label_size"
              ><ElOption label="小" value="small" /><ElOption label="中" value="medium" /><ElOption
                label="大"
                value="large" /></ElSelect
          ></ElFormItem>
          <ElFormItem label="推理方式"
            ><ElSelect v-model="settings.inference_mode"
              ><ElOption label="整图推理" value="whole" /><ElOption
                label="ROI 裁剪推理"
                value="crop" /></ElSelect
          ></ElFormItem>
          <ElFormItem label="测试模式"
            ><ElRadioGroup v-model="settings.mode"
              ><ElRadioButton value="model">纯模型测试</ElRadioButton
              ><ElRadioButton value="recipe">配方试跑</ElRadioButton></ElRadioGroup
            ></ElFormItem
          >
          <div class="pair"
            ><ElFormItem label="置信度"
              ><ElInputNumber
                v-model="settings.confidence"
                :min="0.01"
                :max="1"
                :step="0.05" /></ElFormItem
            ><ElFormItem label="IoU"
              ><ElInputNumber
                v-model="settings.iou"
                :min="0.01"
                :max="1"
                :step="0.05" /></ElFormItem
          ></div>
          <ElFormItem label="导入已有方案"
            ><ElSelect
              placeholder="选择方案"
              :model-value="settings.plan_id"
              clearable
              @change="importPlan"
              ><ElOption
                v-for="plan in plans"
                :key="plan.id"
                :value="plan.id"
                :label="`${plan.name} / v${plan.version}`" /></ElSelect
          ></ElFormItem>
          <template v-if="settings.mode === 'recipe'">
            <ElFormItem label="区域适配方式"
              ><ElSelect v-model="settings.geometry_mode"
                ><ElOption label="按当前图片宽高百分比" value="relative" /><ElOption
                  label="固定像素（严格尺寸）"
                  value="pixel" /></ElSelect
            ></ElFormItem>
            <ElFormItem label="配方参考尺寸 W × H"
              ><div class="pair"
                ><ElInputNumber
                  v-model="settings.image_width"
                  :min="0"
                  :max="20000"
                  :controls="false" /><ElInputNumber
                  v-model="settings.image_height"
                  :min="0"
                  :max="20000"
                  :controls="false" /></div
              ><ElButton link type="primary" :disabled="!frame" @click="adoptDimensions"
                >采用当前原图尺寸</ElButton
              ></ElFormItem
            >
            <InspectionScenarioFields v-model="settings" :labels="labels" />
            <ElAlert
              v-if="settings.use_location"
              title="此方案启用了定位对齐，网页暂不执行配方判定；可切换纯模型测试，完整验收请使用上位机。"
              type="warning"
              :closable="false"
            />
          </template>
        </ElForm>
        <ImageEnhancementFields
          v-model="settings.image_enhancement"
          :disabled="busy || liveActive"
        />
      </aside>
      <main class="panel">
        <div class="actions"
          ><h3>调试画面</h3
          ><ElRadioGroup v-model="sourceMode" :disabled="busy || liveActive"
            ><ElRadioButton value="image">图片 / 批量</ElRadioButton
            ><ElRadioButton value="video">视频</ElRadioButton
            ><ElRadioButton value="camera">浏览器摄像头</ElRadioButton></ElRadioGroup
          ></div
        >
        <div v-if="sourceMode === 'image'" class="source-bar">
          <ElButton :disabled="busy" @click="imageInput.click()">导入图片</ElButton
          ><ElButton :disabled="busy" @click="folderInput.click()">导入文件夹</ElButton>
          <ElSelect
            :model-value="frame?.id || ''"
            filterable
            placeholder="选择原图（最近 50 张）"
            @change="selectFrame"
            ><ElOption
              v-for="item in frames"
              :key="item.id"
              :value="item.id"
              :label="`${item.name} · ${item.width}×${item.height}`"
          /></ElSelect>
          <ElButton
            type="primary"
            :disabled="!frame || busy || !settings.model_ref"
            @click="runCurrent"
            >测试当前图</ElButton
          ><ElButton :disabled="!frames.length || busy || !settings.model_ref" @click="runBatch"
            >批量测试</ElButton
          ><ElButton
            :disabled="
              !frame || busy || !settings.model_ref || !settings.image_enhancement?.enabled
            "
            @click="compareEnhancement"
            >原图与处理图对比</ElButton
          ><ElButton v-if="busy" @click="stopBatch = true">结束批量</ElButton>
        </div>
        <div v-else class="source-bar">
          <template v-if="sourceMode === 'video'"
            ><ElButton :disabled="liveActive || busy" @click="videoInput.click()">上传视频</ElButton
            ><ElSelect v-model="videoSource" :disabled="liveActive" placeholder="选择已上传视频"
              ><ElOption
                v-for="source in videoSources"
                :key="source.id"
                :value="source.id"
                :label="source.name" /></ElSelect
          ></template>
          <ElInputNumber v-model="liveFps" :disabled="liveActive" :min="1" :max="15" /><span
            class="muted"
            >fps 上限</span
          >
          <ElButton
            type="primary"
            :disabled="
              liveActive || !settings.model_ref || (sourceMode === 'video' && !videoSource)
            "
            @click="startLive"
            >开始连续测试</ElButton
          ><ElButton :disabled="!liveActive" @click="live.stop()">停止</ElButton
          ><ElButton :disabled="!liveFresh" @click="live.capture()">截取原图并调试</ElButton>
        </div>
        <ElAlert
          v-if="error || live.state.message"
          :title="error || live.state.message"
          type="error"
          :closable="false"
        />
        <ElAlert
          v-if="frame?.context?.timestamp && sourceMode === 'image'"
          :title="`监控原图：${frame.context.timestamp} · 帧 ${frame.context.frame_id}，已采用该帧的测试参数`"
          type="info"
          :closable="false"
        />
        <div class="drawing-tools"
          ><ElSwitch v-model="showBoxes" active-text="显示识别框" /><ElSwitch
            v-if="settings.mode === 'recipe'"
            v-model="drawing"
            :disabled="sourceMode !== 'image' || busy"
            active-text="绘制区域"
          /><span class="muted"
            >{{ displayWidth }} × {{ displayHeight }} px · {{ cursor }}</span
          ></div
        >
        <div class="image-stage">
          <svg
            v-if="displayImage"
            ref="svg"
            :viewBox="`0 0 ${displayWidth} ${displayHeight}`"
            @pointerdown="pointerDown"
            @pointermove="pointerMove"
            @pointerup="pointerUp"
            @pointercancel="drag = null"
          >
            <image :href="displayImage" width="100%" height="100%" />
            <g v-if="settings.mode === 'recipe'">
              <g v-for="(region, index) in displayRegions" :key="region.name">
                <rect
                  :x="region.x"
                  :y="region.y"
                  :width="region.width"
                  :height="region.height"
                  fill="rgba(250,190,20,.06)"
                  :stroke="selectedRegion === index ? '#ff9800' : '#ffd327'"
                  stroke-width="2"
                  vector-effect="non-scaling-stroke"
                  @pointerdown.stop="beginMove($event, index)"
                />
                <text
                  :x="region.x"
                  :y="Math.max(20, region.y - 5)"
                  fill="#ffd327"
                  :font-size="Math.max(18, displayWidth / 60)"
                >
                  {{ region.name }}
                </text>
                <rect
                  v-if="selectedRegion === index && sourceMode === 'image'"
                  :x="region.x + region.width - handleSize / 2"
                  :y="region.y + region.height - handleSize / 2"
                  :width="handleSize"
                  :height="handleSize"
                  fill="#ff9800"
                  @pointerdown.stop="beginMove($event, index, true)"
                />
              </g>
              <rect
                v-if="pendingRect"
                v-bind="pendingRect"
                fill="none"
                stroke="#ff9800"
                stroke-width="2"
                vector-effect="non-scaling-stroke"
              />
            </g>
            <g
              v-if="showBoxes && (sourceMode === 'image' || liveFresh)"
              style="pointer-events: none"
            >
              <DetectionOverlay
                :detections="activeResult?.detections || []"
                :width="displayWidth"
                :height="displayHeight"
                :size="settings.label_size"
              />
            </g>
          </svg>
          <div v-else class="empty">导入图片、视频，或启动摄像头测试</div>
        </div>
        <p v-if="sourceMode !== 'image'" class="muted"
          >{{
            live.state.status === 'running'
              ? liveFresh
                ? '连续测试中'
                : '等待新帧（历史画面）'
              : '已停止（保留上一帧供查看）'
          }}
          · 视频测试不会累计生产数量。裁剪前请先截取原图。</p
        >
        <template v-if="settings.mode === 'recipe'">
          <div class="actions"
            ><h3>检测区域</h3
            ><ElRadioGroup v-model="coordinateUnit"
              ><ElRadioButton value="percent">百分比 %</ElRadioButton
              ><ElRadioButton value="pixel">像素 px</ElRadioButton></ElRadioGroup
            >
            <ElButton :disabled="!frame || sourceMode !== 'image' || busy" @click="addRegion()"
              >添加区域</ElButton
            ><span class="muted"
              >目标中心落入区域才计数；重叠区域按最近中心归属一次。拖动区域可移动，右下角可缩放。</span
            ></div
          >
          <ElTable
            :data="settings.regions"
            max-height="300"
            size="small"
            @row-click="(region) => (selectedRegion = settings.regions.indexOf(region))"
          >
            <ElTableColumn label="名称" min-width="120"
              ><template #default="{ row }"
                ><ElInput v-model="row.name" :disabled="busy || liveActive" /></template
            ></ElTableColumn>
            <ElTableColumn label="类别" min-width="130"
              ><template #default="{ row }"
                ><ElSelect
                  v-model="row.label"
                  filterable
                  allow-create
                  default-first-option
                  :disabled="busy || liveActive"
                  ><ElOption
                    v-for="label in labels"
                    :key="label"
                    :label="label"
                    :value="label" /></ElSelect></template
            ></ElTableColumn>
            <ElTableColumn
              v-for="field in ['x', 'y', 'width', 'height', 'expected_count']"
              :key="field"
              :label="
                { x: 'X', y: 'Y', width: 'W', height: 'H', expected_count: '预期数量' }[field] +
                (field === 'expected_count' ? '' : coordinateUnit === 'percent' ? ' %' : ' px')
              "
              width="95"
              ><template #default="{ row }"
                ><ElInputNumber
                  :model-value="
                    field === 'expected_count'
                      ? row[field]
                      : coordinateValue(
                          row[field],
                          field,
                          settings.image_width,
                          settings.image_height,
                          coordinateUnit
                        )
                  "
                  @update:model-value="updateRegionField(row, field, $event)"
                  :disabled="busy || liveActive"
                  :min="
                    ['width', 'height'].includes(field)
                      ? coordinateUnit === 'percent'
                        ? 100 / (field === 'width' ? settings.image_width : settings.image_height)
                        : 1
                      : 0
                  "
                  :max="
                    field === 'expected_count'
                      ? 1000
                      : coordinateUnit === 'percent'
                        ? 100
                        : field === 'x' || field === 'width'
                          ? settings.image_width
                          : settings.image_height
                  "
                  :precision="field === 'expected_count' || coordinateUnit === 'pixel' ? 0 : 4"
                  :controls="false"
                  style="width: 100%" /></template
            ></ElTableColumn>
            <ElTableColumn width="65"
              ><template #default="{ $index }"
                ><ElButton
                  link
                  type="danger"
                  :disabled="busy || liveActive"
                  @click="settings.regions.splice($index, 1)"
                  >删除</ElButton
                ></template
              ></ElTableColumn
            >
          </ElTable>
        </template>
      </main>
    </div>
    <section class="panel result-panel">
      <ElAlert
        v-if="activeResult?.coordinate_mapping"
        :title="activeResult.coordinate_mapping.reason"
        :type="activeResult.coordinate_mapping.aspect_ratio_changed ? 'warning' : 'info'"
        :closable="false"
      />
      <div class="actions"
        ><h3>当前测试结果</h3
        ><ElTag
          v-if="activeResult"
          :type="
            activeResult.verdict === 'NG'
              ? 'danger'
              : activeResult.verdict === 'OK'
                ? 'success'
                : activeResult.verdict === 'REVIEW'
                  ? 'warning'
                  : 'info'
          "
          >{{
            activeResult.verdict === 'TEST'
              ? '模型测试（不判 OK / NG）'
              : activeResult.verdict === 'REVIEW'
                ? '待复核'
                : activeResult.verdict
          }}</ElTag
        ><span class="muted" v-if="activeResult"
          >{{ activeResult.duration_ms }} ms · {{ activeResult.model?.name }} · SHA256
          {{ activeResult.model?.sha256?.slice(0, 12) }} · {{ activeResult.timestamp }}</span
        ></div
      >
      <ElTable
        :data="activeResult?.detections || []"
        max-height="280"
        empty-text="尚无识别结果；可先做纯模型测试，检查模型和置信度。"
        ><ElTableColumn prop="label" label="类别" /><ElTableColumn label="置信度"
          ><template #default="{ row }"
            >{{ (row.confidence * 100).toFixed(1) }}%</template
          ></ElTableColumn
        ><ElTableColumn
          v-for="field in ['x', 'y', 'width', 'height']"
          :key="field"
          :label="{ x: 'X', y: 'Y', width: 'W', height: 'H' }[field]"
          ><template #default="{ row }">{{ row[field].toFixed(1) }}</template></ElTableColumn
        ><ElTableColumn label="原图裁剪"
          ><template #default="{ row }"
            ><ElButton
              link
              type="primary"
              :disabled="sourceMode !== 'image' || busy"
              @click="downloadCrop(row)"
              >下载裁剪</ElButton
            ></template
          ></ElTableColumn
        ></ElTable
      >
      <ElTable v-if="activeResult?.rules?.length" :data="activeResult.rules"
        ><ElTableColumn prop="name" label="检测项" /><ElTableColumn
          prop="label"
          label="类别" /><ElTableColumn prop="expected" label="预期" width="80" /><ElTableColumn
          prop="actual"
          label="实际"
          width="80" /><ElTableColumn
          prop="verdict"
          label="判定"
          width="90"
          :formatter="
            (row) =>
              row.verdict === 'REVIEW' ? '待复核' : row.verdict === 'INFO' ? '已忽略' : row.verdict
          " /><ElTableColumn prop="reason" label="判定原因" min-width="300"
      /></ElTable>
      <p class="muted"
        >绿色为模型识别框，黄色为配方区域。检出目标和配方通过是两件事；区域、类别与预期数量需同时匹配。</p
      >
    </section>
    <section v-if="batchResults.length" class="panel"
      ><h3>批量测试摘要（{{ batchResults.length }} 张）</h3
      ><ElTable :data="batchResults" max-height="320"
        ><ElTableColumn prop="name" label="图片" /><ElTableColumn
          prop="verdict"
          label="结果" /><ElTableColumn prop="count" label="目标数" /><ElTableColumn
          prop="duration_ms"
          label="耗时 ms" /><ElTableColumn prop="error" label="失败原因" min-width="250" /></ElTable
    ></section>
    <section v-if="comparison" class="panel enhancement-comparison">
      <h3>原图与处理图对比</h3>
      <p class="muted">同一模型、同一图片。定位与文字核验使用原图；两次结果均为调试结果。</p>
      <div class="comparison-grid">
        <article v-for="item in comparisonRows" :key="item.title">
          <h4>{{ item.title }}</h4>
          <ElImage
            :src="item.image"
            fit="contain"
            :preview-src-list="[item.image]"
            preview-teleported
          />
          <p
            >{{ item.output.verdict }} · {{ item.output.detections.length }} 个目标 ·
            {{ item.output.duration_ms }} ms</p
          >
          <p v-for="(detection, index) in item.output.detections" :key="index"
            >{{ detection.label }} · {{ (detection.confidence * 100).toFixed(1) }}%</p
          >
        </article>
      </div>
    </section>
    <input
      ref="imageInput"
      type="file"
      accept="image/*"
      multiple
      hidden
      @change="uploadImages"
    /><input
      ref="folderInput"
      type="file"
      accept="image/*"
      multiple
      webkitdirectory
      hidden
      @change="uploadImages"
    /><input ref="videoInput" type="file" accept="video/*" hidden @change="uploadVideo" />
  </div>
</template>

<script setup>
  import { ref, computed, watch, onMounted, onBeforeUnmount, onDeactivated } from 'vue'
  import DetectionOverlay from '../components/DetectionOverlay.vue'
  import RecipeRoiEditor from '../components/RecipeRoiEditor.vue'
  import InspectionScenarioFields from '../components/InspectionScenarioFields.vue'
  import RecipeDetectionResult from '../components/RecipeDetectionResult.vue'
  import ImageEnhancementFields from '../components/ImageEnhancementFields.vue'
  import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
  import { ElMessage } from 'element-plus'
  import api, { uploadVideoFile, getVideoSources } from '../utils/api'
  import { VISION_API } from '@/api/vision-session'
  import { getApplicationRequestSignal } from '@/utils/vision-platform'
  import { coordinateValue, pixelValue, resizeGeometry } from '../utils/relativeGeometry.mjs'
  import {
    defaultSettings,
    clone,
    rectangle,
    cropBounds,
    isStale
  } from '../utils/visualWorkspace.mjs'
  import { monitorSession } from '../utils/monitorSession'

  const route = useRoute(),
    router = useRouter()
  const coordinateUnit = ref('percent')
  const settings = ref(defaultSettings()),
    models = ref([]),
    plans = ref([]),
    frames = ref([]),
    frame = ref(null),
    result = ref(null)
  const comparison = ref(null)
  const comparisonRows = computed(() =>
    comparison.value
      ? [
          {
            title: '原图推理',
            image: comparison.value.original.annotated_image,
            output: comparison.value.original
          },
          {
            title: '处理后推理',
            image: comparison.value.enhanced.annotated_image,
            output: comparison.value.enhanced
          },
          {
            title: '模型输入处理图',
            image: comparison.value.processed_preview,
            output: comparison.value.enhanced
          }
        ]
      : []
  )
  const loading = ref(true),
    busy = ref(false),
    error = ref(''),
    sourceMode = ref('image'),
    videoSources = ref([]),
    videoSource = ref(''),
    liveFps = ref(5)
  const imageInput = ref(),
    folderInput = ref(),
    videoInput = ref(),
    svg = ref(),
    showBoxes = ref(true),
    drawing = ref(false),
    selectedRegion = ref(-1),
    cursor = ref('')
  const drag = ref(null),
    pendingRect = ref(null),
    batchResults = ref([]),
    revision = ref(0),
    saveState = ref('正在读取配置'),
    now = ref(Date.now())
  let loaded = false,
    dirty = false,
    timer,
    pendingSave,
    stopBatch = false
  const live = monitorSession(async (identity) => {
    live.stop()
    sourceMode.value = 'image'
    await loadFrame(identity, true)
  })
  const liveActive = computed(() => ['running', 'connecting'].includes(live.state.status))
  const liveFresh = computed(
    () => live.state.status === 'running' && !isStale(live.state.received, now.value)
  )
  const activeResult = computed(() =>
    sourceMode.value === 'image' ? result.value : live.state.result
  )
  const displayImage = computed(() =>
    sourceMode.value === 'image'
      ? frame.value
        ? `${VISION_API}/visual-debug/frames/${frame.value.id}/preview`
        : ''
      : live.state.result?.image
  )
  const displayWidth = computed(() =>
    sourceMode.value === 'image' ? frame.value?.width || 1 : live.state.result?.image_width || 1
  )
  const displayHeight = computed(() =>
    sourceMode.value === 'image' ? frame.value?.height || 1 : live.state.result?.image_height || 1
  )
  const displayRegions = computed(() => {
    if (
      settings.value.geometry_mode !== 'relative' ||
      settings.value.alignment?.enabled ||
      !settings.value.image_width ||
      !settings.value.image_height
    )
      return settings.value.regions
    try {
      return resizeGeometry(settings.value, displayWidth.value, displayHeight.value).regions
    } catch {
      return []
    }
  })

  const handleSize = computed(() => displayWidth.value / 60)
  const knownLabels = ref([])
  const labels = computed(
    () =>
      models.value.find((model) => model.ref === settings.value.model_ref)?.labels ||
      knownLabels.value
  )
  watch(
    () => settings.value.model_ref,
    () => {
      knownLabels.value = []
    }
  )
  watch(
    activeResult,
    (output) => {
      if (output?.labels) knownLabels.value = output.labels
    },
    { flush: 'sync' }
  )

  function dataToSave() {
    return { settings: clone(settings.value), current_frame_id: frame.value?.id || '' }
  }
  // 串行保存并带版本号；保存期间的新编辑会再次保存，避免旧响应覆盖新内容。
  async function saveWorkspace() {
    clearTimeout(timer)
    if (!loaded) return true
    if (pendingSave) {
      const ok = await pendingSave
      return ok && dirty ? saveWorkspace() : ok
    }
    if (!dirty) return true
    const data = dataToSave()
    dirty = false
    saveState.value = '保存中…'
    pendingSave = api
      .put('/visual-debug/workspace', { revision: revision.value, data })
      .then((saved) => {
        revision.value = saved.revision
        saveState.value = '配置已保存'
        return true
      })
      .catch(() => {
        dirty = true
        saveState.value = '保存失败，请重试或刷新核对版本'
        return false
      })
    const ok = await pendingSave
    pendingSave = null
    if (ok && dirty) return saveWorkspace()
    return ok
  }
  watch(
    [settings, () => frame.value?.id],
    () => {
      if (!loaded) return
      dirty = true
      saveState.value = '有未保存修改'
      clearTimeout(timer)
      timer = setTimeout(saveWorkspace, 700)
    },
    { deep: true, flush: 'sync' }
  )
  watch(
    settings,
    () => {
      result.value = null
    },
    { deep: true, flush: 'sync' }
  )
  async function refreshFrames() {
    frames.value = await api.get('/visual-debug/frames')
  }
  async function loadFrame(identity, adoptContext = false) {
    try {
      const item = await api.get(`/visual-debug/frames/${identity}`, { suppressErrorMessage: true })
      frame.value = item
      result.value = null
      comparison.value = null
      if (adoptContext && item.context?.settings) settings.value = clone(item.context.settings)
      if (
        (!settings.value.image_width && !settings.value.regions.length) ||
        (settings.value.geometry_mode === 'relative' && !settings.value.alignment?.enabled)
      )
        adoptDimensions()
      if (!frames.value.some((existing) => existing.id === item.id)) frames.value.unshift(item)
      error.value = ''
      return true
    } catch (cause) {
      if (cause.response?.status !== 404) {
        error.value = cause.response?.data?.detail || cause.message
        return null
      }
      // 账号隔离不变，只清除页面上的失效引用；避免误用此前显示的旧图继续推理。
      frame.value = null
      result.value = null
      comparison.value = null
      frames.value = frames.value.filter((item) => item.id !== identity)
      error.value = '之前的调试图片已失效或当前账号无法访问，请重新选择或导入图片。'
      if (route.query.frame === identity) {
        const query = { ...route.query }
        delete query.frame
        await router.replace({ query })
      }
      return false
    }
  }
  function selectFrame(identity) {
    return loadFrame(identity)
  }
  function adoptDimensions() {
    if (frame.value) {
      if (
        settings.value.geometry_mode === 'relative' &&
        settings.value.image_width &&
        settings.value.image_height &&
        !settings.value.alignment?.enabled
      )
        settings.value = resizeGeometry(settings.value, frame.value.width, frame.value.height)
      else {
        settings.value.image_width = frame.value.width
        settings.value.image_height = frame.value.height
      }
    }
  }
  async function uploadFrame(blob, name) {
    const data = new FormData()
    data.append('file', blob, name)
    return api.post('/visual-debug/frames', data, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
  }
  async function uploadImages(event) {
    const files = [...event.target.files].filter((file) => file.type.startsWith('image/'))
    event.target.value = ''
    if (!files.length) return
    if (files.length > 50) return ElMessage.warning('一次最多导入 50 张图片，按文件名排序测试')
    busy.value = true
    error.value = ''
    let first
    try {
      for (const file of files.sort((a, b) =>
        a.name.localeCompare(b.name, 'zh', { numeric: true })
      )) {
        const item = await uploadFrame(file, file.name)
        first ||= item.id
      }
      await refreshFrames()
      if (first && frames.value.some((item) => item.id === first)) await loadFrame(first)
      else if (frames.value[0]) await loadFrame(frames.value[0].id)
    } catch (cause) {
      error.value = cause.response?.data?.detail || cause.message
      await refreshFrames()
    } finally {
      busy.value = false
    }
  }
  async function runCurrent() {
    if (!frame.value || !settings.value.model_ref || busy.value) return
    busy.value = true
    error.value = ''
    result.value = null
    try {
      result.value = await api.post(
        '/visual-debug/run',
        { frame_id: frame.value.id, settings: clone(settings.value) },
        { timeout: 120000 }
      )
    } catch (cause) {
      error.value = cause.response?.data?.detail || cause.message
    } finally {
      busy.value = false
    }
  }
  async function compareEnhancement() {
    if (!frame.value || !settings.value.model_ref || busy.value) return
    busy.value = true
    error.value = ''
    comparison.value = null
    try {
      comparison.value = await api.post(
        '/visual-debug/compare-enhancement',
        { frame_id: frame.value.id, settings: clone(settings.value) },
        { timeout: 240000 }
      )
    } catch (cause) {
      error.value = cause.response?.data?.detail || cause.message
    } finally {
      busy.value = false
    }
  }
  async function runBatch() {
    busy.value = true
    stopBatch = false
    batchResults.value = []
    const frozen = clone(settings.value)
    try {
      for (const item of [...frames.value].reverse()) {
        if (stopBatch) break
        try {
          const output = await api.post(
            '/visual-debug/run',
            { frame_id: item.id, settings: frozen },
            { timeout: 120000 }
          )
          batchResults.value.push({
            name: item.name,
            verdict: output.verdict,
            count: output.detections.length,
            duration_ms: output.duration_ms
          })
        } catch (cause) {
          batchResults.value.push({
            name: item.name,
            verdict: '失败',
            error: cause.response?.data?.detail || cause.message
          })
          if (cause.response?.status === 401 || cause.code === 'ERR_CANCELED') break
        }
      }
    } finally {
      busy.value = false
    }
  }
  async function importPlan(identity) {
    if (!identity) return
    const webRecipe = plans.value.find((item) => item.id === identity && item.settings)
    if (webRecipe) {
      settings.value = { ...defaultSettings(), ...clone(webRecipe.settings), plan_id: identity }
      if (frame.value && !settings.value.alignment?.enabled) adoptDimensions()
      return
    }
    const plan = await api.get(`/edge/plans/${identity}`),
      spec = plan.spec
    const reference = plan.release_id ? `release:${plan.release_id}` : settings.value.model_ref
    settings.value = {
      ...defaultSettings(),
      model_ref: reference,
      geometry_mode: 'pixel',
      mode: 'recipe',
      confidence: spec.confidence,
      iou: spec.iou_threshold,
      image_width: spec.image_width,
      image_height: spec.image_height,
      regions: clone(spec.regions),
      defect_labels: clone(spec.defect_labels || []),
      use_location: spec.use_location,
      plan_id: identity
    }
  }
  function updateRegionField(row, field, value) {
    if (!Number.isFinite(value)) return
    row[field] =
      field === 'expected_count'
        ? value
        : pixelValue(
            value,
            field,
            settings.value.image_width,
            settings.value.image_height,
            coordinateUnit.value
          )
  }
  function addRegion(bounds) {
    let index = settings.value.regions.length + 1
    while (settings.value.regions.some((region) => region.name === `区域 ${index}`)) index++
    settings.value.regions.push({
      name: `区域 ${index}`,
      label: labels.value[0] || '',
      expected_count: 1,
      ...(bounds || {
        x: 0,
        y: 0,
        width: Math.min(200, frame.value.width),
        height: Math.min(200, frame.value.height)
      })
    })
    selectedRegion.value = settings.value.regions.length - 1
  }
  function point(event) {
    const p = svg.value.createSVGPoint()
    p.x = event.clientX
    p.y = event.clientY
    return p.matrixTransform(svg.value.getScreenCTM().inverse())
  }
  function pointerDown(event) {
    if (
      !drawing.value ||
      sourceMode.value !== 'image' ||
      busy.value ||
      event.button !== 0 ||
      settings.value.mode !== 'recipe'
    )
      return
    const p = point(event)
    drag.value = { kind: 'draw', start: { x: p.x, y: p.y } }
    svg.value.setPointerCapture(event.pointerId)
  }
  function beginMove(event, index, resize = false) {
    selectedRegion.value = index
    if (sourceMode.value !== 'image' || busy.value) return
    drag.value = {
      kind: resize ? 'resize' : 'move',
      start: point(event),
      original: clone(settings.value.regions[index]),
      index
    }
    svg.value.setPointerCapture(event.pointerId)
  }
  function pointerMove(event) {
    const p = point(event)
    cursor.value = `X ${Math.round(p.x)} / Y ${Math.round(p.y)}`
    if (!drag.value) return
    const d = drag.value,
      w = displayWidth.value,
      h = displayHeight.value
    if (d.kind === 'draw') {
      pendingRect.value = rectangle(d.start, p, w, h)
      return
    }
    const original = d.original,
      region = settings.value.regions[d.index]
    if (d.kind === 'move') {
      region.x = Math.round(Math.max(0, Math.min(w - original.width, original.x + p.x - d.start.x)))
      region.y = Math.round(
        Math.max(0, Math.min(h - original.height, original.y + p.y - d.start.y))
      )
    } else {
      region.width = Math.max(
        1,
        Math.min(w - original.x, Math.round(original.width + p.x - d.start.x))
      )
      region.height = Math.max(
        1,
        Math.min(h - original.y, Math.round(original.height + p.y - d.start.y))
      )
    }
  }
  function pointerUp() {
    if (
      drag.value?.kind === 'draw' &&
      pendingRect.value?.width > 2 &&
      pendingRect.value?.height > 2
    )
      addRegion(pendingRect.value)
    drag.value = null
    pendingRect.value = null
  }
  async function uploadVideo(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    busy.value = true
    try {
      const output = await uploadVideoFile(file)
      await refreshVideos()
      videoSource.value = output.video_id
    } finally {
      busy.value = false
    }
  }
  async function refreshVideos() {
    videoSources.value = (await getVideoSources()).sources.filter(
      (source) => source.type === 'file'
    )
  }
  function startLive() {
    error.value = ''
    live.start({
      name: '视觉调试截图',
      source_id: sourceMode.value === 'camera' ? 'webcam' : videoSource.value,
      camera_device: '',
      workcell_id: '',
      inference: true,
      max_fps: liveFps.value,
      loop_video: true,
      settings: clone(settings.value)
    })
  }
  async function downloadCrop(box) {
    const image = new Image()
    image.src = displayImage.value
    try {
      await image.decode()
      const crop = cropBounds(box, image.naturalWidth, image.naturalHeight)
      if (!crop.width || !crop.height) return ElMessage.warning('裁剪区域无效')
      const canvas = document.createElement('canvas')
      canvas.width = crop.width
      canvas.height = crop.height
      canvas
        .getContext('2d')
        .drawImage(image, crop.x, crop.y, crop.width, crop.height, 0, 0, crop.width, crop.height)
      canvas.toBlob((blob) => {
        if (!blob) return
        const url = URL.createObjectURL(blob),
          link = document.createElement('a')
        link.href = url
        link.download = `${box.label}_${crop.x}_${crop.y}_${crop.width}_${crop.height}.png`
        link.click()
        setTimeout(() => URL.revokeObjectURL(url), 1000)
      }, 'image/png')
    } catch {
      ElMessage.error('原图加载失败，请重新选择图片')
    }
  }
  const tick = setInterval(() => {
    now.value = Date.now()
  }, 1000)
  const signal = getApplicationRequestSignal(),
    abort = () => {
      stopBatch = true
      live.stop()
      clearTimeout(timer)
      loaded = false
      settings.value = defaultSettings()
      frame.value = null
      frames.value = []
      result.value = null
    }
  signal.addEventListener('abort', abort, { once: true })
  watch(
    () => route.query.frame,
    async (identity) => {
      if (loaded && identity && identity !== frame.value?.id) {
        live.stop()
        sourceMode.value = 'image'
        await loadFrame(identity, true)
      }
    }
  )
  onMounted(async () => {
    try {
      const [saved, catalog, planList] = await Promise.all([
        api.get('/visual-debug/workspace'),
        api.get('/visual-debug/models'),
        Promise.all([api.get('/edge/plans'), api.get('/visual-debug/recipes')]).then(
          ([legacy, recipes]) => [...recipes.filter((item) => item.state !== 'stopped'), ...legacy]
        ),
        refreshFrames(),
        refreshVideos()
      ])
      settings.value = { ...defaultSettings(), ...saved.data.settings }
      revision.value = saved.revision
      models.value = catalog
      plans.value = planList
      const initialFrame = route.query.frame || saved.data.current_frame_id
      const fromLink = Boolean(route.query.frame)
      const frameLoaded = initialFrame ? await loadFrame(initialFrame, fromLink) : true
      loaded = true
      saveState.value = '配置已保存'
      // 监控截图带来的参数在本页成为新的草稿，需独立持久化。
      if (frameLoaded === false || (fromLink && frameLoaded === true)) {
        dirty = true
        await saveWorkspace()
      }
    } catch (cause) {
      error.value = cause.message
      saveState.value = '配置读取失败，请刷新页面'
    } finally {
      loading.value = false
    }
  })
  onBeforeRouteLeave(async () => {
    if (busy.value) {
      stopBatch = true
      ElMessage.warning('请等待当前图片处理完成后切换页面')
      return false
    }
    return saveWorkspace()
  })
  onDeactivated(() => live.stop())
  onBeforeUnmount(() => {
    loaded = false
    stopBatch = true
    clearTimeout(timer)
    clearInterval(tick)
    signal.removeEventListener('abort', abort)
    live.stop()
  })
</script>

<style scoped>
  .debug-page {
    padding: 20px;
    color: #263449;
  }
  .page-bar,
  .actions,
  .source-bar,
  .drawing-tools {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
  }
  .page-bar {
    justify-content: space-between;
    margin-bottom: 18px;
  }
  h2 {
    font-size: 22px;
    margin: 0 0 8px;
  }
  h3 {
    font-size: 16px;
    margin: 8px 0 16px;
  }
  p,
  small,
  .muted {
    color: #718096;
    font-size: 13px;
  }
  small {
    display: block;
    margin-top: 5px;
  }
  .debug-layout {
    display: grid;
    grid-template-columns: 310px minmax(0, 1fr);
    gap: 18px;
    margin: 18px 0;
  }
  .panel {
    padding: 18px;
    background: #fff;
    border: 1px solid #dfe5ee;
    border-radius: 10px;
    min-width: 0;
  }
  .pair {
    display: flex;
    gap: 10px;
    width: 100%;
  }
  .pair > * {
    min-width: 0;
    flex: 1;
  }
  .el-select {
    width: 100%;
  }
  .source-bar {
    margin: 12px 0;
  }
  .source-bar .el-select {
    width: 230px;
  }
  .drawing-tools {
    margin: 12px 0;
  }
  .image-stage {
    background: #edf1f5;
    border-radius: 6px;
    overflow: hidden;
    height: 480px;
  }
  .image-stage svg {
    width: 100%;
    height: 100%;
    touch-action: none;
    user-select: none;
  }
  .empty {
    height: 100%;
    display: grid;
    place-items: center;
    color: #8591a3;
  }
  .result-panel {
    margin-bottom: 18px;
  }
  .comparison-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
    gap: 14px;
  }
  .comparison-grid article {
    min-width: 0;
  }
  .comparison-grid .el-image {
    width: 100%;
    height: 260px;
    background: #edf1f5;
  }
  @media (max-width: 1050px) {
    .debug-layout {
      grid-template-columns: 1fr;
    }
    .image-stage {
      height: 380px;
    }
  }
</style>
