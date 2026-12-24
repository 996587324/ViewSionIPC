import { ref, watch, nextTick, onMounted, onUnmounted, onDeactivated } from 'vue'
import api from '../utils/api'
import { preparePhoto, canvasPhoto } from '../utils/mobileImage.mjs'
import { inspectImageFile } from '../utils/imageUpload.mjs'
import { photoInspectionStorage } from '../utils/photoInspectionStorage.mjs'

/** 相机和请求具有独立生命周期；旧图片的响应不能覆盖新图片。 */
export function usePhotoInspection({
  transport = api,
  accountKey,
  storage = accountKey ? photoInspectionStorage(accountKey) : null,
  mediaDevices = globalThis.navigator?.mediaDevices,
  prepareImage = preparePhoto,
  prepareRecipeImage,
  captureFrame = canvasPhoto,
  setTimer = (fn, delay) => setTimeout(fn, delay),
  clearTimer = (timer) => clearTimeout(timer),
  now = () => Date.now()
} = {}) {
  const models = ref([]),
    modelRef = ref(''),
    confidence = ref(0.35)
  const photo = ref(null),
    preview = ref(''),
    result = ref(null),
    error = ref(''),
    restoredAt = ref(''),
    storageError = ref('')
  const recipe = ref(null),
    cropOverrides = ref(null),
    recipeConfirmOpen = ref(false),
    labelSize = ref('large'),
    boardSelection = ref(null),
    reviewEveryPhoto = ref(false),
    inspectionMode = ref('whole_board'),
    localGroupName = ref(''),
    localGroupPreset = ref(''),
    aiReviewTarget = ref(null)
  const busy = ref(false),
    progress = ref(0),
    stage = ref(''),
    loadingModels = ref(false)
  const video = ref(null),
    cameraOpen = ref(false),
    openingCamera = ref(false)
  const continuous = ref(false),
    streamingFrame = ref(false),
    frameCount = ref(0),
    detectionFps = ref(0),
    lastDetectedAt = ref('')
  let loopVersion = 0,
    loopTimer,
    livePending = false,
    liveStarted = 0
  const frameInterval = 1000
  let stream,
    request,
    cameraVersion = 0,
    version = 0,
    inputVersion = 0,
    disposed = false

  // 配方变化时取消旧请求并清除本张临时区域，防止沿用上一配方的结果。
  function resetRecipeRun() {
    cancel()
    recipeConfirmOpen.value = false
    cropOverrides.value = null
    localGroupName.value = ''
    aiReviewTarget.value = null
    if (!restoredAt.value && !result.value?.upload) result.value = null
    error.value = ''
  }
  watch(
    recipe,
    () => {
      localGroupPreset.value = ''
      resetRecipeRun()
    },
    { deep: true, flush: 'sync' }
  )
  watch(inspectionMode, resetRecipeRun, { flush: 'sync' })
  watch(
    localGroupPreset,
    () => {
      cancel()
      localGroupName.value = ''
      if (!restoredAt.value && !result.value?.upload) result.value = null
      error.value = ''
    },
    { flush: 'sync' }
  )

  async function loadModels() {
    loadingModels.value = true
    try {
      const available = await transport.get('/visual-debug/models')
      if (disposed) return
      models.value = available
      const previous = modelRef.value
      if (!available.some((model) => model.ref === modelRef.value)) modelRef.value = ''
      if (available.length === 1) modelRef.value = available[0].ref
      // 已绑定配方不能因列表刷新而切换到另一模型；不可用时由后端明确报错。
      if (recipe.value) modelRef.value = recipe.value.settings.model_ref
      if (previous !== modelRef.value) changedModel()
    } catch (cause) {
      error.value = cause.response?.data?.detail || '模型列表加载失败，请刷新重试'
    } finally {
      loadingModels.value = false
    }
  }
  function cancel() {
    continuous.value = false
    loopVersion++
    clearTimer(loopTimer)
    streamingFrame.value = false
    version++
    request?.abort()
    request = null
    busy.value = false
    stage.value = ''
    progress.value = 0
  }
  function stopCamera() {
    if (continuous.value) cancel()
    cameraVersion++
    stream?.getTracks().forEach((track) => track.stop())
    stream = null
    if (video.value) video.value.srcObject = null
    cameraOpen.value = false
    openingCamera.value = false
  }
  function releasePreview() {
    if (preview.value?.startsWith('blob:')) URL.revokeObjectURL(preview.value)
    preview.value = ''
  }
  function saveLocally(operation, failure) {
    void operation.catch(() => {
      storageError.value = failure
    })
  }
  function discardLatest() {
    inputVersion++
    restoredAt.value = ''
    result.value = null
    photo.value = null
    cropOverrides.value = null
    recipeConfirmOpen.value = false
    localGroupName.value = ''
    releasePreview()
    if (storage) saveLocally(storage.clearLatest(), '浏览器未能清除上一张结果的缓存。')
  }
  async function restoreLatest() {
    if (!storage) return
    const token = inputVersion
    try {
      const snapshot = await storage.loadLatest()
      if (!snapshot || disposed || token !== inputVersion || photo.value) return
      preview.value = URL.createObjectURL(snapshot.photo.file)
      photo.value = snapshot.photo
      restoredAt.value = snapshot.at
      result.value = snapshot.result
    } catch {
      storageError.value = '无法从浏览器读取上一次的检测结果。'
    }
  }
  function inferenceContext(source) {
    return {
      source,
      mode: recipe.value ? inspectionMode.value : 'detection',
      modelRef: modelRef.value,
      modelName:
        recipe.value?.model?.name || models.value.find((m) => m.ref === modelRef.value)?.name,
      recipeName: recipe.value?.name,
      recipeVersion: recipe.value?.version
    }
  }
  function recordInference(context, output, image, failure) {
    if (!storage) return
    const at = new Date(now()).toISOString()
    const details =
      output &&
      JSON.parse(
        JSON.stringify(output, (key, value) => {
          if (key === 'ticket' || (typeof value === 'string' && value.startsWith('data:image/')))
            return undefined
          return value
        })
      )
    saveLocally(
      storage.addLog({ ...context, at, result: details, error: failure }),
      '有推理日志未能写入浏览器，请检查本地存储空间。'
    )
    if (image && output) {
      const { file, width, height } = image
      saveLocally(
        storage.saveLatest({
          at,
          photo: { file, width, height },
          result: JSON.parse(JSON.stringify(output))
        }),
        '浏览器未能保存上一次结果的缓存，请检查本地存储空间。'
      )
    }
  }
  function beginCapture() {
    if (result.value?.upload) return
    cancel()
    discardLatest()
    error.value = ''
  }
  async function selectFile(file) {
    if (result.value?.upload) return
    cancel()
    stopCamera()
    error.value = ''
    const token = version
    busy.value = true
    stage.value = '正在整理照片…'
    try {
      let prepared
      if (recipe.value && prepareRecipeImage) prepared = await prepareRecipeImage(file)
      else {
        // 原始照片由后端准备；手机只读取文件头并展示缩略图，不展开大画布。
        if (prepareImage === preparePhoto) {
          const policy = await transport.get('/visual-debug/image-policy')
          await inspectImageFile(file, policy)
          const body = new FormData()
          body.append('file', file)
          const frame = await transport.post('/visual-debug/frames', body, {
            timeout: 120000,
            headers: { 'Content-Type': 'multipart/form-data' }
          })
          prepared = {
            file,
            width: frame.width,
            height: frame.height,
            frameId: frame.id,
            previewUrl: `${transport.defaults.baseURL}/visual-debug/frames/${frame.id}/preview`
          }
        } else prepared = await prepareImage(file)
      }
      if (disposed || token !== version) return
      const imageUrl = prepared.previewUrl || URL.createObjectURL(prepared.file)
      discardLatest()
      photo.value = prepared
      preview.value = imageUrl
      return prepared
    } catch (cause) {
      if (token === version)
        error.value =
          typeof cause.response?.data?.detail === 'string'
            ? cause.response.data.detail
            : cause.message
    } finally {
      if (token === version) {
        busy.value = false
        stage.value = ''
      }
    }
  }
  async function startCamera() {
    if (result.value?.upload) return
    stopCamera()
    frameCount.value = 0
    detectionFps.value = 0
    lastDetectedAt.value = ''
    error.value = ''
    if (!globalThis.isSecureContext || !mediaDevices?.getUserMedia) {
      error.value = '实时取景需要受信任的HTTPS地址，请先使用拍照或相册入口。'
      return
    }
    cancel()
    openingCamera.value = true
    const token = cameraVersion
    try {
      const acquired = await mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1920 },
          height: { ideal: 1080 }
        },
        audio: false
      })
      if (disposed || token !== cameraVersion) {
        acquired.getTracks().forEach((track) => track.stop())
        return
      }
      stream = acquired
      cameraOpen.value = true
      await nextTick()
      if (!video.value || token !== cameraVersion) {
        stopCamera()
        return
      }
      video.value.srcObject = stream
      await video.value.play()
    } catch (cause) {
      if (token !== cameraVersion || disposed) return
      stopCamera()
      error.value =
        cause.name === 'NotAllowedError'
          ? '相机权限未开启，请在浏览器设置中允许相机，或改用相册。'
          : '无法打开相机，请确认未被其他应用占用，或改用拍照入口。'
    } finally {
      if (token === cameraVersion) openingCamera.value = false
    }
  }
  async function capture() {
    if (!video.value?.videoWidth) {
      error.value = '相机画面尚未就绪，请稍后拍摄'
      return
    }
    beginCapture()
    busy.value = true
    stage.value = '正在保存当前画面…'
    const token = version
    try {
      const prepared = await captureFrame(
        video.value,
        video.value.videoWidth,
        video.value.videoHeight,
        recipe.value ? 20000 : 2560
      )
      if (disposed || token !== version) return
      photo.value = prepared
      preview.value = URL.createObjectURL(prepared.file)
      stopCamera()
      return prepared
    } catch (cause) {
      if (token === version)
        error.value =
          typeof cause.response?.data?.detail === 'string'
            ? cause.response.data.detail
            : cause.message
    } finally {
      if (token === version) {
        busy.value = false
        stage.value = ''
      }
    }
  }
  function appendRecipeRun(body, { live = false, reviewTarget } = {}) {
    if (!recipe.value) return
    const local = inspectionMode.value === 'local_group'
    let scope = live ? {} : cropOverrides.value
    if (local) {
      const preset =
        localGroupPreset.value ||
        (live ? recipe.value.settings.crops.find((crop) => crop.sequence)?.name : '')
      scope = preset ? { local_group_preset: preset } : { local_group_name: localGroupName.value }
    }
    body.append(
      'recipe_run',
      JSON.stringify({
        recipe_id: recipe.value.id,
        ...(live && recipe.value.revision && { expected_revision: recipe.value.revision }),
        inspection_mode: inspectionMode.value,
        ...scope,
        ...(reviewTarget && { ai_review: reviewTarget }),
        label_size: labelSize.value
      })
    )
  }
  async function predict() {
    if (result.value?.upload) return
    if (boardSelection.value?.code && !recipe.value) {
      error.value = '已选择板型，请先选择对应配方后检测'
      return
    }
    if (!photo.value || !modelRef.value || busy.value) return
    const settings = recipe.value?.settings
    // 百分比区域交给服务端按本张尺寸换算；自动对齐同样直接执行。
    // 固定像素配方遇到不同尺寸仍需调整，不能把参考坐标直接套到新图。
    const pixelSizeChanged =
      settings?.geometry_mode === 'pixel' &&
      (photo.value.width !== settings.image_width || photo.value.height !== settings.image_height)
    if (
      recipe.value &&
      inspectionMode.value === 'whole_board' &&
      !cropOverrides.value &&
      (reviewEveryPhoto.value || (pixelSizeChanged && !settings?.alignment?.enabled))
    ) {
      recipeConfirmOpen.value = true
      return
    }
    cancel()
    error.value = ''
    restoredAt.value = ''
    result.value = null
    busy.value = true
    stage.value = '正在上传并检测…'
    request = new AbortController()
    const token = version
    const reviewTarget = recipe.value && aiReviewTarget.value
    const context = inferenceContext('photo')
    const signal = request.signal
    const body = new FormData()
    if (photo.value.frameId) body.append('prepared_frame_id', photo.value.frameId)
    else body.append('file', photo.value.file)
    appendRecipeRun(body, { reviewTarget })
    try {
      const output = await transport.post('/visual-debug/photo', body, {
        params: {
          model_ref: modelRef.value,
          confidence: confidence.value,
          label_size: labelSize.value
        },
        signal,
        timeout: 120000,
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (event) => {
          if (token !== version) return
          progress.value = event.total
            ? Math.min(100, Math.round((event.loaded * 100) / event.total))
            : 0
          if (progress.value === 100) stage.value = '图片已上传，正在检测…'
        }
      })
      if (disposed || token !== version) return
      const final = reviewTarget ? await finishAiReview(output, signal) : output
      if (!disposed && token === version) {
        result.value = final
        recordInference(context, final, photo.value)
      }
    } catch (cause) {
      if (token === version && cause.code !== 'ERR_CANCELED') {
        const detail = cause.response?.data?.detail
        error.value =
          (reviewTarget ? 'NG · ' : '') +
          (typeof detail === 'string' ? detail : '检测失败，请检查网络或稍后重试；照片仍保留。')
        recordInference(context, null, null, error.value)
      }
    } finally {
      if (token === version) {
        busy.value = false
        stage.value = ''
        request = null
      }
    }
  }
  async function finishAiReview(output, signal) {
    const initial = output.ai_review
    const unresolvedChecks = output.label_checks?.map((item) =>
      item.verdict === 'OK' ? { ...item, verdict: 'NG', reason: 'AI 复核未确认' } : item
    )
    const failed = (reason) => ({
      ...output,
      verdict: 'NG',
      label_checks: unresolvedChecks,
      ai_review: { status: 'error', reason, base_verdict: initial?.base_verdict || output.verdict }
    })
    if (!initial) return failed('服务未返回 AI 复核信息，请确认前后端版本一致')
    if (['error', 'unresolved'].includes(initial.status))
      return { ...output, verdict: 'NG', label_checks: unresolvedChecks }
    if (initial.status !== 'pending' || !initial.ticket) return failed('服务未返回有效的复核请求')
    stage.value = '正在 AI 复核…'
    progress.value = 0
    try {
      const final = await transport.post(
        '/visual-debug/photo/review',
        { ticket: initial.ticket },
        {
          signal,
          timeout: 45000,
          suppressErrorMessage: true
        }
      )
      if (
        final?.ai_review?.base_verdict !== initial.base_verdict ||
        !['confirmed', 'disagreed', 'error'].includes(final?.ai_review?.status) ||
        (final.ai_review.status !== 'error' &&
          output.label_checks?.length &&
          final.label_checks?.length !== output.label_checks.length)
      )
        return failed('服务未返回有效的 AI 复核结果')
      const passed = final.verdict === 'OK' && final.ai_review.status === 'confirmed'
      return {
        ...output,
        verdict: passed ? 'OK' : 'NG',
        detections: final.detections ?? output.detections,
        annotated_image: final.annotated_image ?? output.annotated_image,
        reference_detections: final.reference_detections ?? output.reference_detections,
        rules: final.rules ?? output.rules,
        label_checks: final.label_checks || unresolvedChecks,
        ai_review: final.ai_review,
        upload: final.upload
      }
    } catch (cause) {
      const detail = cause.response?.data?.detail
      return failed(typeof detail === 'string' ? detail : 'AI 复核未完成，请检查网络或重新检测')
    }
  }
  function chooseLocalGroup(name) {
    if (
      busy.value ||
      restoredAt.value ||
      !result.value?.inspection_scope?.candidates?.some((c) => c.name === name)
    )
      return
    localGroupName.value = name
    return predict()
  }
  async function startContinuous() {
    if (result.value?.upload) return
    if (busy.value || openingCamera.value || continuous.value) return
    if (boardSelection.value?.code && !recipe.value) {
      error.value = '已选择板型，请先选择对应配方后检测'
      return
    }
    if (
      recipe.value &&
      inspectionMode.value === 'local_group' &&
      !localGroupPreset.value &&
      recipe.value.settings.crops.filter((crop) => crop.sequence).length !== 1
    ) {
      error.value = '连续识别需要固定检测组，请先在检测范围里选择本次检测组'
      return
    }
    if (recipe.value && inspectionMode.value === 'whole_board' && reviewEveryPhoto.value) {
      error.value = '当前启用了每张手动核对区域，请关闭该选项后再开启连续识别'
      return
    }
    if (livePending) {
      error.value = '上一帧正在结束，请稍后再开启连续识别'
      return
    }
    if (!modelRef.value) {
      error.value = '请先选择检测模型'
      return
    }
    if (!cameraOpen.value) await startCamera()
    if (disposed || document.hidden || !cameraOpen.value) return
    if (!video.value?.videoWidth) {
      error.value = '相机画面尚未就绪，请稍后开启连续识别'
      return
    }
    beginCapture()
    frameCount.value = 0
    detectionFps.value = 0
    lastDetectedAt.value = ''
    continuous.value = true
    liveStarted = now()
    const token = loopVersion
    void liveFrame(token)
  }
  async function liveFrame(token) {
    if (
      disposed ||
      document.hidden ||
      !continuous.value ||
      !cameraOpen.value ||
      token !== loopVersion ||
      livePending
    )
      return
    livePending = true
    streamingFrame.value = true
    const started = now()
    const context = inferenceContext('continuous')
    let activeRequest
    try {
      const prepared = await captureFrame(
        video.value,
        video.value.videoWidth,
        video.value.videoHeight
      )
      if (disposed || token !== loopVersion || !continuous.value) return
      const settings = recipe.value?.settings
      if (
        inspectionMode.value === 'whole_board' &&
        settings?.geometry_mode === 'pixel' &&
        !settings.alignment?.enabled &&
        (prepared.width !== settings.image_width || prepared.height !== settings.image_height)
      ) {
        continuous.value = false
        error.value = '视频尺寸与固定像素配方不同，请调整相机分辨率、采用百分比配方或改用拍照检测'
        return
      }
      activeRequest = new AbortController()
      request = activeRequest
      const body = new FormData()
      body.append('file', prepared.file)
      if (recipe.value) {
        body.append('continuous_frame', 'true')
        appendRecipeRun(body, { live: true })
      }
      const output = await transport.post('/visual-debug/photo', body, {
        params: {
          model_ref: modelRef.value,
          confidence: confidence.value,
          label_size: labelSize.value
        },
        signal: activeRequest.signal,
        timeout: 30000,
        headers: { 'Content-Type': 'multipart/form-data' }
      })
      if (recipe.value && output.annotated_image) {
        const renderedFrame = new Image()
        renderedFrame.src = output.annotated_image
        await renderedFrame.decode()
      }
      if (disposed || token !== loopVersion || !continuous.value) return
      // 仅在该帧结果返回后一起更新图片和结果，不能把旧结果画到当前视频上。
      releasePreview()
      photo.value = prepared
      preview.value = URL.createObjectURL(prepared.file)
      result.value = output
      recordInference(context, output, prepared)
      frameCount.value++
      lastDetectedAt.value = new Date().toISOString()
      detectionFps.value = Math.min(
        1000 / frameInterval,
        (frameCount.value * 1000) / Math.max(frameInterval, now() - liveStarted)
      )
    } catch (cause) {
      if (token === loopVersion) {
        continuous.value = false
        error.value =
          '连续识别已暂停：' +
          (typeof cause.response?.data?.detail === 'string'
            ? cause.response.data.detail
            : '请检查网络或模型后重新开启')
        if (activeRequest && cause.code !== 'ERR_CANCELED')
          recordInference(context, null, null, error.value)
      }
    } finally {
      livePending = false
      if (token === loopVersion) {
        streamingFrame.value = false
        if (request === activeRequest) request = null
        if (continuous.value && cameraOpen.value && !disposed && !document.hidden)
          loopTimer = setTimer(
            () => liveFrame(token),
            Math.max(0, frameInterval - (now() - started))
          )
      }
    }
  }
  function stopContinuous() {
    cancel()
  }
  function clear() {
    cancel()
    stopCamera()
    discardLatest()
    error.value = ''
  }
  function changedModel() {
    // 模型列表可能晚于照片解码返回；只中断实际推理，不能丢掉正在整理的照片。
    if (request || continuous.value) cancel()
    if (!restoredAt.value && !result.value?.upload) result.value = null
  }
  function onVisibility() {
    if (document.hidden) {
      stopCamera()
      cancel()
    }
  }
  document.addEventListener('visibilitychange', onVisibility)
  onMounted(restoreLatest)
  onDeactivated(() => {
    stopCamera()
    cancel()
  })
  onUnmounted(() => {
    disposed = true
    cancel()
    stopCamera()
    releasePreview()
    document.removeEventListener('visibilitychange', onVisibility)
  })
  return {
    models,
    recipe,
    inspectionMode,
    localGroupName,
    localGroupPreset,
    aiReviewTarget,
    chooseLocalGroup,
    boardSelection,
    reviewEveryPhoto,
    resetRecipeRun,
    cropOverrides,
    recipeConfirmOpen,
    labelSize,
    modelRef,
    confidence,
    photo,
    preview,
    result,
    restoredAt,
    storageError,
    listLogs: (before) => storage.listLogs(before),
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
    clear,
    changedModel,
    continuous,
    streamingFrame,
    frameCount,
    detectionFps,
    lastDetectedAt,
    startContinuous,
    stopContinuous
  }
}
