import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import * as vue from 'vue'

async function fixture(account = 'alice', stored = new Map(), cancelPreparation = false) {
  const mounted = [],
    cleanup = [],
    previous = { document: globalThis.document, localStorage: globalThis.localStorage }
  globalThis.document = { hidden: false }
  globalThis.localStorage = {
    getItem: (k) => stored.get(k) ?? null,
    setItem: (k, v) => stored.set(k, v),
    removeItem: (k) => stored.delete(k)
  }
  let predictions = 0
  const image = { file: new Blob(['photo']), width: 100, height: 80 }
  const controller = Object.fromEntries(
    ['modelRef', 'photo', 'preview', 'result', 'error', 'stage', 'video'].map((k) => [
      k,
      vue.ref(k === 'modelRef' ? '' : null)
    ])
  )
  Object.assign(controller, {
    recipe: vue.ref(null),
    inspectionMode: vue.ref('whole_board'),
    chooseLocalGroup() {},
    models: vue.ref([]),
    confidence: vue.ref(0.35),
    busy: vue.ref(false),
    progress: vue.ref(0),
    loadingModels: vue.ref(false),
    cameraOpen: vue.ref(false),
    openingCamera: vue.ref(false),
    continuous: vue.ref(false),
    streamingFrame: vue.ref(false),
    frameCount: vue.ref(0),
    detectionFps: vue.ref(0),
    lastDetectedAt: vue.ref(''),
    startContinuous() {},
    stopContinuous() {},
    loadModels: async () => {
      controller.models.value = [
        { ref: 'model:one', name: 'one' },
        { ref: 'model:two', name: 'two' }
      ]
    },
    selectFile: async () => {
      if (cancelPreparation) return undefined
      controller.photo.value = image
      return image
    },
    capture: async () => {
      if (cancelPreparation) return undefined
      controller.photo.value = image
      controller.cameraOpen.value = false
      return image
    },
    predict: async () => {
      predictions++
    },
    startCamera() {},
    stopCamera() {},
    cancel() {},
    changedModel() {}
  })
  globalThis.__quickMocks = {
    vue: { ...vue, onMounted: (fn) => mounted.push(fn), onUnmounted: (fn) => cleanup.push(fn) },
    controller
  }
  const { descriptor } = parse(
    await readFile('src/views/vision/components/mobile/QuickPhotoInspection.vue', 'utf8')
  )
  let source = compileScript(descriptor, { id: 'quick-flow' }).content
  source = source.replace(
    /import\s+(RecipeRunPanel|RecipeDetectionResult|InspectionScopeControl|AgentProviderSettings|InspectionLabelOverlay|PhotoInferenceLog|InspectionUpload)\s+from\s*['"][^'"]+['"]/g,
    (_, name) => `const ${name} = {}`
  )
  source = source.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]vue['"]/g,
    (_, names) => `const {${names}} = globalThis.__quickMocks.vue`
  )
  source = source.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]@element-plus\/icons-vue['"]/g,
    (_, names) => `const {${names}} = {}`
  )
  source = source.replace(
    /import\s*{\s*saveAs\s*}\s*from\s*['"]file-saver['"]/g,
    'const saveAs = () => {}'
  )
  source = source.replace(
    /import \{ inspectionImageBlob \} from [^\n]+/,
    'const inspectionImageBlob = () => {}'
  )
  source = source.replace(
    /import\s*{\s*usePhotoInspection\s*}\s*from\s*['"][^'"]+['"]/g,
    'const usePhotoInspection = () => globalThis.__quickMocks.controller'
  )
  const module = await import(
    'data:text/javascript;base64,' + Buffer.from(source + '\n//' + Math.random()).toString('base64')
  )
  const page = module.default.setup({ accountKey: account }, { expose() {}, emit() {} })
  await mounted[0]()
  return {
    page,
    controller,
    stored,
    get predictions() {
      return predictions
    },
    cleanup() {
      cleanup.forEach((fn) => fn())
      globalThis.document = previous.document
      globalThis.localStorage = previous.localStorage
      delete globalThis.__quickMocks
    }
  }
}

test('手机选择图片及取景拍摄后各自动检测一次，不需要第二个开始按钮', async () => {
  const f = await fixture()
  try {
    f.controller.modelRef.value = 'model:one'
    const target = { files: [new Blob(['file'])], value: 'selected' }
    await f.page.chooseFile({ target })
    assert.equal(f.predictions, 1)
    assert.equal(target.value, '')
    await f.page.shoot()
    assert.equal(f.predictions, 2)
  } finally {
    f.cleanup()
  }
})

test('取消或失败的照片处理不能自动提交上一次照片', async () => {
  const f = await fixture('alice', new Map(), true)
  try {
    f.controller.modelRef.value = 'model:one'
    f.controller.photo.value = { file: new Blob(['old']) }
    await f.page.shoot()
    assert.equal(f.predictions, 0)
    await f.page.chooseFile({ target: { files: [new Blob(['new'])], value: 'new' } })
    assert.equal(f.predictions, 0)
  } finally {
    f.cleanup()
  }
})

test('只恢复本账号仍有效的模型，损坏阈值不进入设置', async () => {
  const stored = new Map([
    ['vision:quick-inspection:alice', JSON.stringify({ model: 'model:two', confidence: 'broken' })]
  ])
  const a = await fixture('alice', stored)
  try {
    assert.equal(a.controller.modelRef.value, 'model:two')
    assert.equal(a.controller.confidence.value, 0.35)
  } finally {
    a.cleanup()
  }
  const b = await fixture('bob', stored)
  try {
    assert.equal(b.controller.modelRef.value, '')
  } finally {
    b.cleanup()
  }
  const c = await fixture(
    'alice',
    new Map([['vision:quick-inspection:alice', JSON.stringify({ model: 'model:deleted' })]])
  )
  try {
    assert.equal(c.controller.modelRef.value, '')
    assert.equal(c.stored.size, 0)
  } finally {
    c.cleanup()
  }
})
