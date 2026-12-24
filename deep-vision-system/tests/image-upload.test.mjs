import test from 'node:test'
import assert from 'node:assert/strict'
import { defaultImagePolicy, inspectImageFile } from '../src/views/vision/utils/imageUpload.mjs'
function png(width, height) {
  const data = new Uint8Array(24),
    view = new DataView(data.buffer)
  view.setUint32(0, 0x89504e47)
  view.setUint32(4, 0x0d0a1a0a)
  view.setUint32(16, width)
  view.setUint32(20, height)
  return new Blob([data])
}
test('大图文件头预检允许24MP与64MP边界，区分像素、边长与字节超限', async () => {
  assert.equal((await inspectImageFile(png(6000, 4000))).width, 6000)
  await inspectImageFile(png(8000, 8000))
  await assert.rejects(inspectImageFile(png(8001, 8000)), /万像素/)
  await assert.rejects(inspectImageFile(png(20001, 1)), /边长/)
  await assert.rejects(inspectImageFile({ size: defaultImagePolicy.max_bytes + 1 }), /MiB/)
  await assert.rejects(
    inspectImageFile(png(6000, 4000), { ...defaultImagePolicy, max_pixels: 20000000 }),
    /万像素/
  )
})
test('JPEG文件头获取尺寸，不展开完整图片', async () => {
  const file = new Blob([
    new Uint8Array([
      255, 216, 255, 192, 0, 17, 8, 15, 160, 23, 112, 3, 1, 17, 0, 2, 17, 0, 3, 17, 0
    ])
  ])
  const info = await inspectImageFile(file)
  assert.equal(info.width, 6000)
  assert.equal(info.height, 4000)
})
