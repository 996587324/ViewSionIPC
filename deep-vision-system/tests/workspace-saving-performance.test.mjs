import assert from 'node:assert/strict'
import { test } from 'node:test'
import { nextTick, ref } from 'vue'
import { useAnnotationWorkspace } from '../src/views/vision/composables/useAnnotationWorkspace.js'
import { createWorkspaceSaver } from '../src/views/vision/utils/workspaceSaver.mjs'

test('200 张图中拖动一张图，不遍历其他图片的标注', async () => {
  let otherReads = 0
  const images = Array.from({ length: 200 }, (_, index) => ({
    assetId: `asset-${index}`,
    name: `${index}.png`,
    url: `/${index}`,
    width: 100,
    height: 100,
    annotations: Array.from({ length: 20 }, () => ({
      class: 0,
      get x() {
        if (index > 0) otherReads++
        return 0.1
      },
      set x(_) {},
      y: 0.1,
      width: 0.1,
      height: 0.1
    }))
  }))
  const state = {
    images: ref(images),
    classes: ref(['part']),
    currentIndex: ref(0),
    currentClass: ref(0),
    tool: ref('rect'),
    selected: ref(-1),
    polygon: ref([])
  }
  const workspace = useAnnotationWorkspace({
    state,
    enabled: () => true,
    api: { get: async () => ({ revision: 0 }) },
    restore: async () => {}
  })
  try {
    await workspace.load()
    await nextTick()
    otherReads = 0
    for (let i = 0; i < 100; i++) state.images.value[0].annotations[0].y = 0.1 + i / 1000
    await nextTick()
    assert.equal(otherReads, 0, '连续拖动不应重新读取其他 199 张图的几何')
    assert.equal(workspace.dirty.value, true)
  } finally {
    workspace.dispose()
  }
})

const settle = () => new Promise((resolve) => setImmediate(resolve))
test('自动保存期间的新编辑重新防抖，手动保存仍会等到最新版本', async (context) => {
  context.mock.timers.enable({ apis: ['setTimeout'] })
  let value = 1,
    release
  const snapshots = []
  const saver = createWorkspaceSaver({
    read: () => value,
    onState: () => {},
    save: async (snapshot, revision) => {
      snapshots.push(snapshot)
      if (snapshots.length === 1)
        await new Promise((resolve) => {
          release = resolve
        })
      return { revision: revision + 1 }
    }
  })
  try {
    saver.markDirty()
    context.mock.timers.tick(1999)
    await settle()
    assert.equal(snapshots.length, 0)
    context.mock.timers.tick(1)
    await settle()
    value = 2
    saver.markDirty()
    release()
    await settle()
    assert.deepEqual(snapshots, [1], '自动保存响应后不能立即连续提交')
    context.mock.timers.tick(1999)
    await settle()
    assert.equal(snapshots.length, 1)
    assert.equal(await saver.flush(), true)
    assert.deepEqual(snapshots, [1, 2])
    assert.equal(saver.dirty(), false)
  } finally {
    saver.dispose()
  }
})
test('保存冲突或网络失败后不自动循环请求，保留修改等待重试', async (context) => {
  context.mock.timers.enable({ apis: ['setTimeout'] })
  let requests = 0
  const saver = createWorkspaceSaver({
    read: () => 1,
    onState: () => {},
    save: async () => {
      requests++
      throw new Error('conflict')
    }
  })
  try {
    saver.markDirty()
    context.mock.timers.tick(2000)
    await settle()
    context.mock.timers.tick(20000)
    await settle()
    assert.equal(requests, 1)
    assert.equal(saver.dirty(), true)
  } finally {
    saver.dispose()
  }
})
