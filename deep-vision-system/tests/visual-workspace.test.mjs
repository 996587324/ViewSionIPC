import test from 'node:test'
import assert from 'node:assert/strict'
import {
  defaultWorkspace,
  rectangle,
  cropBounds,
  isStale,
  cameraPool
} from '../src/views/vision/utils/visualWorkspace.mjs'

test('layout changes retain cell nine and independent model parameters', () => {
  const workspace = defaultWorkspace()
  workspace.cells[8].source_id = 'last'
  workspace.cells[8].settings.regions.push({ name: 'last-region' })
  workspace.cells[8].settings.confidence = 0.9
  workspace.layout = '1x1'
  workspace.layout = '3x3'
  assert.equal(workspace.cells[8].source_id, 'last')
  assert.equal(workspace.cells[0].source_id, '')
  assert.equal(workspace.cells[0].settings.confidence, 0.5)
  assert.deepEqual(workspace.cells[0].settings.regions, [])
})
test('ROI reverse drag and borders use original pixels', () => {
  assert.deepEqual(rectangle({ x: 300, y: 150 }, { x: -10, y: -5 }, 200, 100), {
    x: 0,
    y: 0,
    width: 200,
    height: 100
  })
  assert.deepEqual(rectangle({ x: 20, y: 30 }, { x: 5, y: 10 }, 200, 100), {
    x: 5,
    y: 10,
    width: 15,
    height: 20
  })
  assert.deepEqual(cropBounds({ x: 10.9, y: 8.1, width: 100, height: 60 }, 100, 64), {
    x: 10,
    y: 8,
    width: 90,
    height: 56
  })
})
test('expired frames do not present old boxes as live results', () => {
  assert.equal(isStale(1000, 6001), true)
  assert.equal(isStale(1000, 3000), false)
  assert.equal(isStale(0, 100), true)
})
test('shared camera releases tracks exactly once after the last late subscriber', async () => {
  let grant,
    opens = 0,
    stops = 0
  const acquire = cameraPool(() => {
    opens++
    return new Promise((resolve) => {
      grant = resolve
    })
  })
  const first = acquire('usb'),
    second = acquire('usb')
  grant({
    getTracks: () => [
      {
        stop() {
          stops++
        }
      }
    ]
  })
  const a = await first,
    b = await second
  a.release()
  a.release()
  assert.equal(stops, 0)
  b.release()
  assert.equal(stops, 1)
  assert.equal(opens, 1)
})
test('camera permission failure does not poison retry', async () => {
  let opens = 0
  const acquire = cameraPool(async () => {
    if (++opens === 1) throw new Error('denied')
    return { getTracks: () => [] }
  })
  await assert.rejects(acquire(), /denied/)
  const camera = await acquire()
  camera.release()
  assert.equal(opens, 2)
})
