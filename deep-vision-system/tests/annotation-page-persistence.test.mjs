import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import * as vue from 'vue'
import { useAnnotationWorkspace } from '../src/views/vision/composables/useAnnotationWorkspace.js'
import JSZip from 'jszip'
import { prepareAnnotationExport } from '../src/views/vision/utils/annotationExport.mjs'

const clone = (value) => JSON.parse(JSON.stringify(value))

// JSZip 在浏览器通过 FileReader 读取 Blob，Node 测试使用同一原始字节的 ArrayBuffer 适配。
class BrowserZip extends JSZip {
  file(name, data, options) {
    return super.file(name, data instanceof Blob ? data.arrayBuffer() : data, options)
  }
}

test('标注组件的离页守卫等待保存，重新挂载恢复当前图片及几何；未保存刷新受保护', async () => {
  let saved = { revision: 0, classes: [], images: [] }
  const route = vue.reactive({ query: {} })
  let imported
  let puts = 0
  let imageReadFails = false
  let readClasses = null
  let classRequests = 0
  const historySnapshots = []
  let onDownload
  const downloads = []
  const confirmChoices = []
  const hooks = { mounted: [], unmounted: [], leave: [], update: [] }
  const browserEvents = new Map()
  const previousDocument = globalThis.document
  const previousWindow = globalThis.window
  const previousImage = globalThis.Image
  globalThis.Image = class {
    async decode() {
      throw new Error('invalid fixture image')
    }
  }
  globalThis.document = {
    visibilityState: 'visible',
    addEventListener: (name, callback) => browserEvents.set(name, callback),
    removeEventListener: (name) => browserEvents.delete(name)
  }
  globalThis.window = {
    addEventListener: (name, callback) => browserEvents.set(name, callback),
    removeEventListener: (name) => browserEvents.delete(name)
  }
  const api = {
    async get(path, options) {
      assert.equal(path, '/annotation/workspace')
      return clone(options?.params?.dataset_id === 'set-a' ? imported : saved)
    },
    async post(path) {
      if (path === '/annotation/workspace/datasets/set-a') return { revision: 1 }
      assert.equal(path, '/annotation/workspace/images')
      return { id: 'persisted-image' }
    },
    async put(path, data, options) {
      assert.equal(path, '/annotation/workspace')
      const isDataset = options?.params?.dataset_id === 'set-a'
      assert.equal(data.revision, (isDataset ? imported : saved).revision)
      puts += 1
      const updated = {
        ...clone(data),
        revision: data.revision + 1,
        updated_at: new Date().toISOString(),
        images: data.images.map((image) => ({
          ...clone(image),
          width: 200,
          height: 100,
          url: '/api/annotation/workspace/images/persisted-image'
        }))
      }
      if (isDataset) imported = updated
      else saved = updated
      return clone(updated)
    }
  }
  globalThis.__annotationPageMocks = {
    vue: {
      ...vue,
      onMounted: (fn) => hooks.mounted.push(fn),
      onUnmounted: (fn) => hooks.unmounted.push(fn)
    },
    messages: {
      ElMessage: new Proxy({}, { get: () => () => {} }),
      ElMessageBox: {
        prompt: async (_message, _title, options) => {
          if (confirmChoices.shift() === false) throw 'cancel'
          return { action: 'confirm', value: options.inputValue }
        },
        confirm: async () => {
          if (confirmChoices.shift() === false) throw 'cancel'
          return 'confirm'
        }
      }
    },
    icons: new Proxy({}, { get: () => ({}) }),
    useAnnotationWorkspace,
    prepareAnnotationExport,
    useAnnotationHistory: (image) => ({
      history: vue.ref([]),
      historyIndex: vue.ref(-1),
      saveHistory() {
        historySnapshots.push(clone(image.value.annotations))
      },
      undo() {},
      redo() {},
      canUndo: vue.ref(false),
      canRedo: vue.ref(false)
    }),
    router: {
      useRoute: () => route,
      onBeforeRouteLeave: (fn) => hooks.leave.push(fn),
      onBeforeRouteUpdate: (fn) => hooks.update.push(fn)
    },
    api,
    JSZip: BrowserZip,
    saveAs: (blob, name) => {
      downloads.push({ blob, name })
      onDownload?.()
    },
    apis: {
      getAnnotationClasses: async () => {
        classRequests++
        return readClasses || { classes: ['screw', 'scratch'], revision: 1 }
      },
      getModels: async () => ({ models: [] }),
      apiFetch: async () => ({
        ok: !imageReadFails,
        blob: async () => new Blob(['original'], { type: 'image/png' })
      }),
      resourceUrl: (url) => url.replace('/api/', '/vision-api/')
    }
  }
  const source = await readFile('src/views/vision/views/Annotation.vue', 'utf8')
  const { descriptor } = parse(source)
  let script = compileScript(descriptor, { id: 'annotation-persistence-check' }).content
  script = script.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]vue['"]/g,
    (_, names) => `const {${names}} = globalThis.__annotationPageMocks.vue`
  )
  script = script.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]element-plus['"]/g,
    (_, names) => `const {${names}} = globalThis.__annotationPageMocks.messages`
  )
  script = script.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]@element-plus\/icons-vue['"]/g,
    (_, names) => `const {${names}} = globalThis.__annotationPageMocks.icons`
  )
  script = script.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]vue-router['"]/g,
    (_, names) => `const {${names}} = globalThis.__annotationPageMocks.router`
  )
  script = script.replace(
    /import\s+api,\s*{([^{}]*?)}\s*from\s*['"][^'"]*utils\/api['"]/g,
    (_, names) =>
      `const api = globalThis.__annotationPageMocks.api; const {${names}} = globalThis.__annotationPageMocks.apis`
  )
  script = script.replace(
    /import\s*{\s*(useAnnotationHistory|useAnnotationWorkspace|prepareAnnotationExport)\s*}\s*from\s*['"][^'"]+['"]/g,
    (_, name) => `const ${name} = globalThis.__annotationPageMocks.${name}`
  )
  script = script.replace(
    /import\s+(AnnotationClasses|AnnotationAgent)\s+from\s*['"][^'"]+['"]/g,
    (_, name) => `const ${name} = {}`
  )
  script = script.replace(
    /import\s*{\s*saveAs\s*}\s*from\s*['"]file-saver['"]/g,
    'const saveAs = globalThis.__annotationPageMocks.saveAs'
  )
  script = script.replace(
    "(await import('jszip')).default",
    'globalThis.__annotationPageMocks.JSZip'
  )
  script = script.replace(
    /import\s*{[^}]*}\s*from\s*['"][^'"]*fieldAnnotations\.mjs['"]/g,
    'const toEditorBoxes = () => []; const toFieldBoxes = () => []'
  )
  const module = await import(
    'data:text/javascript;base64,' + Buffer.from(script).toString('base64')
  )
  const mount = async () => {
    const page = module.default.setup({}, { expose() {} })
    hooks.mounted.at(-1)()
    for (let attempt = 0; attempt < 100 && !page.workspaceReady.value; attempt++)
      await new Promise((resolve) => setImmediate(resolve))
    assert.equal(page.workspaceReady.value, true)
    return page
  }
  try {
    const first = await mount()
    first.imageList.value = [
      {
        name: 'aircon.png',
        url: 'data:image/png;base64,fixture',
        width: 200,
        height: 100,
        annotations: [{ class: 0, x: 0.1, y: 0.2, width: 0.3, height: 0.4 }]
      }
    ]
    first.currentImageIndex.value = 0
    const originalImage = first.currentImage.value
    first.imageList.value.unshift({ ...clone(originalImage), name: 'previous.png' })
    first.currentImageIndex.value = 1
    await first.deleteImage(0)
    assert.equal(first.currentImage.value, originalImage, '删除前一张后仍选中原图')
    first.saveAnnotations()
    const singleLabel = downloads.pop()
    assert.equal(singleLabel.name, 'aircon.txt')
    assert.equal(await singleLabel.blob.text(), '0 0.250000 0.400000 0.300000 0.400000')
    const beforeDelete = clone(originalImage.annotations)
    first.deleteAnnotationAt({ x: 0.2, y: 0.3 })
    assert.deepEqual(historySnapshots.at(-1), [], '删除后的状态写入撤销历史')
    originalImage.annotations = beforeDelete

    let resolveClasses
    readClasses = new Promise((resolve) => {
      resolveClasses = resolve
    })
    const requestsBefore = classRequests
    const firstRead = first.loadSharedClasses()
    const secondRead = first.loadSharedClasses()
    assert.equal(firstRead, secondRead)
    resolveClasses({ classes: ['screw', 'scratch'], revision: 1 })
    assert.deepEqual(await Promise.all([firstRead, secondRead]), [true, true])
    assert.equal(classRequests - requestsBefore, 1)
    readClasses = null

    let prevented = false
    browserEvents.get('beforeunload')({
      preventDefault() {
        prevented = true
      }
    })
    assert.equal(prevented, true, '尚未完成自动保存时刷新应有离开保护')
    assert.equal(await hooks.leave.at(-1)(), true)
    assert.ok(puts > 0)
    assert.equal(first.workspaceDirty.value, false)
    hooks.unmounted.at(-1)()

    const reopened = await mount()
    assert.equal(reopened.imageList.value[0].name, 'aircon.png')
    assert.equal(reopened.imageList.value[0].annotations[0].width, 0.3)
    assert.equal(
      reopened.imageList.value[0].url,
      '/vision-api/annotation/workspace/images/persisted-image'
    )
    assert.equal(reopened.currentImageIndex.value, 0)
    reopened.imageImportCount.value = 1
    assert.equal(await hooks.leave.at(-1)(), false, '导入尚未完成时不允许切走丢失结果')
    reopened.imageImportCount.value = 0
    confirmChoices.push(false)
    await reopened.clearWorkspaceDraft()
    assert.equal(reopened.imageList.value.length, 1, '取消清空保留草稿')

    // 导出失败时不能进入清空流程。
    imageReadFails = true
    const originalConsoleError = console.error
    try {
      console.error = () => {}
      await reopened.generatePreview()
      assert.equal(reopened.isGeneratingPreview.value, false)
      await reopened.applyDataAugmentation()
      assert.equal(reopened.isApplyingAugmentation.value, false)
      await reopened.exportDataset()
      imageReadFails = false
      reopened.imageList.value[0].annotations[0].x = NaN
      await reopened.exportDataset()
      reopened.imageList.value[0].annotations[0].x = 0.1
    } finally {
      console.error = originalConsoleError
    }
    imageReadFails = false
    assert.equal(downloads.length, 0)
    assert.equal(reopened.imageList.value.length, 1)

    confirmChoices.push(true, false)
    await reopened.exportDataset()
    assert.equal(downloads.length, 1)
    assert.equal(reopened.imageList.value.length, 1, '发起下载后选择保留，不清空草稿')
    const zip = await JSZip.loadAsync(await downloads[0].blob.arrayBuffer())
    assert.match(
      await zip.file('train/labels/000001_aircon.txt').async('string'),
      /^0 0\.250000 0\.400000 0\.300000 0\.400000$/
    )

    const originalBoxes = clone(reopened.imageList.value[0].annotations)
    reopened.imageList.value[0].annotations = [
      {
        class: 0,
        type: 'polygon',
        points: [
          { x: 0.1, y: 0.2 },
          { x: 0.7, y: 0.2 },
          { x: 0.5, y: 0.8 }
        ]
      }
    ]
    confirmChoices.push(true, false)
    await reopened.exportDataset()
    const segmentation = await JSZip.loadAsync(await downloads.at(-1).blob.arrayBuffer())
    assert.match(await segmentation.file('dataset.yaml').async('string'), /task: segment/)
    assert.equal(
      (await segmentation.file('train/labels/000001_aircon.txt').async('string')).split(' ').length,
      7
    )
    assert.equal(reopened.imageList.value.length, 1, '分割导出后保留草稿')
    reopened.imageList.value[0].annotations = originalBoxes

    onDownload = () => {
      reopened.imageList.value[0].annotations[0].x = 0.2
    }
    await reopened.exportDataset()
    assert.equal(reopened.imageList.value.length, 1, 'ZIP 发起下载后发生新修改，不误删未导出的内容')
    onDownload = undefined
    await reopened.workspace.flush()

    await reopened.exportDataset()
    assert.deepEqual(reopened.imageList.value, [], '导出后明确确认清空，页面和平台一并清空')
    assert.deepEqual(saved.images, [])
    assert.deepEqual(reopened.classList.value, ['screw', 'scratch'])
    assert.equal(reopened.currentImageIndex.value, -1)
    hooks.unmounted.at(-1)()
    const emptyPage = await mount()
    assert.deepEqual(emptyPage.imageList.value, [], '再次进入不会恢复已清空的旧图片')
    hooks.unmounted.at(-1)()

    imported = {
      ...saved,
      revision: 1,
      images: ['train', 'val', 'test'].map((split) => ({
        asset_id: split,
        name: `${split}.png`,
        url: `/api/annotation/workspace/images/${split}`,
        width: 200,
        height: 100,
        split,
        annotations: clone(originalBoxes)
      }))
    }
    route.query = { dataset: 'set-a' }
    const datasetPage = await mount()
    datasetPage.currentImageIndex.value = 0
    datasetPage.changeAnnotationClass(0, 1)
    assert.equal(await datasetPage.workspace.flush(), true)
    assert.equal(imported.images[0].annotations[0].class, 1)
    assert.deepEqual(saved.images, [])
    await datasetPage.exportDataset()
    const edited = await JSZip.loadAsync(await downloads.at(-1).blob.arrayBuffer())
    assert.match(await edited.file('train/labels/000001_train.txt').async('string'), /^1 /)
    assert.ok(edited.file('val/images/000002_val.png'))
    assert.ok(edited.file('test/images/000003_test.png'))
    assert.equal(datasetPage.imageList.value.length, 3)
    hooks.unmounted.at(-1)()
  } finally {
    globalThis.document = previousDocument
    globalThis.window = previousWindow
    globalThis.Image = previousImage
    delete globalThis.__annotationPageMocks
  }
})
