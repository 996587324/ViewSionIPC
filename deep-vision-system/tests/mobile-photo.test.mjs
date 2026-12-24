import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { pathToFileURL } from 'node:url'
import path from 'node:path'
import * as vue from 'vue'
import { fittedSize } from '../src/views/vision/utils/mobileImage.mjs'

const deferred = () => {
  let resolve
  const promise = new Promise((r) => {
    resolve = r
  })
  return { promise, resolve }
}
const photo = () => ({ file: new Blob(['test'], { type: 'image/jpeg' }), width: 128, height: 64 })
async function fixture() {
  const mounted = [],
    hooks = [],
    deactivated = [],
    listeners = new Map(),
    previous = { document: globalThis.document, secure: globalThis.isSecureContext }
  globalThis.document = {
    addEventListener: (name, fn) => listeners.set(name, fn),
    removeEventListener: (name) => listeners.delete(name)
  }
  globalThis.isSecureContext = true
  globalThis.__photoMocks = {
    vue: {
      ...vue,
      onMounted: (fn) => mounted.push(fn),
      onUnmounted: (fn) => hooks.push(fn),
      onDeactivated: (fn) => deactivated.push(fn)
    },
    preparePhoto: async () => photo(),
    canvasPhoto: async () => photo()
  }
  let source = await readFile('src/views/vision/composables/usePhotoInspection.js', 'utf8')
  source = source.replace(
    /import\s*{([^{}]+)}\s*from 'vue'/,
    (_, names) => `const {${names}} = globalThis.__photoMocks.vue`
  )
  source = source.replace(/import api from [^\n]+/, 'const api = {}')
  source = source.replace(
    /import \{ preparePhoto, canvasPhoto \} from [^\n]+/,
    'const {preparePhoto, canvasPhoto} = globalThis.__photoMocks'
  )
  source = source.replace(
    /import \{ inspectImageFile \} from [^\n]+/,
    'const inspectImageFile = async () => ({})'
  )
  source = source.replace(
    "'../utils/photoInspectionStorage.mjs'",
    JSON.stringify(
      pathToFileURL(path.resolve('src/views/vision/utils/photoInspectionStorage.mjs')).href
    )
  )
  const module = await import(
    'data:text/javascript;base64,' +
      Buffer.from(source + '\n// ' + Math.random()).toString('base64')
  )
  return {
    create: (options = {}) =>
      module.usePhotoInspection({
        prepareImage: (...args) => globalThis.__photoMocks.preparePhoto(...args),
        ...options
      }),
    listeners,
    mount: () => mounted.at(-1)(),
    unmount: () => hooks.pop()(),
    deactivate: () => deactivated.forEach((fn) => fn()),
    cleanup() {
      hooks.forEach((fn) => fn())
      globalThis.document = previous.document
      globalThis.isSecureContext = previous.secure
      delete globalThis.__photoMocks
    }
  }
}

test('大照片等比例缩放，竖图不拉伸，小图不放大', () => {
  assert.deepEqual(fittedSize(8000, 6000), { width: 2560, height: 1920 })
  assert.deepEqual(fittedSize(3000, 4000), { width: 1920, height: 2560 })
  assert.deepEqual(fittedSize(640, 480), { width: 640, height: 480 })
  assert.throws(() => fittedSize(0, 480), /尺寸无效/)
})

test('配方默认直接检测；手动核对可选，本张调整不带到下一张', async () => {
  const f = await fixture(),
    calls = []
  try {
    const page = f.create({
      transport: {
        post: async (...args) => {
          calls.push(args)
          return { verdict: 'OK' }
        }
      }
    })
    page.modelRef.value = 'export:bound'
    page.recipe.value = { id: 'recipe-1' }
    await page.selectFile(new Blob(['photo']))
    await page.predict()
    assert.equal(calls.length, 1)
    assert.equal(page.recipeConfirmOpen.value, false)
    assert.equal(JSON.parse(calls[0][1].get('recipe_run')).crops, undefined)
    page.reviewEveryPhoto.value = true
    await page.predict()
    assert.equal(calls.length, 1)
    assert.equal(page.recipeConfirmOpen.value, true)
    page.cropOverrides.value = {
      crops: [{ name: 'roi', x: 10, y: 0, width: 64, height: 64 }],
      regions: [],
      image_width: 128,
      image_height: 64
    }
    await page.predict()
    assert.equal(calls.length, 2)
    assert.equal(JSON.parse(calls[1][1].get('recipe_run')).recipe_id, 'recipe-1')
    assert.equal(JSON.parse(calls[1][1].get('recipe_run')).crops[0].x, 10)
    await page.selectFile(new Blob(['next']))
    assert.equal(page.cropOverrides.value, null)
    await page.predict()
    assert.equal(page.recipeConfirmOpen.value, true)
    assert.equal(calls.length, 2)
    page.reviewEveryPhoto.value = false
    await page.predict()
    assert.equal(calls.length, 3)
    assert.equal(JSON.parse(calls[2][1].get('recipe_run')).crops, undefined)
    page.reviewEveryPhoto.value = true
    await page.startContinuous()
    assert.match(page.error.value, /手动核对区域/)
    assert.equal(page.continuous.value, false)
  } finally {
    f.cleanup()
  }
})

test('配方绑定模型不随模型列表刷新而自动替换', async () => {
  const f = await fixture()
  try {
    const page = f.create({ transport: { get: async () => [{ ref: 'model:other' }] } })
    page.recipe.value = { settings: { model_ref: 'export:bound' } }
    await page.loadModels()
    assert.equal(page.modelRef.value, 'export:bound')
  } finally {
    f.cleanup()
  }
})

test('切换照片取消旧请求，迟到响应不能覆盖新照片，不同检测重置结果', async () => {
  const f = await fixture(),
    pending = deferred(),
    submitted = []
  try {
    const page = f.create({
      transport: {
        get: async () => [{ ref: 'model:one' }],
        post: async (...args) => {
          submitted.push(args)
          return pending.promise
        }
      }
    })
    await page.loadModels()
    await page.selectFile(new Blob(['one']))
    const detection = page.predict()
    assert.equal(page.busy.value, true)
    assert.equal(submitted[0][2].params.model_ref, 'model:one')
    await page.selectFile(new Blob(['two']))
    assert.equal(submitted[0][2].signal.aborted, true)
    pending.resolve({ detections: ['stale'] })
    await detection
    assert.equal(page.result.value, null)
    assert.equal(page.busy.value, false)
    assert.equal(page.photo.value.width, 128)
  } finally {
    f.cleanup()
  }
})

test('路由重挂载恢复照片和推理结果，上传失败保留缓存，新拍摄与上传成功只清除当前缓存', async () => {
  const f = await fixture()
  let snapshot
  const logs = []
  const storage = {
    loadLatest: async () => snapshot,
    saveLatest: async (entry) => {
      snapshot = entry
    },
    clearLatest: async () => {
      snapshot = undefined
    },
    addLog: async (entry) => logs.push(entry)
  }
  let badPhoto = false
  const options = {
    storage,
    prepareImage: async (file) => {
      if (badPhoto) throw new Error('图片上传失败')
      return { file, width: 128, height: 64, frameId: 'temporary-frame' }
    },
    transport: {
      post: async () => ({
        verdict: 'NG',
        detections: [],
        annotated_image: 'data:image/jpeg;base64,ABC',
        label_checks: [{ label: 'IPM1-U1', verdict: 'NG' }]
      })
    }
  }
  try {
    const first = f.create(options)
    await f.mount()
    first.modelRef.value = 'model:one'
    await first.selectFile(new Blob(['first']))
    await first.predict()
    f.unmount()
    assert.equal(snapshot.photo.frameId, undefined)
    assert.equal(logs.length, 1)
    assert.equal(logs[0].result.annotated_image, undefined)
    assert.equal(logs[0].result.label_checks[0].label, 'IPM1-U1')

    const reopened = f.create(options)
    await f.mount()
    reopened.inspectionMode.value = 'local_group'
    reopened.changedModel()
    assert.equal(await reopened.photo.value.file.text(), 'first')
    assert.match(reopened.preview.value, /^blob:/)
    assert.equal(reopened.result.value.verdict, 'NG')

    badPhoto = true
    await reopened.selectFile(new Blob(['bad']))
    assert.equal(reopened.error.value, '图片上传失败')
    assert.equal(reopened.result.value.verdict, 'NG')
    assert.equal(snapshot.result.verdict, 'NG')

    badPhoto = false
    await reopened.selectFile(new Blob(['second']))
    assert.equal(snapshot, undefined)
    assert.equal(reopened.result.value, null)
    reopened.modelRef.value = 'model:one'
    await reopened.predict()
    assert.equal(logs.length, 2)
    reopened.beginCapture()
    assert.equal(snapshot, undefined)
    assert.equal(reopened.photo.value, null)
    assert.equal(logs.length, 2)
  } finally {
    f.cleanup()
  }
})

test('模型列表晚返回不会取消正在解码的手机照片', async () => {
  const f = await fixture(),
    models = deferred(),
    image = deferred()
  try {
    const page = f.create({
      transport: { get: () => models.promise },
      prepareImage: () => image.promise
    })
    const loading = page.loadModels()
    const selecting = page.selectFile(new Blob(['photo']))
    models.resolve([{ ref: 'model:one' }])
    await loading
    image.resolve(photo())
    await selecting
    assert.equal(page.modelRef.value, 'model:one')
    assert.equal(page.photo.value.width, 128)
  } finally {
    f.cleanup()
  }
})

test('内网HTTP地址不能取景时给出HTTPS提示，并保留系统拍照/相册能力', async () => {
  const f = await fixture()
  let called = false
  try {
    globalThis.isSecureContext = false
    const page = f.create({
      mediaDevices: {
        getUserMedia: async () => {
          called = true
        }
      }
    })
    await page.startCamera()
    assert.equal(called, false)
    assert.match(page.error.value, /HTTPS/)
    await page.selectFile(new Blob(['image']))
    assert.equal(page.photo.value.width, 128)
  } finally {
    f.cleanup()
  }
})

test('相机权限晚返回时关闭所有视频轨道；离开页面同样释放相机', async () => {
  const f = await fixture(),
    pending = deferred()
  let stopped = 0
  const stream = { getTracks: () => [{ stop: () => stopped++ }] }
  try {
    const page = f.create({ mediaDevices: { getUserMedia: () => pending.promise } })
    const opening = page.startCamera()
    page.stopCamera()
    pending.resolve(stream)
    await opening
    assert.equal(stopped, 1)
    assert.equal(page.cameraOpen.value, false)
    const active = f.create({ mediaDevices: { getUserMedia: async () => stream } })
    active.video.value = { srcObject: null, play: async () => {} }
    await active.startCamera()
    assert.equal(active.cameraOpen.value, true)
    document.hidden = true
    f.listeners.get('visibilitychange')()
    assert.equal(active.cameraOpen.value, false)
    assert.equal(stopped, 2)
  } finally {
    f.cleanup()
  }
})

test('连续识别只允许一帧在途，停止后迟到结果不能覆盖已显示的检测帧', async () => {
  const f = await fixture(),
    first = deferred(),
    second = deferred(),
    timers = [],
    requests = []
  let time = 1000
  try {
    const page = f.create({
      transport: {
        post: (...args) => {
          requests.push(args)
          return requests.length === 1 ? first.promise : second.promise
        }
      },
      setTimer: (fn, delay) => {
        const entry = { fn, delay }
        timers.push(entry)
        return entry
      },
      clearTimer: (entry) => {
        const index = timers.indexOf(entry)
        if (index >= 0) timers.splice(index, 1)
      },
      now: () => time
    })
    page.modelRef.value = 'model:one'
    page.cameraOpen.value = true
    page.video.value = { videoWidth: 128, videoHeight: 64 }
    await page.startContinuous()
    await new Promise(setImmediate)
    assert.equal(requests.length, 1)
    assert.equal(timers.length, 0)
    await page.startContinuous()
    assert.equal(requests.length, 1)
    first.resolve({ detections: ['first'] })
    await new Promise(setImmediate)
    assert.equal(page.frameCount.value, 1)
    assert.equal(timers.length, 1)
    assert.equal(timers[0].delay, 1000)
    time += 1000
    timers.shift().fn()
    await new Promise(setImmediate)
    assert.equal(requests.length, 2)
    assert.equal(timers.length, 0)
    page.stopContinuous()
    assert.equal(requests[1][2].signal.aborted, true)
    assert.equal(page.cameraOpen.value, true)
    await page.startContinuous()
    assert.equal(requests.length, 2)
    second.resolve({ detections: ['stale'] })
    await new Promise(setImmediate)
    assert.deepEqual(page.result.value.detections, ['first'])
    assert.equal(page.frameCount.value, 1)
    assert.equal(timers.length, 0)
    assert.equal(page.continuous.value, false)
  } finally {
    f.cleanup()
  }
})

test('连续识别错误或页面隐藏会停止循环，保留最后结果供核对', async () => {
  const f = await fixture(),
    request = deferred()
  try {
    const page = f.create({ transport: { post: () => request.promise } })
    page.modelRef.value = 'model:one'
    page.cameraOpen.value = true
    page.video.value = { videoWidth: 128, videoHeight: 64 }
    await page.startContinuous()
    await new Promise(setImmediate)
    request.resolve(Promise.reject({ response: { data: { detail: '推理资源繁忙' } } }))
    await new Promise(setImmediate)
    assert.equal(page.continuous.value, false)
    assert.match(page.error.value, /推理资源繁忙/)
    assert.equal(page.cameraOpen.value, true)
    const pending = deferred()
    const another = f.create({ transport: { post: () => pending.promise } })
    another.modelRef.value = 'model:one'
    another.cameraOpen.value = true
    another.video.value = { videoWidth: 128, videoHeight: 64 }
    await another.startContinuous()
    await new Promise(setImmediate)
    document.hidden = true
    f.listeners.get('visibilitychange')()
    pending.resolve({ detections: ['hidden'] })
    await new Promise(setImmediate)
    assert.equal(another.continuous.value, false)
    assert.equal(another.cameraOpen.value, false)
    assert.equal(another.result.value, null)
  } finally {
    f.cleanup()
  }
})

test('板型配方直接检测，不提交虚构的人工确认；只选板型时仍需选择配方', async () => {
  const f = await fixture(),
    calls = []
  try {
    const page = f.create({
      transport: {
        post: async (...args) => {
          calls.push(args)
          return { verdict: 'OK' }
        }
      }
    })
    const board = { code: 'PCB-A', revision: '1', operation: '线路' }
    page.modelRef.value = 'export:model'
    page.boardSelection.value = board
    await page.selectFile(new Blob(['first']))
    await page.predict()
    assert.equal(calls.length, 0)
    assert.match(page.error.value, /选择对应配方/)
    page.recipe.value = { id: 'a', board, settings: { geometry_mode: 'relative' } }
    await page.predict()
    assert.equal(calls.length, 1)
    assert.equal(JSON.parse(calls[0][1].get('recipe_run')).board_confirmation, undefined)
    await page.selectFile(new Blob(['next']))
    await page.predict()
    assert.equal(calls.length, 2)
    page.cropOverrides.value = { crops: [] }
    page.recipe.value.version = '2'
    assert.equal(page.cropOverrides.value, null)
    await page.predict()
    assert.equal(calls.length, 3)
    page.video.value = { videoWidth: 128, videoHeight: 64 }
    await page.capture()
    await page.predict()
    assert.equal(calls.length, 4)
  } finally {
    f.cleanup()
  }
})

test('固定像素尺寸不符要求调整，相同尺寸或自动对齐直接执行', async () => {
  const f = await fixture(),
    calls = []
  try {
    const page = f.create({
      transport: {
        post: async (...args) => {
          calls.push(args)
          return { verdict: 'OK' }
        }
      }
    })
    page.modelRef.value = 'export:bound'
    page.recipe.value = {
      id: 'pixel',
      settings: {
        geometry_mode: 'pixel',
        image_width: 256,
        image_height: 128
      }
    }
    await page.selectFile(new Blob(['photo']))
    await page.predict()
    assert.equal(calls.length, 0)
    assert.equal(page.recipeConfirmOpen.value, true)
    page.recipe.value.settings.image_width = 128
    page.recipe.value.settings.image_height = 64
    await page.predict()
    assert.equal(calls.length, 1)
    page.recipe.value.settings.image_width = 256
    page.recipe.value.settings.alignment = { enabled: true }
    await page.predict()
    assert.equal(calls.length, 2)
  } finally {
    f.cleanup()
  }
})

test('局部模式跳过整板区域确认；候选选择只用于本张，新照片自动重新匹配', async () => {
  const f = await fixture(),
    calls = []
  try {
    const page = f.create({
      transport: {
        post: async (...args) => {
          calls.push(JSON.parse(args[1].get('recipe_run')))
          return { verdict: 'REVIEW', inspection_scope: { candidates: [{ name: 'UVW组' }] } }
        }
      }
    })
    page.recipe.value = {
      id: 'local',
      settings: { geometry_mode: 'pixel', image_width: 999, image_height: 999 }
    }
    page.modelRef.value = 'export:bound'
    page.reviewEveryPhoto.value = true
    page.inspectionMode.value = 'local_group'
    await page.selectFile(new Blob(['photo']))
    await page.predict()
    assert.equal(page.recipeConfirmOpen.value, false)
    assert.deepEqual(calls[0], {
      recipe_id: 'local',
      inspection_mode: 'local_group',
      local_group_name: '',
      label_size: 'large'
    })
    await page.chooseLocalGroup('任意组')
    assert.equal(calls.length, 1)
    await page.chooseLocalGroup('UVW组')
    assert.equal(calls[1].local_group_name, 'UVW组')
    await page.selectFile(new Blob(['next']))
    await page.predict()
    assert.equal(calls[2].local_group_name, '')
    page.inspectionMode.value = 'whole_board'
    assert.equal(page.result.value, null)
    assert.equal(page.localGroupName.value, '')
    await page.predict()
    assert.equal(page.recipeConfirmOpen.value, true)
    assert.equal(calls.length, 3)
  } finally {
    f.cleanup()
  }
})

test('整板 AI 复核接在 YOLO 后；等待期间没有 OK，服务失败时保留检测证据并给 NG', async () => {
  const f = await fixture()
  const enteringReview = deferred()
  const finish = deferred()
  const original = [{ label: 'U' }]
  const target = {
    endpoint: 'http://vision.test/v1/chat/completions',
    model: 'vision',
    protocol: 'openai_chat'
  }
  try {
    const page = f.create({
      transport: {
        async post(url, data, options) {
          if (url === '/visual-debug/photo') {
            assert.deepEqual(JSON.parse(data.get('recipe_run')).ai_review, target)
            return {
              verdict: 'NG',
              detections: original,
              ai_review: { status: 'pending', base_verdict: 'OK', ticket: 'test' }
            }
          }
          assert.equal(url, '/visual-debug/photo/review')
          assert.deepEqual(data, { ticket: 'test' })
          enteringReview.resolve(options.signal)
          return finish.promise
        }
      }
    })
    page.recipe.value = { id: 'local' }
    page.modelRef.value = 'export:bound'
    page.inspectionMode.value = 'whole_board'
    page.aiReviewTarget.value = target
    await page.selectFile(new Blob(['photo']))
    const running = page.predict()
    await enteringReview.promise
    assert.equal(page.result.value, null)
    assert.match(page.stage.value, /AI 复核/)
    finish.resolve(Promise.reject(new Error('timeout')))
    await running
    assert.equal(page.result.value.verdict, 'NG')
    assert.equal(page.result.value.ai_review.status, 'error')
    assert.equal(page.result.value.ai_review.base_verdict, 'OK')
    assert.deepEqual(page.result.value.detections, original)
    assert.equal(page.busy.value, false)
  } finally {
    f.cleanup()
  }
})

test('整板 AI 确认错分后显示修正的检测框类别与配方判定', async () => {
  const f = await fixture()
  const final = {
    verdict: 'OK',
    detections: [{ label: 'V', model_label: 'U', label_source: 'ai_review' }],
    annotated_image: 'data:image/jpeg;base64,corrected',
    rules: [{ label: 'V', verdict: 'OK' }],
    label_checks: [{ label: 'V', verdict: 'OK' }],
    ai_review: { status: 'confirmed', base_verdict: 'NG' }
  }
  try {
    const page = f.create({
      transport: {
        async post(url) {
          if (url === '/visual-debug/photo/review') return final
          return {
            verdict: 'NG',
            detections: [{ label: 'U' }],
            rules: [{ label: 'V', verdict: 'NG' }],
            label_checks: [{ label: 'V', verdict: 'NG' }],
            ai_review: { status: 'pending', base_verdict: 'NG', ticket: 'test' }
          }
        }
      }
    })
    page.recipe.value = { id: 'board' }
    page.modelRef.value = 'export:bound'
    page.aiReviewTarget.value = { model: 'vision' }
    await page.selectFile(new Blob(['photo']))
    await page.predict()
    for (const key of ['verdict', 'detections', 'annotated_image', 'rules', 'label_checks']) {
      assert.deepEqual(page.result.value[key], final[key])
    }
  } finally {
    f.cleanup()
  }
})

test('切换新照片会取消正在进行的 AI 复核，旧结果不能覆盖新照片', async () => {
  const f = await fixture()
  const enteringReview = deferred()
  const finish = deferred()
  try {
    const page = f.create({
      transport: {
        async post(url, _, options) {
          if (url === '/visual-debug/photo')
            return {
              verdict: 'NG',
              ai_review: { status: 'pending', base_verdict: 'OK', ticket: 'test' }
            }
          enteringReview.resolve(options.signal)
          return finish.promise
        }
      }
    })
    page.recipe.value = { id: 'local' }
    page.modelRef.value = 'export:bound'
    page.inspectionMode.value = 'local_group'
    page.aiReviewTarget.value = {
      endpoint: 'http://vision.test',
      model: 'vision',
      protocol: 'openai_chat'
    }
    await page.selectFile(new Blob(['old photo']))
    const running = page.predict()
    const signal = await enteringReview.promise
    await page.selectFile(new Blob(['new photo']))
    assert.equal(signal.aborted, true)
    finish.resolve({ verdict: 'OK', ai_review: { status: 'confirmed', base_verdict: 'OK' } })
    await running
    assert.equal(page.result.value, null)
    assert.equal(page.busy.value, false)
  } finally {
    f.cleanup()
  }
})

test('视频按固定组提交配方，缺项结果跟随对应帧，且不触发 AI 调用', async () => {
  const f = await fixture()
  const calls = []
  const labelChecks = [
    { label: 'IPM1-U', verdict: 'OK' },
    { label: 'IPM1-V', verdict: 'OK' },
    { label: 'IPM1-W', verdict: 'NG', reason: '未检出' }
  ]
  try {
    const page = f.create({
      transport: {
        post: async (...request) => {
          calls.push(request)
          return { verdict: 'NG', label_checks: labelChecks }
        }
      },
      setTimer: () => null
    })
    page.recipe.value = {
      id: 'board',
      settings: {
        crops: [
          { name: 'UVW', sequence: {} },
          { name: 'RST', sequence: {} }
        ]
      }
    }
    page.modelRef.value = 'export:bound'
    page.inspectionMode.value = 'local_group'
    page.cameraOpen.value = true
    page.video.value = { videoWidth: 128, videoHeight: 64 }
    await page.startContinuous()
    assert.match(page.error.value, /固定检测组/)
    page.localGroupPreset.value = 'UVW'
    page.aiReviewTarget.value = { model: 'optional' }
    await page.startContinuous()
    await new Promise(setImmediate)
    assert.equal(calls.length, 1)
    assert.equal(calls[0][1].get('continuous_frame'), 'true')
    assert.deepEqual(JSON.parse(calls[0][1].get('recipe_run')), {
      recipe_id: 'board',
      inspection_mode: 'local_group',
      local_group_preset: 'UVW',
      label_size: 'large'
    })
    assert.deepEqual(page.result.value.label_checks, labelChecks)
    assert.equal(page.frameCount.value, 1)
    page.stopContinuous()
  } finally {
    f.cleanup()
  }
})
