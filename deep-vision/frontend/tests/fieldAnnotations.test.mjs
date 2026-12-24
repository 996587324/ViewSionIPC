import test from 'node:test'
import assert from 'node:assert/strict'
import { toEditorBoxes, toFieldBoxes } from '../src/utils/fieldAnnotations.mjs'

test('original workcell boxes draw at correct canvas positions and survive editor roundtrip', () => {
  const original = [{ class_id: 2, x: 320, y: 180, width: 128, height: 72 }]
  const editor = toEditorBoxes(original, 1280, 720)
  assert.deepEqual(editor[0], { type: 'rect', class: 2, x: .25, y: .25, width: .1, height: .1 })
  assert.deepEqual(toFieldBoxes(editor, 1280, 720), original)
})

test('small subpixel boxes use explicit units rather than a value-based coordinate heuristic', () => {
  const original = [{ class_id: 0, x: .5, y: .25, width: .75, height: .5 }]
  assert.deepEqual(toFieldBoxes(toEditorBoxes(original, 640, 480), 640, 480), original)
})

test('reviewed empty-negative samples stay empty', () => {
  assert.deepEqual(toFieldBoxes([], 640, 480), [])
})
