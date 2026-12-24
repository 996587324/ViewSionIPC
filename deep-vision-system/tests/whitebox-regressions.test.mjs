import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { parse } from '@vue/compiler-sfc'
import * as vue from 'vue'
import ts from 'typescript'

async function loadMethods(path, names, context) {
  let source = await readFile(path, 'utf8')
  if (path.endsWith('.vue')) source = parse(source).descriptor.scriptSetup.content
  const syntax = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS)
  const declarations = names.map((name) => {
    const declaration = syntax.statements.find(
      (node) =>
        node.name?.text === name ||
        node.declarationList?.declarations.some(
          (variable) => variable.name.getText(syntax) === name
        )
    )
    assert.ok(declaration, name)
    return declaration.getText(syntax).replace(/^export /, '')
  })
  const { outputText } = ts.transpileModule(declarations.join('\n'), {
    compilerOptions: { target: ts.ScriptTarget.ESNext }
  })
  return new Function(...Object.keys(context), outputText + `\nreturn { ${names.join(',')} }`)(
    ...Object.values(context)
  )
}

const ref = vue.ref
const noop = () => {}
const deferred = () => {
  let resolve
  const promise = new Promise((done) => {
    resolve = done
  })
  return { promise, resolve }
}
const tick = () => new Promise(setImmediate)

test('多图上传排队处理，CSV 空检测写入零，完成通知使用项目名称', async () => {
  const gate = deferred()
  const predictions = []
  const results = ref([])
  const downloads = []
  const notifications = []
  const { handleImageUpload, downloadResults, handleModelTrainingCompleted } = await loadMethods(
    'src/views/vision/views/Inference.vue',
    [
      'handleImageUpload',
      'processPendingImages',
      'runSingleInference',
      'downloadResults',
      'handleModelTrainingCompleted'
    ],
    {
      disposed: false,
      uploadGeneration: 0,
      uploadedImages: ref([]),
      pendingImages: [],
      results,
      isProcessing: ref(false),
      inferenceConfig: {},
      FileReader: class {
        readAsDataURL(file) {
          this.onload({ target: { result: file.name } })
        }
      },
      predictImage: async (file) => {
        predictions.push(file.name)
        if (predictions.length === 1) await gate.promise
        return { prediction_id: file.name, results: { detections: [] } }
      },
      ElMessage: { success: noop, error: noop },
      saveAs: (blob) => downloads.push(blob),
      loadAvailableModels: noop,
      ElNotification: (options) => notifications.push(options.message)
    }
  )
  for (const name of ['a.jpg', 'b.jpg', 'c.jpg']) await handleImageUpload({ name })
  assert.deepEqual(predictions, ['a.jpg'])
  gate.resolve()
  await tick()
  assert.deepEqual(predictions, ['a.jpg', 'b.jpg', 'c.jpg'])
  assert.equal(results.value.length, 3)
  downloadResults()
  assert.match(await downloads[0].text(), /c\.jpg,0,0\.000,/)
  handleModelTrainingCompleted({ detail: { projectName: '板型 V2' } })
  handleModelTrainingCompleted({ detail: { taskId: 'legacy' } })
  assert.match(notifications[0], /板型 V2/)
  assert.doesNotMatch(notifications[1], /undefined/)
})

test('批量删除只移除成功项，保留失败项供重试', async () => {
  const rows = [{ id: 'a' }, { id: 'b' }, { id: 'c' }]
  const datasetList = ref(rows)
  const selectedDatasets = ref(rows.slice(0, 2))
  const warnings = []
  const { batchDeleteDatasets } = await loadMethods(
    'src/views/vision/views/Dataset.vue',
    ['batchDeleteDatasets'],
    {
      datasetList,
      selectedDatasets,
      batchDeleting: ref(false),
      ElMessageBox: { confirm: async () => 'confirm' },
      ElMessage: { warning: (message) => warnings.push(message), success: noop, error: noop },
      console: { log: noop, error: noop },
      apiBatchDeleteDatasets: async () => ({ deleted_count: 1, failed_deletions: [{ id: 'b' }] })
    }
  )
  await batchDeleteDatasets()
  assert.deepEqual(
    datasetList.value.map((item) => item.id),
    ['b', 'c']
  )
  assert.deepEqual(
    selectedDatasets.value.map((item) => item.id),
    ['b']
  )
  assert.match(warnings[0], /1 个数据集，1 个删除失败/)
})

test('各上传接口进度有界，强制刷新保留时间戳', async () => {
  const progress = []
  const { getDatasets, uploadDataset, uploadVideoFile, uploadAnnotationVideo } = await loadMethods(
    'src/views/vision/utils/api.js',
    ['uploadProgress', 'getDatasets', 'uploadDataset', 'uploadVideoFile', 'uploadAnnotationVideo'],
    {
      api: {
        get: (url, config) => ({ url, ...config }),
        post: (_path, _body, options) => {
          for (const details of [
            { loaded: 6, total: 0 },
            { loaded: 6, total: 12 },
            { loaded: 15, total: 12 }
          ])
            options.onUploadProgress(details)
        }
      }
    }
  )
  for (const upload of [uploadDataset, uploadVideoFile, uploadAnnotationVideo])
    upload(new Blob(['x']), (value) => progress.push(value))
  assert.deepEqual(progress, [0, 50, 100, 0, 50, 100, 0, 50, 100])
  assert.equal(getDatasets().params, undefined)
  const fresh = getDatasets(true)
  assert.equal(fresh.params.refresh, true)
  assert.ok(fresh.params.t > 0)
})

test('旧 401 和延迟登出都不能清除新会话', async () => {
  const timers = []
  const requestMarkers = new WeakMap()
  let logouts = 0
  const user = {
    accessToken: 'old',
    logOut() {
      logouts++
    }
  }
  const { handleUnauthorizedError } = await loadMethods(
    'src/utils/http/index.ts',
    ['unauthorizedMarker', 'unauthorizedTimer', 'handleUnauthorizedError'],
    {
      requestMarkers,
      useUserStore: () => user,
      showError: noop,
      clearTimeout: noop,
      createHttpError: (message) => new Error(message),
      $t: () => '401',
      ApiStatus: { unauthorized: 401 },
      LOGOUT_DELAY: 500,
      UNAUTHORIZED_DEBOUNCE_TIME: 3000,
      setTimeout: (callback, delay) => timers.push({ callback, delay })
    }
  )
  const old = {}
  requestMarkers.set(old, 'old')
  assert.throws(() => handleUnauthorizedError(old), /401/)
  user.accessToken = 'new'
  timers[0].callback()
  assert.equal(logouts, 0)
  assert.throws(() => handleUnauthorizedError(old), /401/)
  assert.equal(timers.length, 2)
  const fresh = {}
  requestMarkers.set(fresh, 'new')
  assert.throws(() => handleUnauthorizedError(fresh), /401/)
  timers.findLast((timer) => timer.delay === 500).callback()
  assert.equal(logouts, 1)
})

test('快速翻页取消旧请求，新请求的加载状态和数据独立', async () => {
  const calls = []
  const { useTableImpl } = await loadMethods('src/hooks/core/useTable.ts', ['useTableImpl'], {
    ...vue,
    onUnmounted: noop,
    useWindowSize: () => ({ width: ref(1000) }),
    tableConfig: { paginationKey: { current: 'current', size: 'size' } },
    defaultResponseAdapter: (response) => response,
    updatePaginationFromResponse: Object.assign,
    extractTableData: (response) => response.records,
    createErrorHandler: () => (error) => error,
    createSmartDebounce: (fn) => Object.assign(fn, { cancel: noop }),
    isCancel: () => false
  })
  const table = useTableImpl({
    core: {
      immediate: false,
      apiFn(params, signal) {
        const request = deferred()
        calls.push({ ...request, params, signal })
        return request.promise
      }
    }
  })
  const old = table.handleCurrentChange(2)
  const fresh = table.handleCurrentChange(3)
  assert.equal(calls[0].signal.aborted, true)
  assert.equal(calls[1].params.current, 3)
  calls[0].resolve({ current: 2, records: ['old'] })
  await old
  assert.equal(table.loading.value, true)
  assert.deepEqual(table.data.value, [])
  calls[1].resolve({ current: 3, records: ['new'] })
  await fresh
  assert.deepEqual(table.data.value, ['new'])
  assert.equal(table.loading.value, false)
})
