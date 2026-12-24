import test from 'node:test'
import assert from 'node:assert/strict'
import {
  coordinateValue,
  pixelValue,
  resizeGeometry
} from '../src/views/vision/utils/relativeGeometry.mjs'

test('百分比输入与像素坐标对应，横纵方向分别使用图片宽高', () => {
  assert.equal(coordinateValue(600, 'x', 6000, 8000), 10)
  assert.equal(coordinateValue(800, 'y', 6000, 8000), 10)
  assert.equal(pixelValue(10, 'width', 3000, 4000), 300)
  assert.equal(pixelValue(10, 'height', 3000, 4000), 400)
})

test('重复切换图片使用自身参考尺寸，父子区域、定位基准及规则一起换算，不重复缩放', () => {
  const box = { name: 'group', x: 600, y: 800, width: 1200, height: 1600, expected_total: 3 }
  const input = {
    geometry_mode: 'relative',
    image_width: 6000,
    image_height: 8000,
    crops: [box],
    regions: [{ ...box, label: 'U', crop_name: 'group', expected_count: 1 }],
    alignment: { primary: { ...box }, auxiliaries: [] }
  }
  const half = resizeGeometry(input, 3000, 4000)
  assert.equal(half.crops[0].x, 300)
  assert.equal(half.regions[0].height, 800)
  assert.equal(half.alignment.primary.y, 400)
  assert.deepEqual(resizeGeometry(half, 3000, 4000), half)
  assert.deepEqual(resizeGeometry(half, 6000, 8000), {
    ...input,
    alignment: { ...input.alignment, auxiliaries: [] }
  })
  assert.equal(input.crops[0].x, 600)
})

test('固定像素不自动换算，相邻边界保持一致，过小区域明确报错', () => {
  const settings = {
    geometry_mode: 'pixel',
    image_width: 1000,
    image_height: 1000,
    crops: [{ name: 'small', x: 0, y: 0, width: 1, height: 1 }],
    regions: []
  }
  assert.equal(resizeGeometry(settings, 500, 500).image_width, 1000)
  assert.throws(() => resizeGeometry(settings, 1, 1, true), /不足1像素/)
  const half = resizeGeometry(
    {
      geometry_mode: 'relative',
      image_width: 100,
      image_height: 100,
      crops: [{ name: 'half', x: 1, y: 1, width: 20, height: 20 }]
    },
    50,
    50
  )
  assert.equal(half.crops[0].x, 1)
  assert.equal(half.crops[0].width, 10)
})
