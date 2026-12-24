import assert from 'node:assert/strict'
import { test } from 'node:test'
import { prepareAnnotationExport } from '../src/views/vision/utils/annotationExport.mjs'

const rectangle = { class: 0, x: 0.1, y: 0.2, width: 0.3, height: 0.4 }
const polygon = {
  class: 0,
  type: 'polygon',
  points: [
    { x: 0.1, y: 0.2 },
    { x: 0.8, y: 0.2 },
    { x: 0.5, y: 0.9 }
  ]
}
const prepare = (annotations) =>
  prepareAnnotationExport({
    classes: ['空调'],
    images: [{ name: 'ac.png', width: 1000, height: 800, annotations }]
  })
test('纯矩形继续导出检测格式，多边形保留全部归一化顶点', () => {
  assert.equal(prepare([rectangle]).images[0].labels, '0 0.250000 0.400000 0.300000 0.400000')
  const result = prepare([polygon])
  assert.equal(result.task, 'segment')
  assert.equal(result.images[0].labels, '0 0.100000 0.200000 0.800000 0.200000 0.500000 0.900000')
})
test('混合数据统一为分割，矩形转四角，不混用两种标签格式', () => {
  const result = prepare([rectangle, polygon])
  const rows = result.images[0].labels.split('\n')
  assert.equal(rows[0].split(' ').length, 9)
  assert.equal(rows[1].split(' ').length, 7)
  assert.equal(result.task, 'segment')
})
test('坏坐标、退化多边形及错误类别拒绝导出；像素矩形保持兼容', () => {
  for (const annotation of [
    {
      ...polygon,
      points: [
        { x: 0, y: 0 },
        { x: 0.5, y: 0.5 },
        { x: 1, y: 1 }
      ]
    },
    {
      ...polygon,
      points: [
        { x: -0.1, y: 0 },
        { x: 0.2, y: 0.1 },
        { x: 0.1, y: 0.4 }
      ]
    },
    { ...rectangle, class: 9 },
    { ...rectangle, x: NaN }
  ])
    assert.throws(() => prepare([annotation]))
  assert.equal(
    prepare([{ class: 0, x: 100, y: 160, width: 300, height: 320 }]).images[0].labels,
    prepare([rectangle]).images[0].labels
  )
})
test('同名图片标签不会覆盖，背景图仍导出空标签', () => {
  const result = prepareAnnotationExport({
    classes: ['空调'],
    images: [1, 2].map(() => ({ name: 'ac.png', width: 100, height: 100, annotations: [] }))
  })
  assert.notEqual(result.images[0].exportName, result.images[1].exportName)
  assert.notEqual(result.images[0].labelName, result.images[1].labelName)
  assert.equal(result.images[0].labels, '')
})
