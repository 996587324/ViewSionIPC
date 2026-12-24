import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import * as vue from 'vue'

test('候选编辑与正式工作区隔离，拖动坐标限制在原图内，审核提交修订号与修改结果', async () => {
  const cleanups = [],
    requests = []
  const box = { class: 0, type: 'rect', x: 0.1, y: 0.2, width: 0.2, height: 0.3 }
  const item = {
    id: 'candidate',
    asset_id: 'image',
    classes: ['screw'],
    status: 'pending',
    uncertain_targets: [{ x: 0.5, y: 0.5, width: 0.1, height: 0.1, reason: '线号不清' }],
    analysis: { coverage_complete: false },
    annotations: [box]
  }
  let reviewed = false
  const saved = {
    revision: 3,
    images: ['image', 'second', 'third'].map((id) => ({
      asset_id: id,
      name: id + '.png',
      annotations: []
    })),
    classes: ['screw']
  }
  const diagnostics = { missing_classes: [], repeated_classes: [] }
  globalThis.__visionAgentMocks = {
    vue: { ...vue, onUnmounted: (fn) => cleanups.push(fn) },
    messages: { ElMessage: { success() {}, info() {}, warning() {} } },
    api: {
      get: async (url) => {
        if (url === '/annotation/workspace') return structuredClone(saved)
        if (url === '/agents/standards')
          return ['front', 'side'].map((id) => ({ id, name: id, diagnostics }))
        if (url === '/agents/standard-groups')
          return [{ id: 'board', name: '板型 A', standard_ids: ['front', 'side'], diagnostics }]
        if (url === '/agents/capabilities')
          return { endpoint: 'https://example.com/chat/completions' }
        if (url === '/agents/annotation/tasks') return []
        if (url === '/agents/candidates') return reviewed ? [] : [structuredClone(item)]
        throw new Error(`Unexpected ${url}`)
      },
      post: async (url, data) => {
        requests.push({ url, data: JSON.parse(JSON.stringify(data)) })
        reviewed = true
      }
    },
    apis: { getModels: async () => ({ models: [] }), resourceUrl: (url) => url },
    useAccess: () => ({ canReview: vue.ref(true) })
  }
  const { descriptor } = parse(
    await readFile('src/views/vision/components/annotation/AnnotationAgent.vue', 'utf8')
  )
  let source = compileScript(descriptor, { id: 'agent-review-test' }).content
  source = source.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]vue['"]/g,
    (_, names) => `const {${names}} = globalThis.__visionAgentMocks.vue`
  )
  source = source.replace(
    /import\s*{([^{}]*?)}\s*from\s*['"]element-plus['"]/g,
    (_, names) => `const {${names}} = globalThis.__visionAgentMocks.messages`
  )
  source = source.replace(
    /import\s+api,\s*{([^{}]*?)}\s*from\s*['"][^'"]*utils\/api['"]/g,
    (_, names) =>
      `const api = globalThis.__visionAgentMocks.api; const {${names}} = globalThis.__visionAgentMocks.apis`
  )
  source = source.replace(
    /import\s*{\s*useAccess\s*}\s*from\s*['"][^'"]+['"]/g,
    'const useAccess = globalThis.__visionAgentMocks.useAccess'
  )
  source = source.replace(
    /import\s+AgentProviderSettings\s+from\s*['"][^'"]+['"]/g,
    'const AgentProviderSettings = {}'
  )
  try {
    const module = await import(
      'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
    )
    const panel = module.default.setup({}, { expose() {}, emit() {} })
    await panel.open('image')
    panel.candidateId.value = 'candidate'
    panel.selectCandidate()
    assert.equal(panel.boxes.value.length, 1, '待确认目标不能自动变为训练标注')
    await panel.review('accept')
    assert.equal(requests.length, 0, '未确认疑点不得审核通过')
    panel.uncertainClasses.value[0] = 0
    panel.convertTarget(0)
    assert.equal(panel.boxes.value.length, 2)
    panel.uncertainConfirmed.value = true
    panel.overlay.value = { getBoundingClientRect: () => ({ width: 200, height: 100 }) }
    panel.begin(
      { clientX: 0, clientY: 0, pointerId: 1, target: { setPointerCapture() {} } },
      0,
      false
    )
    panel.move({ clientX: 500, clientY: -500 })
    assert.equal(panel.boxes.value[0].x, 0.8)
    assert.equal(panel.boxes.value[0].y, 0)
    assert.equal(item.annotations[0].x, 0.1)
    assert.equal(saved.images[0].annotations.length, 0)
    await panel.review('accept')
    assert.equal(requests[0].data.revision, 3)
    assert.equal(requests[0].data.annotations[0].x, 0.8)
    assert.equal(requests[0].data.empty_confirmed, false)
    assert.equal(requests[0].data.uncertain_confirmed, true)
    assert.equal(requests[0].data.annotations.length, 2)
    assert.equal(panel.candidateId.value, '')

    panel.referenceKey.value = 'group:board'
    panel.assignmentTargets.value = ['third']
    panel.assignmentReference.value = 'standard:side'
    panel.assignReference()
    await vue.nextTick()
    const task = JSON.parse(JSON.stringify(panel.taskPayload()))
    assert.deepEqual(task.assignments, [
      { group_id: 'board', asset_ids: ['image', 'second'] },
      { standard_id: 'side', asset_ids: ['third'] }
    ])
    panel.assignmentTargets.value = ['third']
    panel.assignmentReference.value = 'default'
    panel.assignReference()
    assert.deepEqual(JSON.parse(JSON.stringify(panel.taskPayload().assignments)), [
      { group_id: 'board', asset_ids: ['image', 'second', 'third'] }
    ])
    panel.referenceKey.value = 'standard:front'
    assert.equal(panel.taskPayload().standard_id, 'front')
    assert.equal(panel.taskPayload().assignments, undefined)
  } finally {
    cleanups.forEach((fn) => fn())
    delete globalThis.__visionAgentMocks
  }
})
