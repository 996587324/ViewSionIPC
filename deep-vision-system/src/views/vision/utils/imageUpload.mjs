/** 仅读取文件头做预检，不在手机上展开数千万像素的画布。最终以服务端校验为准。 */
export const defaultImagePolicy = {
  max_pixels: 64000000,
  max_bytes: 64 * 1024 ** 2,
  max_side: 20000,
  preview_side: 1600
}
export async function inspectImageFile(file, policy = defaultImagePolicy) {
  if (file.size > policy.max_bytes)
    throw new Error(
      `图片文件 ${(file.size / 1024 ** 2).toFixed(1)} MiB，超过 ${policy.max_bytes / 1024 ** 2} MiB 上限`
    )
  const view = new DataView(await file.slice(0, 256 * 1024).arrayBuffer())
  let width, height
  if (
    view.byteLength >= 24 &&
    view.getUint32(0) === 0x89504e47 &&
    view.getUint32(4) === 0x0d0a1a0a
  ) {
    width = view.getUint32(16)
    height = view.getUint32(20)
  } else if (view.byteLength >= 4 && view.getUint16(0) === 0xffd8) {
    let offset = 2
    while (offset + 4 <= view.byteLength) {
      if (view.getUint8(offset) !== 255) break
      const marker = view.getUint8(offset + 1),
        length = view.getUint16(offset + 2)
      if (marker === 0xda || marker === 0xd9 || length < 2) break
      if (
        [0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf].includes(
          marker
        ) &&
        offset + 9 <= view.byteLength
      ) {
        height = view.getUint16(offset + 5)
        width = view.getUint16(offset + 7)
        break
      }
      offset += 2 + length
    }
  }
  if (width && height) {
    if (width > policy.max_side || height > policy.max_side)
      throw new Error(`图片 ${width}×${height}，边长超过 ${policy.max_side} 像素上限`)
    if (width * height > policy.max_pixels)
      throw new Error(
        `图片 ${width}×${height}（${(width * height) / 10000} 万像素），超过 ${policy.max_pixels / 10000} 万像素上限`
      )
  }
  return { width, height, size: file.size }
}
