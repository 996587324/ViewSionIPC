import { computed, ref, watch, nextTick } from 'vue'
import { createWorkspaceSaver } from '../utils/workspaceSaver.mjs'

/**
 * 普通标注工作区的持久化适配。现场复核样本沿用独立的版本/审核接口，不写入本草稿。
 * 图片首次保存时上传原图，以后只保存资源编号及几何信息；恢复时重新生成当前平台的图片地址。
 */
export function useAnnotationWorkspace({
  state,
  enabled,
  api,
  apiFetch,
  resourceUrl,
  restore,
  dataset = () => ''
}) {
  const ready = ref(false)
  const loading = ref(false)
  const status = ref('loading')
  const error = ref('')
  const savedAt = ref('')
  const dirty = ref(false)
  const uploads = new WeakMap()
  let loadVersion = 0
  let disposed = false
  let revision = 0

  const read = () => ({
    classes: [...state.classes.value],
    images: state.images.value.map((image) => ({
      source: image,
      name: image.name,
      annotations: JSON.parse(JSON.stringify(image.annotations)),
      frame_index: image.frameIndex,
      timestamp: image.timestamp,
      split: image.split
    })),
    currentIndex: state.currentIndex.value,
    current_class: state.currentClass.value,
    tool: state.tool.value,
    selected_annotation:
      state.selected.value < (state.images.value[state.currentIndex.value]?.annotations.length ?? 0)
        ? state.selected.value
        : -1,
    draft_polygon: JSON.parse(JSON.stringify(state.polygon.value))
  })

  const ensureAsset = async (image) => {
    if (image.assetId) return image.assetId
    if (!uploads.has(image)) {
      const pending = (async () => {
        const response = await apiFetch(image.url)
        if (!response.ok) throw new Error(`读取原图失败：${image.name}`)
        const body = new FormData()
        body.append('file', await response.blob(), image.name)
        const asset = await api.post('/annotation/workspace/images', body, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 120000
        })
        image.assetId = asset.id
        return asset.id
      })()
      uploads.set(image, pending)
      pending.catch(() => uploads.delete(image))
    }
    return uploads.get(image)
  }

  const saver = createWorkspaceSaver({
    read,
    save: async (snapshot, revision) => {
      const datasetId = dataset()
      const images = []
      // 有界串行上传，避免一次导入大量帧时同时挤满网络或复制大批原图到内存。
      for (const image of snapshot.images) {
        images.push({
          asset_id: await ensureAsset(image.source),
          name: image.name,
          annotations: image.annotations,
          frame_index: image.frame_index,
          timestamp: image.timestamp,
          split: image.split
        })
      }
      if (disposed || !enabled() || dataset() !== datasetId)
        throw new Error('标注页面已切换，本次保存已停止')
      return api.put(
        '/annotation/workspace',
        {
          revision,
          classes: snapshot.classes,
          images,
          current_image_id: images[snapshot.currentIndex]?.asset_id ?? null,
          current_class: snapshot.current_class,
          tool: snapshot.tool,
          selected_annotation: snapshot.selected_annotation,
          draft_polygon: snapshot.draft_polygon
        },
        { params: { summary: true, dataset_id: datasetId || undefined } }
      )
    },
    onState: (event) => {
      status.value = event.status
      dirty.value = saver.dirty()
      if (event.error) {
        const detail = event.error.response?.data?.detail
        error.value = typeof detail === 'string' ? detail : event.error.message || '工作区保存失败'
      } else {
        error.value = ''
      }
      if (event.result) {
        revision = event.result.revision
        savedAt.value = event.result.updated_at
      }
    }
  })

  const markDirty = () => {
    if (ready.value && enabled()) saver.markDirty()
  }
  const imageWatches = new Map()
  // 每张图单独监听几何：拖动当前图只遍历当前图，避免每个坐标赋值都扫描整个工作区。
  // post 合并同一鼠标事件内的 X/Y/宽高变化；assetId 仍不作为编辑监听。
  const stopImages = watch(
    () =>
      state.images.value.map((image) => [
        image,
        image.name,
        image.url,
        image.width,
        image.height,
        image.frameIndex,
        image.timestamp,
        image.split
      ]),
    () => {
      const current = new Set(state.images.value)
      for (const [image, stop] of imageWatches) {
        if (!current.has(image)) {
          stop()
          imageWatches.delete(image)
        }
      }
      for (const image of current) {
        if (!imageWatches.has(image))
          imageWatches.set(
            image,
            watch(() => image.annotations, markDirty, { deep: true, flush: 'post' })
          )
      }
      markDirty()
    },
    { flush: 'sync', immediate: true }
  )
  const stopSelection = watch(
    () => [
      state.classes.value,
      state.currentIndex.value,
      state.currentClass.value,
      state.tool.value,
      state.selected.value,
      state.polygon.value
    ],
    markDirty,
    { deep: true, flush: 'post' }
  )
  const stop = () => {
    stopImages()
    stopSelection()
    for (const dispose of imageWatches.values()) dispose()
    imageWatches.clear()
  }

  const load = async () => {
    if (disposed || !enabled()) return false
    const version = ++loadVersion
    ready.value = false
    loading.value = true
    status.value = 'loading'
    error.value = ''
    try {
      const datasetId = dataset()
      if (datasetId) {
        await api.post(`/annotation/workspace/datasets/${encodeURIComponent(datasetId)}`, null, {
          timeout: 120000
        })
      }
      const saved = await api.get('/annotation/workspace', {
        params: { dataset_id: datasetId || undefined }
      })
      if (disposed || version !== loadVersion || !enabled()) return false
      if (saved.revision > 0) {
        await restore({
          ...saved,
          images: saved.images.map((image) => ({
            assetId: image.asset_id,
            name: image.name,
            url: resourceUrl(image.url),
            width: image.width,
            height: image.height,
            annotations: image.annotations,
            frameIndex: image.frame_index,
            timestamp: image.timestamp,
            split: image.split
          }))
        })
      }
      if (disposed || version !== loadVersion || !enabled()) return false
      await nextTick()
      saver.reset(saved.revision)
      revision = saved.revision
      ready.value = true
      dirty.value = false
      savedAt.value = saved.updated_at || ''
      status.value = 'saved'
      return true
    } catch (failure) {
      if (disposed || version !== loadVersion) return false
      status.value = 'error'
      const detail = failure.response?.data?.detail
      error.value = typeof detail === 'string' ? detail : failure.message || '工作区恢复失败'
      return false
    } finally {
      if (version === loadVersion) loading.value = false
    }
  }

  const pause = () => {
    ready.value = false
    loadVersion += 1
  }

  return {
    ready,
    loading,
    status,
    error,
    dirty,
    savedAt,
    load,
    pause,
    saving: computed(() => status.value === 'saving'),
    async clear() {
      if (!ready.value || !enabled() || disposed) return false
      await nextTick()
      // 等待在途自动保存结束后再提交空工作区，避免旧请求把已清空的图片重新写回来。
      ready.value = false
      try {
        if (!(await saver.flush())) return false
        status.value = 'saving'
        const cleared = await api.put(
          '/annotation/workspace',
          {
            revision,
            classes: [...state.classes.value],
            images: [],
            current_image_id: null,
            current_class: 0,
            tool: 'rect',
            selected_annotation: -1,
            draft_polygon: []
          },
          { params: { dataset_id: dataset() || undefined } }
        )
        // 服务端确认成功以后才移除页面内容；失败时原图片和标注仍留在当前页面。
        await restore(cleared)
        revision = cleared.revision
        saver.reset(revision)
        savedAt.value = cleared.updated_at
        dirty.value = false
        error.value = ''
        status.value = 'saved'
        return true
      } catch (failure) {
        status.value = 'error'
        const detail = failure.response?.data?.detail
        error.value = typeof detail === 'string' ? detail : '清空未完成，请重试清空或重新加载草稿'
        return false
      } finally {
        if (!disposed) ready.value = true
      }
    },
    async flush() {
      if (!enabled()) return true
      await nextTick()
      return ready.value && (await saver.flush())
    },
    dispose() {
      disposed = true
      pause()
      stop()
      saver.dispose()
    }
  }
}
