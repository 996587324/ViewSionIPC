<template>
  <section
    ref="inspectionCard"
    class="photo-inspection art-card"
    aria-labelledby="photo-inspection-title"
  >
    <header class="inspection-header">
      <div
        ><span class="section-kicker">现场快速检测</span
        ><h2 id="photo-inspection-title">拍照检测</h2
        ><p>拍摄清晰的目标图片，使用你的模型验证识别效果。</p></div
      >
      <div class="inspection-header-actions">
        <span class="inspection-agent-settings">
          <AgentProviderSettings
            :disabled="busy || cameraOpen"
            @saved="scopeControl?.loadReviewTarget()"
          />
        </span>
        <PhotoInferenceLog :list-logs="listLogs" :storage-error="storageError" />
      </div>
    </header>

    <InspectionUpload :upload="result?.upload" :verdict="result?.verdict" @release="clear" />
    <div class="inspection-layout" :class="{ 'has-result': result }">
      <div class="inspection-controls" :inert="!!result?.upload">
        <InspectionScopeControl
          ref="scopeControl"
          :controller="inspection"
          :account-key="accountKey"
        />
        <RecipeRunPanel :controller="inspection" />
        <label class="field-title" for="photo-model">检测模型</label>
        <div class="model-field">
          <ElSelect
            id="photo-model"
            v-model="modelRef"
            placeholder="请选择本次检测模型"
            filterable
            :loading="loadingModels"
            :disabled="busy || !!recipe"
            @change="changedModel"
          >
            <ElOption
              v-for="model in models"
              :key="model.ref"
              :value="model.ref"
              :label="model.name"
              ><span>{{ model.name }}</span
              ><small class="model-format">{{ model.format.toUpperCase() }}</small></ElOption
            >
          </ElSelect>
          <ElButton :loading="loadingModels" aria-label="刷新检测模型" @click="loadModels"
            ><ElIcon><Refresh /></ElIcon
          ></ElButton>
        </div>
        <p v-if="!loadingModels && !models.length" class="field-hint"
          >暂无可用业务模型，请先在平台训练或导出模型。</p
        >

        <div class="source-actions">
          <ElButton type="primary" plain :disabled="busy || openingCamera" @click="openPhotoCamera"
            ><ElIcon><Camera /></ElIcon> 拍照</ElButton
          >
          <ElButton :disabled="busy || openingCamera" @click="albumInput?.click()"
            ><ElIcon><Picture /></ElIcon> 相册</ElButton
          >
          <ElButton
            :disabled="!cameraSupported || busy || openingCamera"
            :loading="openingCamera"
            @click="startCamera"
            ><ElIcon><VideoCamera /></ElIcon> 实时取景</ElButton
          >
        </div>
        <input
          ref="cameraInput"
          class="file-input"
          type="file"
          accept="image/*"
          capture="environment"
          aria-label="使用相机拍照"
          @change="chooseFile"
        />
        <input
          ref="albumInput"
          class="file-input"
          type="file"
          accept="image/*"
          aria-label="从相册选择图片"
          @change="chooseFile"
        />
        <p v-if="!cameraSupported" class="field-hint"
          >实时取景将在受信任的HTTPS入口就绪后可用；现在可使用拍照或相册。</p
        >

        <ElCollapse v-if="!recipe" class="advanced-settings">
          <ElCollapseItem title="高级设置与拍摄提示" name="settings">
            <label class="field-title">置信度阈值 {{ confidence.toFixed(2) }}</label>
            <ElSlider
              v-model="confidence"
              :min="0.05"
              :max="0.95"
              :step="0.05"
              :disabled="busy"
              @change="changedModel"
            />
            <p class="field-hint"
              >靠近目标、保持文字清晰，避免反光。ROI训练模型需保持相近拍摄范围。上传照片保留原分辨率，页面显示缩略图；相机取景截图按实际视频分辨率处理。</p
            >
          </ElCollapseItem>
        </ElCollapse>
        <ElAlert
          v-if="error"
          :title="typeof error === 'string' ? error : '请求失败，请检查图片或模型设置'"
          type="error"
          :closable="false"
          show-icon
        />

        <ElSwitch
          v-model="autoDetect"
          :disabled="busy || openingCamera"
          active-text="选图 / 拍摄后自动检测"
        />
        <div class="detect-actions">
          <ElButton
            v-if="!busy"
            type="primary"
            size="large"
            :disabled="!photo || !modelRef || cameraOpen"
            @click="predict"
            ><ElIcon><Aim /></ElIcon> 开始检测</ElButton
          >
          <ElButton v-else size="large" @click="cancel">取消本次检测</ElButton>
          <ElButton v-if="photo && !busy" size="large" @click="clear">清除图片</ElButton>
        </div>
        <div v-if="busy" class="processing-status" role="status"
          ><span>{{ stage }}</span
          ><ElProgress v-if="progress" :percentage="progress" :show-text="false"
        /></div>
        <p class="privacy-note">图片仅发送至本平台进行检测，不会自动加入训练数据集。</p>
      </div>

      <div class="inspection-preview">
        <div v-if="cameraOpen" class="viewfinder">
          <div class="inspection-picture-row">
            <InspectionLabelOverlay v-if="continuous && frameCount" :result="result" />
            <div class="inspection-media">
              <video ref="video" autoplay muted playsinline aria-label="实时相机画面" />
              <ElImage
                v-if="continuous && frameCount && result"
                class="live-inspection-frame"
                :src="result.annotated_image"
                fit="contain"
              />
            </div>
          </div>
          <div class="viewfinder-actions"
            ><ElButton
              v-if="!continuous"
              type="primary"
              size="large"
              :disabled="busy || openingCamera"
              @click="captureAndDetect"
              >拍摄当前画面</ElButton
            ><ElButton v-if="continuous" type="danger" size="large" @click="stopContinuous"
              >停止连续识别</ElButton
            >
            <ElButton v-else size="large" :disabled="busy || openingCamera" @click="startContinuous"
              >开启连续识别</ElButton
            >
            <ElButton size="large" @click="stopCamera">关闭相机</ElButton></div
          >
          <p v-if="continuous" class="field-hint"
            >已处理 {{ frameCount }} 帧 ·
            {{ frameCount ? '画面为最近完成检测的帧' : '正在等待检测结果' }}</p
          >
          <p v-else class="field-hint"
            >拍摄后冻结画面；开启自动检测时直接识别，结果框与当前照片对应。</p
          >
        </div>
        <template v-else-if="preview">
          <div class="preview-toolbar"
            ><span>{{ photo?.width }} × {{ photo?.height }} 像素</span
            ><ElSwitch v-if="result" v-model="showBoxes" active-text="显示标注"
          /></div>
          <div class="inspection-picture-row inspection-still">
            <InspectionLabelOverlay v-if="showBoxes" :result="result" />
            <div class="inspection-media">
              <ElImage
                class="inspection-image"
                :src="displayImage"
                :preview-src-list="[displayImage]"
                fit="contain"
                hide-on-click-modal
                :preview-teleported="true"
                ><template #error><p>预览失败，请重新选择照片</p></template></ElImage
              >
            </div>
          </div>
          <p class="field-hint">点击图片可放大查看细节。</p>
        </template>
        <div v-else class="photo-placeholder"
          ><div class="placeholder-icon"
            ><ElIcon><Camera /></ElIcon></div
          ><h3>对准目标，拍一张试试</h3><p>支持手机拍照、相册图片和实时取景拍摄</p
          ><span>建议先选择模型，再拍摄目标局部</span></div
        >
      </div>

      <section v-if="result" ref="resultsSection" class="inspection-results" aria-live="polite">
        <div class="result-heading"
          ><div
            ><h3>{{ inspectionTitle }}</h3
            ><p>{{ result.model.name }} · 推理 {{ result.duration_ms }} ms</p>
            <p v-if="restoredAt">上次检测 · {{ new Date(restoredAt).toLocaleString() }}</p></div
          ><div class="result-actions"
            ><ElButton v-if="!result.upload" type="primary" @click="openPhotoCamera"
              >再拍一张</ElButton
            ><ElButton @click="downloadResult"
              ><ElIcon><Download /></ElIcon> 保存结果图</ElButton
            ></div
          ></div
        >
        <ElAlert
          v-if="!result.detections.length"
          title="未检出不代表产品合格。请检查模型、拍摄范围、图片清晰度和置信度阈值。"
          type="warning"
          :closable="false"
        />
        <div class="detection-cards"
          ><article v-for="(item, index) in result.detections" :key="index" class="detection-card"
            ><div
              ><strong>{{ item.label }}</strong
              ><span>{{ (item.confidence * 100).toFixed(1) }}%</span></div
            ><dl
              ><div
                ><dt>X</dt><dd>{{ pixel(item.x) }}</dd></div
              ><div
                ><dt>Y</dt><dd>{{ pixel(item.y) }}</dd></div
              ><div
                ><dt>W</dt><dd>{{ pixel(item.width) }}</dd></div
              ><div
                ><dt>H</dt><dd>{{ pixel(item.height) }}</dd></div
              ></dl
            ><p v-if="item.text" class="field-hint"
              >YOLO 原类别 {{ item.model_label || item.label }}；OCR
              {{ item.text.text || '未读出' }}（{{
                (item.text.confidence * 100).toFixed(1)
              }}%）。类别仅在实际文字精确匹配时更新。</p
            ></article
          ></div
        >
        <RecipeDetectionResult
          :result="result"
          :busy="busy"
          :read-only="!!restoredAt"
          @select-group="chooseLocalGroup"
        />
        <p v-if="!result.recipe" class="field-hint"
          >坐标对应转正后的检测图（{{ result.image_width }} ×
          {{
            result.image_height
          }}）；X/Y为左上角，W/H为宽高，单位为像素。当前是模型识别结果，不作产品OK/NG判定。</p
        >
      </section>
    </div>
  </section>
</template>

<script setup>
  import { computed, onMounted, ref, watch, nextTick } from 'vue'
  import { saveAs } from 'file-saver'
  import { Camera, Picture, VideoCamera, Refresh, Aim, Download } from '@element-plus/icons-vue'
  import { usePhotoInspection } from '../../composables/usePhotoInspection'
  import RecipeRunPanel from '../RecipeRunPanel.vue'
  import RecipeDetectionResult from '../RecipeDetectionResult.vue'
  import InspectionLabelOverlay from '../InspectionLabelOverlay.vue'
  import InspectionScopeControl from '../InspectionScopeControl.vue'
  import AgentProviderSettings from '../AgentProviderSettings.vue'
  import PhotoInferenceLog from '../PhotoInferenceLog.vue'
  import InspectionUpload from '../InspectionUpload.vue'
  import { inspectionImageBlob } from '../../utils/inspectionImage.mjs'
  const props = defineProps({ accountKey: { type: String, default: 'current' } })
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
    continuous,
    frameCount,
    loadModels,
    selectFile,
    beginCapture,
    startCamera,
    stopCamera,
    startContinuous,
    stopContinuous,
    capture,
    predict,
    cancel,
    clear,
    changedModel
  } = inspection
  const cameraInput = ref(null),
    albumInput = ref(null),
    showBoxes = ref(true),
    autoDetect = ref(true)
  const cameraSupported = Boolean(
    globalThis.isSecureContext && globalThis.navigator?.mediaDevices?.getUserMedia
  )
  const displayImage = computed(() =>
    result.value && showBoxes.value ? result.value.annotated_image : preview.value
  )
  const inspectionTitle = computed(() => {
    const output = result.value
    if (output?.ai_review)
      return `${output.inspection_scope?.matched_group || '局部组'} · ${output.verdict}`
    if (output?.inspection_scope?.mode === 'local_group')
      return `${output.inspection_scope.matched_group || '组别待确认'} · ${output.verdict === 'OK' ? '本组通过' : output.verdict === 'NG' ? '本组 NG' : '待复核'}`
    return output?.detections.length ? `检出 ${output.detections.length} 个目标` : '未检出目标'
  })
  const pixel = (value) => Number(value).toFixed(1)
  const resultsSection = ref(null)
  const inspectionCard = ref(null)
  watch(photo, async (image) => {
    if (image && !restoredAt.value && window.matchMedia('(max-width: 900px)').matches) {
      await nextTick()
      inspectionCard.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  })
  function openPhotoCamera() {
    if (!cameraInput.value) return
    beginCapture()
    cameraInput.value.click()
  }
  async function chooseFile(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file) {
      const prepared = await selectFile(file)
      if (prepared && autoDetect.value && !document.hidden) await predict()
    }
  }
  async function captureAndDetect() {
    const prepared = await capture()
    if (prepared && autoDetect.value && !document.hidden) await predict()
  }
  async function downloadResult() {
    try {
      saveAs(await inspectionImageBlob(result.value), `检测结果_${Date.now()}.jpg`)
    } catch {
      error.value = '结果图保存失败，请重试'
    }
  }
  watch(result, async (output) => {
    showBoxes.value = true
    if (output && !restoredAt.value && window.matchMedia('(max-width: 900px)').matches) {
      await nextTick()
      resultsSection.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  })
  onMounted(loadModels)
</script>

<style scoped>
  .photo-inspection {
    scroll-margin-top: 112px;
    padding: 24px;
    margin-bottom: 20px;
  }
  .inspection-header,
  .result-heading {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
    margin-bottom: 24px;
  }
  .section-kicker {
    color: var(--el-color-primary);
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 1px;
  }
  h2 {
    margin: 6px 0 8px;
    font-size: 24px;
    font-weight: 600;
  }
  h3 {
    font-size: 17px;
    font-weight: 600;
  }
  p {
    color: var(--el-text-color-secondary);
    font-size: 13px;
    line-height: 1.7;
  }
  .inspection-header-actions {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .inspection-agent-settings:empty {
    display: none;
  }
  .inspection-layout {
    /* 限定工位工作区高度，避免设置表单把预览撑成长空白。 */
    --stage-height: clamp(480px, calc(100dvh - 420px), 920px);
    display: grid;
    grid-template-columns: minmax(280px, 320px) minmax(0, 1fr);
    align-items: start;
    gap: 20px;
  }
  .inspection-controls,
  .inspection-preview {
    min-width: 0;
  }
  .inspection-controls {
    max-height: var(--stage-height);
    overflow-y: auto;
    scrollbar-gutter: stable;
    padding-right: 8px;
  }
  .inspection-controls :deep(.recipe-run-panel) {
    margin-top: 0;
    padding: 12px;
    gap: 8px;
  }
  .field-title {
    display: block;
    font-size: 14px;
    font-weight: 500;
    margin-bottom: 10px;
  }
  .model-field {
    display: flex;
    gap: 8px;
  }
  .model-field .el-select {
    flex: 1;
    min-width: 0;
  }
  .model-format {
    margin-left: 10px;
    color: var(--el-text-color-secondary);
  }
  .source-actions {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
    margin: 18px 0 10px;
  }
  .source-actions .el-button,
  .detect-actions .el-button,
  .viewfinder-actions .el-button {
    margin: 0;
    min-height: 44px;
  }
  .source-actions :deep(.el-button > span) {
    gap: 5px;
  }
  .file-input {
    display: none;
  }
  .field-hint {
    font-size: 12px;
    margin: 10px 0;
    overflow-wrap: anywhere;
  }
  .advanced-settings {
    margin: 18px 0;
  }
  .detect-actions {
    display: flex;
    gap: 10px;
    margin-top: 22px;
  }
  .detect-actions .el-button:first-child {
    flex: 1;
  }
  .privacy-note {
    font-size: 12px;
    margin-top: 12px;
  }
  .processing-status {
    margin-top: 12px;
    font-size: 13px;
    color: var(--el-color-primary);
  }
  .processing-status .el-progress {
    margin-top: 8px;
  }
  .inspection-preview {
    display: flex;
    flex-direction: column;
    height: var(--stage-height);
    border: 1px solid var(--el-border-color-lighter);
    background: var(--el-fill-color-lighter);
    border-radius: 12px;
    padding: 12px;
  }
  .photo-placeholder {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    min-height: 290px;
    flex: 1;
    text-align: center;
    gap: 8px;
  }
  .placeholder-icon {
    display: grid;
    place-items: center;
    width: 64px;
    height: 64px;
    border-radius: 20px;
    background: var(--el-color-primary-light-9);
    color: var(--el-color-primary);
    font-size: 30px;
    margin-bottom: 8px;
  }
  .photo-placeholder span {
    color: var(--el-text-color-placeholder);
    font-size: 12px;
  }
  .preview-toolbar {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
    margin-bottom: 10px;
    flex-wrap: wrap;
  }
  .inspection-image {
    display: block;
    flex: 1;
    min-height: 0;
    width: 100%;
    height: 100%;
  }
  .inspection-picture-row {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    flex: 1;
    min-height: 0;
  }
  .inspection-picture-row :deep(.inspection-label-overlay) {
    width: clamp(160px, 28%, 280px);
    max-height: 100%;
    margin-top: 0;
  }
  .inspection-media {
    position: relative;
    flex: 1;
    min-height: 0;
    width: 100%;
    height: 100%;
    min-width: 0;
  }
  .live-inspection-frame {
    position: absolute;
    inset: 0;
    background: #151c24;
  }
  .inspection-preview > .field-hint {
    margin-bottom: 0;
    flex-shrink: 0;
  }
  .viewfinder {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
  }
  .viewfinder video {
    display: block;
    flex: 1;
    min-height: 0;
    width: 100%;
    height: 100%;
    object-fit: contain;
    background: #151c24;
    border-radius: 8px;
  }
  .viewfinder-actions {
    display: flex;
    gap: 10px;
    justify-content: center;
    flex-wrap: wrap;
    margin-top: 14px;
  }
  .inspection-results {
    grid-column: 1 / -1;
    scroll-margin-top: 112px;
    border-top: 1px solid var(--el-border-color-lighter);
    padding-top: 22px;
    margin-top: 0;
  }
  .result-heading {
    align-items: center;
    margin-bottom: 16px;
  }
  .result-actions {
    display: flex;
    gap: 8px;
    flex-shrink: 0;
  }
  .result-actions .el-button {
    margin: 0;
  }
  .result-heading p {
    margin-top: 5px;
    overflow-wrap: anywhere;
  }
  .detection-cards {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 12px;
    margin-top: 16px;
  }
  .detection-card {
    border: 1px solid var(--el-border-color-light);
    border-radius: 10px;
    padding: 14px;
    min-width: 0;
  }
  .detection-card > div {
    display: flex;
    justify-content: space-between;
    gap: 12px;
  }
  .detection-card strong {
    overflow-wrap: anywhere;
  }
  .detection-card span {
    color: var(--el-color-primary);
    white-space: nowrap;
  }
  dl {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 8px;
    margin-top: 14px;
  }
  dt {
    font-size: 11px;
    color: var(--el-text-color-secondary);
  }
  dd {
    margin: 4px 0 0;
    font-size: 13px;
  }
  @media (width >= 1600px) {
    .inspection-layout.has-result {
      grid-template-columns: 300px minmax(0, 1fr) 340px;
    }
    .has-result .inspection-results {
      grid-column: auto;
      max-height: var(--stage-height);
      overflow-y: auto;
      scrollbar-gutter: stable;
      border-top: 0;
      border-left: 1px solid var(--el-border-color-lighter);
      padding: 0 0 0 16px;
    }
    .has-result .result-heading {
      flex-wrap: wrap;
      gap: 12px;
    }
    .has-result .result-actions {
      width: 100%;
    }
    .has-result .result-actions .el-button {
      flex: 1;
    }
    .has-result .detection-cards {
      grid-template-columns: 1fr;
    }
  }
  @media (width <= 900px) {
    .inspection-layout {
      grid-template-columns: 1fr;
      gap: 18px;
    }
    .inspection-controls {
      max-height: none;
      overflow: visible;
      padding-right: 0;
    }
  }
  @media (width <= 640px) {
    .photo-inspection {
      padding: 16px;
      margin-bottom: 14px;
    }
    .inspection-header {
      margin-bottom: 20px;
    }
    h2 {
      font-size: 22px;
    }
    .inspection-preview {
      padding: 12px;
    }
    .photo-placeholder {
      min-height: 180px;
    }
    .inspection-still {
      height: 310px;
      max-height: 55dvh;
    }
    .inspection-picture-row :deep(.inspection-label-overlay) {
      width: 36%;
      min-width: 105px;
    }
    .result-heading {
      flex-wrap: wrap;
    }
    .result-actions {
      width: 100%;
    }
    .result-heading .el-button {
      flex: 1;
      min-height: 44px;
      margin: 0;
    }
    .detection-cards {
      grid-template-columns: 1fr;
    }
    .source-actions {
      gap: 6px;
    }
    .source-actions .el-button {
      padding: 10px 6px;
      font-size: 13px;
    }
  }
</style>
