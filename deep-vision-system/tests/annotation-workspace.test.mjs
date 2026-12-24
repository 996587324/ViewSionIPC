import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ref } from 'vue'
import { useAnnotationWorkspace } from '../src/views/vision/composables/useAnnotationWorkspace.js'

const clone = (value) => JSON.parse(JSON.stringify(value))
const empty = () => ({
  revision: 0,
  classes: [],
  images: [],
  current_image_id: null,
  current_class: 0,
  tool: 'rect',
  selected_annotation: -1,
  draft_polygon: [],
  updated_at: null
})

function fixture() {
  let saved = empty()
  let failSave = false
  let failLoad = false
  let interceptSave
  let fieldMode = false
  let uploads = 0
  const payloads = []
  const api = {
    async get() {
      if (failLoad) throw new Error('连接失败')
      return clone(saved)
    },
    async post(_, body) {
      assert.ok(body.get('file') instanceof Blob)
      uploads += 1
      return { id: `asset-${uploads}` }
    },
    async put(_, payload) {
      if (interceptSave) await interceptSave()
      if (failSave) throw new Error('网络断开')
      assert.equal(payload.revision, saved.revision, '每次保存必须使用最新修订号')
      payloads.push(clone(payload))
      saved = {
        ...clone(payload),
        revision: payload.revision + 1,
        updated_at: new Date().toISOString(),
        images: payload.images.map((image) => ({
          ...clone(image),
          width: 100,
          height: 80,
          url: `/api/annotation/workspace/images/${image.asset_id}`
        }))
      }
      return clone(saved)
    }
  }
  const create = () => {
    const state = {
      images: ref([]),
      classes: ref(['screw', 'scratch']),
      currentIndex: ref(-1),
      currentClass: ref(0),
      tool: ref('rect'),
      selected: ref(-1),
      polygon: ref([])
    }
    const workspace = useAnnotationWorkspace({
      state,
      enabled: () => !fieldMode,
      api,
      apiFetch: async () => ({
        ok: true,
        blob: async () => new Blob(['original'], { type: 'image/png' })
      }),
      resourceUrl: (url) => url.replace('/api/', '/vision-api/'),
      restore: async (draft) => {
        state.images.value = draft.images
        state.classes.value = draft.classes
        state.currentIndex.value = draft.images.findIndex(
          (image) => image.assetId === draft.current_image_id
        )
        state.currentClass.value = draft.current_class
        state.tool.value = draft.tool
        state.selected.value = draft.selected_annotation
        state.polygon.value = draft.draft_polygon
      }
    })
    return { workspace, state }
  }
  const add = (state) => {
    state.images.value.push({
      name: 'part.png',
      url: 'data:image/png;base64,original',
      width: 100,
      height: 80,
      annotations: [
        { class: 0, x: 0.1, y: 0.2, width: 0.3, height: 0.4 },
        {
          class: 1,
          type: 'polygon',
          points: [
            { x: 0.1, y: 0.2 },
            { x: 0.4, y: 0.2 },
            { x: 0.3, y: 0.5 }
          ]
        }
      ]
    })
    state.currentIndex.value = 0
    state.currentClass.value = 1
    state.selected.value = 1
    state.tool.value = 'polygon'
    state.polygon.value = [{ x: 0.2, y: 0.3 }]
  }
  return {
    create,
    add,
    payloads,
    get saved() {
      return saved
    },
    get uploads() {
      return uploads
    },
    set failSave(value) {
      failSave = value
    },
    set failLoad(value) {
      failLoad = value
    },
    set fieldMode(value) {
      fieldMode = value
    },
    set interceptSave(value) {
      interceptSave = value
    }
  }
}

test('离开前 flush 保存原图和几何，新组件恢复类别、图片、选中项与未完成多边形', async () => {
  const backend = fixture()
  const first = backend.create()
  await first.workspace.load()
  backend.add(first.state)
  assert.equal(await first.workspace.flush(), true)
  assert.equal(backend.uploads, 1)
  first.workspace.dispose()
  const reopened = backend.create()
  try {
    assert.equal(await reopened.workspace.load(), true)
    assert.equal(reopened.state.images.value[0].annotations.length, 2)
    assert.equal(
      reopened.state.images.value[0].annotations[0].width,
      0.3,
      '持久化不能重复归一化坐标'
    )
    assert.equal(
      reopened.state.images.value[0].url,
      '/vision-api/annotation/workspace/images/asset-1'
    )
    assert.deepEqual(reopened.state.classes.value, ['screw', 'scratch'])
    assert.equal(reopened.state.currentClass.value, 1)
    assert.equal(reopened.state.currentIndex.value, 0)
    assert.equal(reopened.state.selected.value, 1)
    assert.deepEqual(reopened.state.polygon.value, [{ x: 0.2, y: 0.3 }])
    assert.equal(reopened.workspace.dirty.value, false)
    reopened.state.images.value[0].annotations[0].x = 0.25
    await reopened.workspace.flush()
    assert.equal(backend.uploads, 1, '已落盘原图不重复上传')
  } finally {
    reopened.workspace.dispose()
  }
})

test('保存过程中继续编辑时串行提交新快照，旧响应不会吞掉最后修改', async () => {
  const backend = fixture()
  const { workspace, state } = backend.create()
  try {
    await workspace.load()
    backend.add(state)
    await workspace.flush()
    let release
    let entered
    const started = new Promise((resolve) => {
      entered = resolve
    })
    backend.interceptSave = () =>
      new Promise((resolve) => {
        release = resolve
        entered()
      })
    state.images.value[0].annotations[0].x = 0.3
    const saving = workspace.flush()
    await started
    state.images.value[0].annotations[0].x = 0.6
    backend.interceptSave = undefined
    release()
    assert.equal(await saving, true)
    assert.equal(backend.saved.images[0].annotations[0].x, 0.6)
    assert.deepEqual(
      backend.payloads.map((payload) => payload.revision),
      [0, 1, 2]
    )
    assert.equal(workspace.dirty.value, false)
  } finally {
    workspace.dispose()
  }
})

test('网络保存失败保留脏状态，重试复用已上传原图；删除全部图片也持久化', async () => {
  const backend = fixture()
  const { workspace, state } = backend.create()
  try {
    await workspace.load()
    backend.add(state)
    backend.failSave = true
    assert.equal(await workspace.flush(), false)
    assert.equal(workspace.dirty.value, true)
    assert.match(workspace.error.value, /网络/)
    backend.failSave = false
    assert.equal(await workspace.flush(), true)
    assert.equal(backend.uploads, 1)
    state.images.value = []
    state.currentIndex.value = -1
    state.selected.value = -1
    state.polygon.value = []
    await workspace.flush()
    assert.deepEqual(backend.saved.images, [])
  } finally {
    workspace.dispose()
  }
})

test('工作区加载失败时禁止空列表覆盖已有平台数据', async () => {
  const backend = fixture()
  const { workspace, state } = backend.create()
  try {
    backend.failLoad = true
    assert.equal(await workspace.load(), false)
    backend.add(state)
    assert.equal(await workspace.flush(), false)
    assert.equal(backend.payloads.length, 0)
    assert.equal(backend.uploads, 0)
  } finally {
    workspace.dispose()
  }
})

test('切换到现场复核时不把样本覆盖进普通草稿，返回后能恢复普通标注', async () => {
  const backend = fixture()
  const { workspace, state } = backend.create()
  try {
    await workspace.load()
    backend.add(state)
    await workspace.flush()
    const revision = backend.saved.revision
    workspace.pause()
    backend.fieldMode = true
    state.images.value = [
      { fieldSampleId: '现场样本', name: 'field.png', url: '/field', annotations: [] }
    ]
    assert.equal(await workspace.flush(), true)
    assert.equal(backend.saved.revision, revision)
    backend.fieldMode = false
    await workspace.load()
    assert.equal(state.images.value[0].name, 'part.png')
  } finally {
    workspace.dispose()
  }
})

test('清空成功后重新打开仍为空，类别保留，失败时页面及平台原草稿都保留', async () => {
  const backend = fixture()
  const first = backend.create()
  try {
    await first.workspace.load()
    backend.add(first.state)
    await first.workspace.flush()
    backend.failSave = true
    assert.equal(await first.workspace.clear(), false)
    assert.equal(first.state.images.value.length, 1)
    assert.equal(backend.saved.images.length, 1)
    assert.equal(first.workspace.ready.value, true)
    backend.failSave = false
    assert.equal(await first.workspace.clear(), true)
    assert.equal(first.state.images.value.length, 0)
    assert.deepEqual(first.state.classes.value, ['screw', 'scratch'])
    assert.equal(first.state.currentIndex.value, -1)
    assert.equal(first.workspace.dirty.value, false)
    const reopened = backend.create()
    try {
      await reopened.workspace.load()
      assert.deepEqual(reopened.state.images.value, [])
      assert.deepEqual(reopened.state.classes.value, ['screw', 'scratch'])
    } finally {
      reopened.workspace.dispose()
    }
  } finally {
    first.workspace.dispose()
  }
})

test('清空等待正在进行的自动保存结束，最后提交空草稿，不被旧响应恢复', async () => {
  const backend = fixture()
  const { workspace, state } = backend.create()
  try {
    await workspace.load()
    backend.add(state)
    await workspace.flush()
    let release
    let entered
    const started = new Promise((resolve) => {
      entered = resolve
    })
    backend.interceptSave = () =>
      new Promise((resolve) => {
        release = resolve
        entered()
      })
    state.images.value[0].annotations[0].x = 0.45
    const saving = workspace.flush()
    await started
    const clearing = workspace.clear()
    assert.equal(state.images.value.length, 1, '平台确认前不提前删除页面内容')
    backend.interceptSave = undefined
    release()
    assert.equal(await saving, true)
    assert.equal(await clearing, true)
    assert.deepEqual(
      backend.payloads.map((payload) => payload.revision),
      [0, 1, 2]
    )
    assert.deepEqual(backend.saved.images, [])
    assert.deepEqual(state.images.value, [])
  } finally {
    workspace.dispose()
  }
})
