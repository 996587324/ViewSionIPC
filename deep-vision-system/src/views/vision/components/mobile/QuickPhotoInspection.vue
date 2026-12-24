<template>
  <section class="mobile-quick-inspection" aria-labelledby="quick-photo-title">
    <header class="quick-header">
      <div
        ><span class="quick-eyebrow">VISION / 现场识别</span
        ><h1 id="quick-photo-title">拍照识别</h1></div
      >
      <div class="quick-header-actions">
        <span class="inspection-agent-settings">
          <AgentProviderSettings
            :disabled="busy || cameraOpen"
            @saved="scopeControl?.loadReviewTarget()"
          />
        </span>
        <button type="button" class="more-button" @click="showMore"
          ><ElIcon><Grid /></ElIcon><span>更多</span></button
        >
      </div>
    </header>

    <details class="recipe-options">
      <summary>{{
        recipe ? `当前配方：${recipe.name} / v${recipe.version}` : '配方检测与标注设置'
      }}</summary>
      <RecipeRunPanel :controller="inspection" :account-key="accountKey" />
    </details>
    <InspectionScopeControl ref="scopeControl" :controller="inspection" :account-key="accountKey" />
    <p v-if="recipe?.board?.code" class="recipe-board-info"
      >板型 {{ recipe.board.code }} · 装配 {{ recipe.board.revision }} ·
      {{ recipe.board.operation }}</p
    >
    <button
      v-if="!recipe"
      type="button"
      class="current-model"
      :disabled="busy || openingCamera || continuous"
      @click="openModels()"
    >
      <span class="model-symbol"
        ><ElIcon><Cpu /></ElIcon
      ></span>
      <span class="current-model-name"
        ><small>当前检测模型</small
        ><strong>{{
          selectedModel?.name || (loadingModels ? '正在加载…' : '首次使用，请选择模型')
        }}</strong></span
      >
      <span class="model-change"
        >切换 <ElIcon><ArrowRight /></ElIcon
      ></span>
    </button>

    <div class="quick-status-row">
      <div class="quick-status" role="status">
        <span :class="['status-dot', { processing: busy, failed: aiReviewFailed }]" />
        <strong v-if="result?.ai_review" :class="{ 'status-failed': aiReviewFailed }">{{
          inspectionTitle
        }}</strong>
        <span v-else>{{ statusText }}</span>
      </div>
      <PhotoInferenceLog :list-logs="listLogs" :storage-error="storageError" size="small" />
    </div>

    <div class="quick-picture-row">
      <InspectionLabelOverlay
        v-if="(cameraOpen && continuous && frameCount) || (!cameraOpen && showBoxes)"
        :result="result"
      />
      <div
        class="capture-stage"
        :class="{
          'has-picture': preview || cameraOpen,
          'is-result': result && !cameraOpen,
          'live-mode': cameraOpen && (continuous || frameCount)
        }"
      >
        <video
          v-if="cameraOpen"
          ref="video"
          autoplay
          playsinline
          muted
          aria-label="后置相机取景画面"
        />
        <ElImage
          v-else-if="preview"
          :src="result && showBoxes ? result.annotated_image : preview"
          :preview-src-list="[result && showBoxes ? result.annotated_image : preview]"
          fit="contain"
          :preview-teleported="true"
          hide-on-click-modal
        />
        <div v-else class="capture-placeholder">
          <div class="camera-emblem"
            ><ElIcon><Camera /></ElIcon
          ></div>
          <h2>对准目标，拍一下</h2><p>拍摄后自动识别，无需再次点击检测</p>
          <span class="capture-tip"
            ><ElIcon><View /></ElIcon> 靠近目标 · 避免反光 · 保持清晰</span
          >
        </div>
        <ElImage
          v-if="cameraOpen && continuous && recipe && frameCount && result"
          class="live-inspection-frame"
          :src="result.annotated_image"
          fit="contain"
        />
        <div
          v-if="cameraOpen && !(continuous && recipe && frameCount)"
          class="viewfinder-guide"
          aria-hidden="true"
          ><i /><i /><i /><i
        /></div>
        <div v-if="busy || openingCamera" class="capture-processing"
          ><ElIcon class="is-loading"><Loading /></ElIcon
          ><strong>{{ openingCamera ? '正在打开相机…' : stage }}</strong
          ><ElProgress v-if="progress" :percentage="progress" :show-text="false"
        /></div>
        <div v-if="result && !busy && !cameraOpen" class="image-switch"
          ><ElSwitch v-model="showBoxes" active-text="显示标注"
        /></div>
      </div>
    </div>

    <div v-if="error" class="quick-error" role="alert"
      ><ElIcon><Warning /></ElIcon
      ><span>{{ typeof error === 'string' ? error : '检测失败，请重试' }}</span></div
    >

    <section v-if="result" class="quick-result" aria-live="polite">
      <div v-if="cameraOpen && lastDetectedAt" class="live-snapshot">
        <ElImage
          @click="stopContinuous"
          :src="result.annotated_image"
          :preview-src-list="[result.annotated_image]"
          :preview-teleported="true"
          fit="contain"
        />
        <div
          ><strong>最近检测帧</strong
          ><span>{{ frameTime }} · {{ detectionFps.toFixed(1) }} fps</span
          ><small>结果对应此帧，点击图片可放大</small></div
        >
      </div>
      <div class="quick-result-heading"
        ><div
          ><span class="result-caption">{{
            restoredAt ? `上次检测 · ${new Date(restoredAt).toLocaleString()}` : '识别结果'
          }}</span
          ><h2>{{ inspectionTitle }}</h2></div
        ><span class="result-time">{{ result.duration_ms }} ms</span></div
      >
      <p v-if="!result.detections.length" class="no-target-tip"
        >可重新靠近目标拍摄，或检查是否选对模型。未检出不代表产品合格。</p
      >
      <div class="quick-labels"
        ><div v-for="(detection, index) in result.detections" :key="index"
          ><strong>{{ detection.label }}</strong
          ><span>{{ (detection.confidence * 100).toFixed(1) }}%</span></div
        ></div
      >
      <ElCollapse class="quick-details"
        ><ElCollapseItem title="查看检测详情" name="details"
          ><p>{{ result.model.name }}</p
          ><p
            >检测图 {{ result.image_width }} ×
            {{ result.image_height }} 像素；X/Y为左上角，W/H为宽高。</p
          ><div v-for="(item, index) in result.detections" :key="index" class="detail-coordinates"
            ><strong>{{ item.label }}</strong
            ><span
              >X {{ pixel(item.x) }} · Y {{ pixel(item.y) }} · W {{ pixel(item.width) }} · H
              {{ pixel(item.height) }}</span
            ><small v-if="item.text"
              >YOLO 原类别 {{ item.model_label || item.label }}；OCR
              {{ item.text.text || '未读出' }}（{{
                (item.text.confidence * 100).toFixed(1)
              }}%）。类别仅在实际文字精确匹配时更新。</small
            ></div
          ><p>坐标对应当前检测图；仅配方规则启用时作 OK/NG 判定。</p></ElCollapseItem
        ></ElCollapse
      >
      <RecipeDetectionResult
        :result="result"
        :busy="busy"
        :read-only="!!restoredAt"
        @select-group="chooseLocalGroup"
      />
    </section>

    <p v-else-if="!busy && !cameraOpen" class="quick-helper">{{
      cameraSupported
        ? '点击下方按钮开启取景，拍摄后自动识别。'
        : '点击下方按钮调用手机相机，也可以从相册选择图片。'
    }}</p>

    <input
      ref="cameraInput"
      type="file"
      accept="image/*"
      capture="environment"
      aria-label="使用相机拍照"
      hidden
      @change="chooseFile"
    />
    <input
      ref="albumInput"
      type="file"
      accept="image/*"
      aria-label="从相册选择图片"
      hidden
      @change="chooseFile"
    />

    <div :class="{ 'quick-dock': result?.upload }">
      <InspectionUpload
        :upload="result?.upload"
        :verdict="result?.verdict"
        @release="inspection.clear()"
      />
      <ElButton v-if="result?.upload" @click="saveResult">保存结果</ElButton>
    </div>
    <footer v-if="!result?.upload" class="quick-dock">
      <template v-if="continuous">
        <ElButton type="danger" size="large" class="primary-action" @click="stopContinuous"
          ><ElIcon><VideoPause /></ElIcon> 停止连续识别</ElButton
        >
        <div class="dock-secondary"
          ><span
            >{{ streamingFrame ? '正在处理当前帧' : '等待下一帧' }} · 已处理
            {{ frameCount }} 帧</span
          ><button type="button" @click="stopCamera">关闭相机</button></div
        >
      </template>
      <template v-else-if="busy"
        ><ElButton size="large" class="primary-action" @click="cancel">取消本次识别</ElButton
        ><p>照片保留在当前页面，可重新识别。</p></template
      >
      <template v-else-if="cameraOpen"
        ><ElButton
          type="primary"
          size="large"
          class="primary-action"
          :disabled="openingCamera"
          @click="shoot"
          ><ElIcon><Camera /></ElIcon> 拍摄并识别</ElButton
        ><div class="dock-secondary"
          ><button type="button" @click="startContinuous"
            ><ElIcon><VideoPlay /></ElIcon> 开启连续识别</button
          ><button type="button" @click="stopCamera">关闭取景</button></div
        ></template
      >
      <template v-else>
        <ElButton
          type="primary"
          size="large"
          class="primary-action"
          :loading="openingCamera || loadingModels"
          @click="requestAction('shoot')"
          ><ElIcon><Camera /></ElIcon>
          {{ modelRef ? (result ? '再拍一张' : '拍照识别') : '选择模型开始' }}</ElButton
        >
        <div class="dock-secondary">
          <button type="button" :disabled="openingCamera" @click="requestAction('album')"
            ><ElIcon><Picture /></ElIcon> 相册</button
          >
          <button
            type="button"
            :disabled="openingCamera || !cameraSupported"
            :title="cameraSupported ? '打开相机并连续识别' : '实时识别需要受信任HTTPS'"
            @click="requestAction('live')"
            ><ElIcon><VideoCamera /></ElIcon> 实时识别</button
          >
          <button v-if="result" type="button" @click="saveResult"
            ><ElIcon><Download /></ElIcon> 保存结果</button
          >
          <button
            v-else-if="!photo"
            type="button"
            :disabled="openingCamera"
            @click="requestAction('system')"
            ><ElIcon><Camera /></ElIcon> 系统相机</button
          >
          <button v-if="photo && !result" type="button" :disabled="openingCamera" @click="retry"
            ><ElIcon><Refresh /></ElIcon> 重试识别</button
          >
        </div>
      </template>
    </footer>

    <ElDrawer
      v-model="modelDrawer"
      direction="btt"
      title="检测模型"
      size="auto"
      class="quick-model-drawer"
      :close-on-click-modal="!busy"
    >
      <div class="model-drawer-content">
        <div class="model-picker-heading"
          ><p>选择一次，下次自动沿用当前账号的选择</p
          ><ElButton :loading="loadingModels" @click="refreshModels"
            ><ElIcon><Refresh /></ElIcon> 刷新</ElButton
          ></div
        >
        <div class="model-choices" role="radiogroup" aria-label="可用检测模型">
          <button
            v-for="model in models"
            :key="model.ref"
            type="button"
            role="radio"
            :aria-checked="draftModel === model.ref"
            :class="['model-choice', { selected: draftModel === model.ref }]"
            @click="draftModel = model.ref"
            ><span
              ><strong>{{ model.name }}</strong
              ><small>{{ model.group }} · {{ model.format?.toUpperCase() }}</small></span
            ><ElIcon v-if="draftModel === model.ref"><CircleCheckFilled /></ElIcon
          ></button>
        </div>
        <ElEmpty
          v-if="!models.length && !loadingModels"
          description="暂无业务模型，请先在平台训练或上传模型"
          :image-size="60"
        />
        <ElCollapse
          ><ElCollapseItem title="高级设置与拍摄提示" name="settings"
            ><p>置信度 {{ draftConfidence.toFixed(2) }}</p
            ><ElSlider v-model="draftConfidence" :min="0.05" :max="0.95" :step="0.05" /><p
              >ROI训练模型请拍摄目标局部。图片会转正并等比例缩小至最长边2560像素；不会自动加入训练数据集。</p
            ></ElCollapseItem
          ></ElCollapse
        >
      </div>
      <template #footer
        ><ElButton
          type="primary"
          size="large"
          class="confirm-model"
          :disabled="!draftModel || !models.some((m) => m.ref === draftModel) || loadingModels"
          @click="confirmModel"
          >使用此模型</ElButton
        ></template
      >
    </ElDrawer>
  </section>
</template>

<script setup>
  import { computed, ref, onMounted, onUnmounted } from 'vue'
  import { saveAs } from 'file-saver'
  import {
    Camera,
    Picture,
    Download,
    Grid,
    Cpu,
    ArrowRight,
    View,
    Loading,
    Warning,
    Refresh,
    CircleCheckFilled,
    VideoCamera,
    VideoPlay,
    VideoPause
  } from '@element-plus/icons-vue'
  import { usePhotoInspection } from '../../composables/usePhotoInspection'
  import RecipeRunPanel from '../RecipeRunPanel.vue'
  import InspectionScopeControl from '../InspectionScopeControl.vue'
  import RecipeDetectionResult from '../RecipeDetectionResult.vue'
  import InspectionLabelOverlay from '../InspectionLabelOverlay.vue'
  import AgentProviderSettings from '../AgentProviderSettings.vue'
  import PhotoInferenceLog from '../PhotoInferenceLog.vue'
  import InspectionUpload from '../InspectionUpload.vue'
  import { inspectionImageBlob } from '../../utils/inspectionImage.mjs'
  const props = defineProps({ accountKey: { type: String, required: true } })
  const emit = defineEmits(['more'])
  const inspection = usePhotoInspection({ accountKey: props.accountKey })
  const scopeControl = ref(null)
  const {
    recipe,
    chooseLocalGroup,
    models,
    modelRef,
    confidence,
    photo,
    preview,
    result,
    restoredAt,
    storageError,
    listLogs,
    error,
    busy,
    progress,
    stage,
    loadingModels,
    video,
    cameraOpen,
    openingCamera,
    loadModels,
    selectFile,
    beginCapture,
    startCamera,
    stopCamera,
    capture,
    predict,
    cancel,
    changedModel,
    continuous,
    streamingFrame,
    frameCount,
    detectionFps,
    lastDetectedAt,
    startContinuous,
    stopContinuous
  } = inspection
  const cameraInput = ref(null),
    albumInput = ref(null),
    modelDrawer = ref(false),
    draftModel = ref(''),
    draftConfidence = ref(0.35),
    showBoxes = ref(true)
  const cameraSupported = Boolean(
    globalThis.isSecureContext && globalThis.navigator?.mediaDevices?.getUserMedia
  )
  const selectedModel = computed(
    () => recipe.value?.model || models.value.find((model) => model.ref === modelRef.value)
  )
  const inspectionTitle = computed(() => {
    const output = result.value
    if (output?.ai_review)
      return `${output.inspection_scope?.matched_group || '局部组'} · ${output.verdict}`
    if (output?.inspection_scope?.mode === 'local_group')
      return `${output.inspection_scope.matched_group || '组别待确认'} · ${output.verdict === 'OK' ? '本组通过' : output.verdict === 'NG' ? '本组 NG' : '待复核'}`
    return output?.detections.length ? `检出 ${output.detections.length} 个目标` : '未检出目标'
  })
  const aiReviewFailed = computed(() =>
    Boolean(result.value?.ai_review && result.value.verdict === 'NG')
  )
  const statusText = computed(() =>
    continuous.value
      ? `连续识别中 · 已处理 ${frameCount.value} 帧`
      : busy.value
        ? '正在识别，请稍候'
        : cameraOpen.value
          ? frameCount.value
            ? '连续识别已暂停，可拍摄或继续识别'
            : '对准目标，点击拍摄'
          : result.value
            ? '识别完成，可继续拍摄下一件'
            : photo.value
              ? '照片已就绪，可重试识别'
              : '准备就绪'
  )
  const frameTime = computed(() =>
    lastDetectedAt.value ? new Date(lastDetectedAt.value).toLocaleTimeString() : ''
  )
  const preferenceKey = `vision:quick-inspection:${props.accountKey}`
  const pixel = (value) => Number(value).toFixed(1)
  let pendingAction = '',
    operation = 0,
    disposed = false
  function openModels(action = '') {
    pendingAction = action
    draftModel.value = modelRef.value
    draftConfidence.value = confidence.value
    modelDrawer.value = true
  }
  async function refreshModels() {
    await loadModels()
    if (!models.value.some((model) => model.ref === draftModel.value))
      draftModel.value = modelRef.value
  }
  function confirmModel() {
    modelRef.value = draftModel.value
    confidence.value = draftConfidence.value
    changedModel()
    try {
      localStorage.setItem(
        preferenceKey,
        JSON.stringify({ model: modelRef.value, confidence: confidence.value })
      )
    } catch {
      /* 存储不可用时仍可正常识别。 */
    }
    modelDrawer.value = false
    const action = pendingAction
    pendingAction = ''
    if (action) requestAction(action)
  }
  function requestAction(action) {
    if (busy.value || openingCamera.value || loadingModels.value || continuous.value) return
    if (!selectedModel.value) {
      openModels(action)
      return
    }
    if (action === 'live') startContinuous()
    else if (action === 'album') albumInput.value?.click()
    else if (action === 'system' || !cameraSupported) {
      if (!cameraInput.value) return
      beginCapture()
      cameraInput.value.click()
    } else startCamera()
  }
  function showMore() {
    stopCamera()
    cancel()
    emit('more')
  }
  async function chooseFile(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    const token = ++operation
    const prepared = await selectFile(file)
    if (disposed || token !== operation || !prepared || document.hidden) return
    if (!selectedModel.value) {
      openModels()
      return
    }
    showBoxes.value = true
    await predict()
  }
  async function shoot() {
    const token = ++operation
    const prepared = await capture()
    if (disposed || token !== operation || !prepared || document.hidden) return
    showBoxes.value = true
    await predict()
  }
  function retry() {
    if (!selectedModel.value) openModels()
    else predict()
  }
  async function saveResult() {
    try {
      saveAs(await inspectionImageBlob(result.value), `检测结果_${Date.now()}.jpg`)
    } catch {
      error.value = '保存失败，请点击结果图片放大后尝试保存'
    }
  }
  onMounted(async () => {
    await loadModels()
    if (disposed) return
    try {
      const saved = JSON.parse(localStorage.getItem(preferenceKey) || 'null')
      if (!recipe?.value && saved && models.value.some((model) => model.ref === saved.model)) {
        modelRef.value = saved.model
        if (
          Number.isFinite(saved.confidence) &&
          saved.confidence >= 0.05 &&
          saved.confidence <= 0.95
        )
          confidence.value = saved.confidence
      } else if (saved) localStorage.removeItem(preferenceKey)
    } catch {
      /* 旧偏好损坏时回到明确选择，不猜测模型。 */
    }
  })
  onUnmounted(() => {
    disposed = true
    operation++
  })
</script>

<style scoped>
  .recipe-board-info {
    margin: 8px 0;
    overflow-wrap: anywhere;
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
  .recipe-options {
    margin: 8px 0 12px;
    font-size: 14px;
  }
  .recipe-options summary {
    padding: 7px 4px;
    cursor: pointer;
    color: var(--el-color-primary);
  }
  .mobile-quick-inspection {
    padding: 12px 0 calc(154px + env(safe-area-inset-bottom, 0px));
    color: var(--el-text-color-primary);
  }
  button {
    font: inherit;
    cursor: pointer;
    -webkit-tap-highlight-color: transparent;
  }
  button:disabled {
    cursor: default;
    opacity: 0.6;
  }
  .quick-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 20px;
  }
  .quick-header-actions {
    display: flex;
    gap: 6px;
    align-items: center;
  }
  .inspection-agent-settings:empty {
    display: none;
  }
  .quick-eyebrow {
    color: var(--el-color-primary);
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1.2px;
  }
  h1 {
    font-size: 26px;
    font-weight: 650;
    margin-top: 5px;
    line-height: 1.3;
  }
  .more-button {
    display: flex;
    align-items: center;
    gap: 6px;
    min-height: 44px;
    background: var(--el-bg-color);
    padding: 8px 12px;
    border: 1px solid var(--el-border-color-light);
    border-radius: 22px;
    font-size: 13px;
  }
  .current-model {
    display: flex;
    align-items: center;
    width: 100%;
    gap: 10px;
    padding: 12px;
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 14px;
    background: var(--el-bg-color);
    text-align: left;
  }
  .model-symbol {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    border-radius: 12px;
    color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
    flex-shrink: 0;
  }
  .current-model-name {
    flex: 1;
    min-width: 0;
  }
  .current-model-name small {
    display: block;
    color: var(--el-text-color-secondary);
    font-size: 11px;
    margin-bottom: 4px;
  }
  .current-model-name strong {
    display: block;
    font-size: 13px;
    font-weight: 500;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .model-change {
    display: inline-flex;
    align-items: center;
    color: var(--el-text-color-secondary);
    font-size: 11px;
    flex-shrink: 0;
  }
  .quick-status-row,
  .quick-status {
    display: flex;
    align-items: center;
    gap: 7px;
  }
  .quick-status-row {
    justify-content: space-between;
    margin: 12px 2px 8px;
  }
  .quick-status {
    color: var(--el-text-color-secondary);
    font-size: 12px;
  }
  .status-dot {
    width: 6px;
    height: 6px;
    background: #42ad87;
    border-radius: 50%;
  }
  .status-dot.processing {
    background: var(--el-color-primary);
  }
  .status-dot.failed {
    background: var(--el-color-danger);
  }
  .status-failed {
    color: var(--el-color-danger);
  }
  .quick-picture-row {
    display: flex;
    align-items: flex-start;
    gap: 8px;
  }
  .quick-picture-row :deep(.inspection-label-overlay) {
    width: 36%;
    min-width: 105px;
    max-height: clamp(150px, 31dvh, 320px);
    margin-top: 0;
  }
  .capture-stage {
    position: relative;
    flex: 1;
    min-width: 0;
    display: grid;
    place-items: center;
    height: clamp(210px, calc(100dvh - 345px), 520px);
    border-radius: 22px;
    overflow: hidden;
    border: 1px solid var(--el-color-primary-light-8);
    background: linear-gradient(150deg, var(--el-color-primary-light-9), var(--el-bg-color) 75%);
  }
  .capture-stage.has-picture {
    background: #eef1f5;
    border-color: var(--el-border-color-light);
  }
  .capture-stage.is-result {
    height: clamp(150px, 31dvh, 320px);
  }
  .capture-stage.live-mode {
    height: clamp(160px, 30dvh, 320px);
  }
  .live-snapshot {
    display: flex;
    align-items: center;
    gap: 12px;
    padding-bottom: 12px;
    margin-bottom: 12px;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
  .live-snapshot .el-image {
    width: 110px;
    height: 74px;
    flex-shrink: 0;
    border-radius: 8px;
    background: var(--el-fill-color-light);
  }
  .live-snapshot strong,
  .live-snapshot span,
  .live-snapshot small {
    display: block;
  }
  .live-snapshot strong {
    font-size: 13px;
    font-weight: 500;
  }
  .live-snapshot span {
    font-size: 12px;
    color: var(--el-color-primary);
    margin: 5px 0;
  }
  .live-snapshot small {
    font-size: 10px;
    color: var(--el-text-color-secondary);
  }
  .capture-stage video,
  .capture-stage .el-image {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }
  .live-inspection-frame {
    position: absolute;
    inset: 0;
    background: #18212c;
  }
  .capture-placeholder {
    text-align: center;
    padding: 20px;
  }
  .camera-emblem {
    display: grid;
    place-items: center;
    width: 78px;
    height: 78px;
    margin: 0 auto 22px;
    border: 1px solid var(--el-color-primary-light-7);
    border-radius: 26px;
    background: var(--el-bg-color);
    color: var(--el-color-primary);
    font-size: 36px;
    box-shadow: 0 12px 32px #6688b112;
  }
  .capture-placeholder h2 {
    font-size: 20px;
    font-weight: 600;
  }
  .capture-placeholder p {
    margin-top: 10px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
    line-height: 1.8;
  }
  .capture-tip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    margin-top: 28px;
    font-size: 11px;
    color: var(--el-text-color-placeholder);
  }
  .viewfinder-guide {
    position: absolute;
    inset: 20%;
    pointer-events: none;
  }
  .viewfinder-guide i {
    position: absolute;
    width: 25px;
    height: 25px;
    border: 3px solid #fff;
    filter: drop-shadow(0 1px 2px #0006);
  }
  .viewfinder-guide i:nth-child(1) {
    top: 0;
    left: 0;
    border-right: 0;
    border-bottom: 0;
    border-radius: 8px 0 0;
  }
  .viewfinder-guide i:nth-child(2) {
    top: 0;
    right: 0;
    border-left: 0;
    border-bottom: 0;
    border-radius: 0 8px 0 0;
  }
  .viewfinder-guide i:nth-child(3) {
    bottom: 0;
    left: 0;
    border-right: 0;
    border-top: 0;
    border-radius: 0 0 0 8px;
  }
  .viewfinder-guide i:nth-child(4) {
    bottom: 0;
    right: 0;
    border-left: 0;
    border-top: 0;
    border-radius: 0 0 8px;
  }
  .capture-processing {
    position: absolute;
    inset: 0;
    background: #ffffffdf;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 14px;
    color: #31465f;
    padding: 28px;
  }
  .capture-processing .el-icon {
    font-size: 30px;
    color: var(--el-color-primary);
  }
  .capture-processing strong {
    font-size: 14px;
    font-weight: 500;
  }
  .capture-processing .el-progress {
    width: 70%;
  }
  .image-switch {
    position: absolute;
    bottom: 10px;
    right: 10px;
    background: #fffffff0;
    border-radius: 20px;
    padding: 0 10px;
  }
  .quick-error {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    margin: 12px 0;
    border-radius: 10px;
    padding: 12px;
    background: var(--el-color-warning-light-9);
    color: var(--el-color-warning-dark-2);
    font-size: 12px;
    line-height: 1.7;
  }
  .quick-error .el-icon {
    margin-top: 3px;
    flex-shrink: 0;
  }
  .quick-helper {
    color: var(--el-text-color-secondary);
    font-size: 12px;
    text-align: center;
    line-height: 1.7;
    padding: 14px 8px 0;
  }
  .quick-result {
    background: var(--el-bg-color);
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 16px;
    padding: 16px;
    margin-top: 14px;
  }
  .quick-result-heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .result-caption {
    color: var(--el-text-color-secondary);
    font-size: 11px;
  }
  .quick-result-heading h2 {
    font-size: 20px;
    font-weight: 600;
    margin-top: 5px;
  }
  .result-time {
    color: var(--el-text-color-placeholder);
    font-size: 12px;
  }
  .quick-labels {
    margin-top: 10px;
  }
  .quick-labels > div {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 0;
    border-bottom: 1px solid var(--el-border-color-lighter);
    font-size: 14px;
  }
  .quick-labels strong {
    overflow-wrap: anywhere;
    font-weight: 500;
  }
  .quick-labels span {
    color: var(--el-color-primary);
  }
  .quick-details {
    margin-top: 12px;
    border: 0;
  }
  .quick-details :deep(.el-collapse-item__header) {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .quick-details p,
  .no-target-tip {
    font-size: 12px;
    line-height: 1.8;
    color: var(--el-text-color-secondary);
    margin-top: 10px;
  }
  .detail-coordinates {
    display: flex;
    flex-direction: column;
    gap: 4px;
    margin-top: 12px;
    font-size: 12px;
  }
  .quick-dock {
    max-height: 48dvh;
    overflow-y: auto;
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    z-index: 40;
    padding: 12px 16px max(12px, env(safe-area-inset-bottom, 0px));
    background: var(--el-bg-color);
    border-top: 1px solid var(--el-border-color-lighter);
    box-shadow: 0 -8px 30px #35455c08;
  }
  .quick-dock .primary-action {
    width: 100%;
    min-height: 54px;
    font-size: 17px;
    font-weight: 500;
    border-radius: 16px;
    gap: 8px;
    margin: 0;
  }
  .quick-dock :deep(.primary-action > span) {
    gap: 8px;
  }
  .dock-secondary {
    flex-wrap: wrap;
    display: flex;
    justify-content: center;
    gap: 28px;
    padding-top: 8px;
  }
  .dock-secondary > span {
    align-self: center;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .dock-secondary button,
  .dock-text {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-height: 36px;
    color: var(--el-text-color-secondary);
    border: 0;
    background: transparent;
    font-size: 13px;
  }
  .dock-text {
    width: 100%;
    margin-top: 4px;
  }
  .quick-dock > p {
    font-size: 11px;
    color: var(--el-text-color-secondary);
    text-align: center;
    margin: 10px 0 2px;
  }
  .model-drawer-content {
    max-height: 62dvh;
    overflow-y: auto;
  }
  .model-picker-heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }
  .model-picker-heading p {
    font-size: 12px;
    line-height: 1.7;
    color: var(--el-text-color-secondary);
  }
  .model-choices {
    display: grid;
    gap: 10px;
    margin-bottom: 16px;
  }
  .model-choice {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    width: 100%;
    text-align: left;
    padding: 14px;
    border-radius: 12px;
    border: 1px solid var(--el-border-color-light);
    background: var(--el-bg-color);
  }
  .model-choice > span {
    min-width: 0;
  }
  .model-choice strong {
    display: block;
    overflow-wrap: anywhere;
    font-size: 14px;
    font-weight: 500;
    line-height: 1.6;
  }
  .model-choice small {
    display: block;
    font-size: 11px;
    color: var(--el-text-color-secondary);
    margin-top: 4px;
  }
  .model-choice.selected {
    border-color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
  }
  .model-choice > .el-icon {
    color: var(--el-color-primary);
    flex-shrink: 0;
    font-size: 20px;
  }
  .model-drawer-content :deep(.el-collapse-item__content p) {
    color: var(--el-text-color-secondary);
    font-size: 12px;
    line-height: 1.8;
  }
  .confirm-model {
    width: 100%;
    min-height: 48px;
    border-radius: 12px;
  }
  @media (orientation: landscape) and (height <= 600px) {
    .capture-stage {
      height: 50dvh;
      min-height: 200px;
    }
    .quick-header {
      margin-bottom: 10px;
    }
    .quick-dock {
      padding-top: 8px;
    }
    .quick-dock .primary-action {
      min-height: 44px;
    }
  }
  @media (orientation: portrait) and (height <= 740px) {
    .capture-stage.is-result {
      height: 22dvh;
      min-height: 130px;
    }
    .quick-header {
      margin-bottom: 12px;
    }
    .quick-result {
      padding: 12px;
    }
    .recipe-options {
      margin-top: 4px;
      margin-bottom: 6px;
    }
  }
</style>
