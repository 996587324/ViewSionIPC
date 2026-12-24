import test from 'node:test'
import assert from 'node:assert/strict'
import {
  moveSlots,
  slotTotal,
  syncTotals,
  distributeSlots
} from '../src/views/vision/utils/recipeGroups.mjs'
test('父端子组移动、缩放和重命名同步安装位，保留文字与数量', () => {
  const before = { name: '组1', x: 100, y: 100, width: 200, height: 100 },
    after = { name: '组2', x: 200, y: 300, width: 400, height: 200 }
  const slot = {
    name: 'U',
    crop_name: '组1',
    x: 120,
    y: 110,
    width: 60,
    height: 20,
    label: 'IPM1-U',
    expected_count: 1,
    expected_text: 'IPM1-U'
  }
  const next = moveSlots([slot], before, after)[0]
  assert.deepEqual([next.x, next.y, next.width, next.height], [240, 320, 120, 40])
  assert.equal(next.crop_name, '组2')
  assert.equal(next.expected_text, 'IPM1-U')
})
test('均分安装位不重叠，自动数量合计保留手工指定的不同总数', () => {
  const crop = { name: '组', x: 0, y: 0, width: 300, height: 300, expected_total: 2 }
  const slots = ['U', 'V', 'W'].map((name) => ({ name, crop_name: '组', expected_count: 1 }))
  const next = distributeSlots(slots, crop, 'vertical')
  assert.ok(next[0].y + next[0].height < next[1].y)
  assert.equal(slotTotal(next, '组'), 3)
  assert.equal(syncTotals([crop], slots.slice(0, 2), slots)[0].expected_total, 3)
  assert.equal(
    syncTotals([{ ...crop, expected_total: 5 }], slots.slice(0, 2), slots)[0].expected_total,
    5
  )
})
