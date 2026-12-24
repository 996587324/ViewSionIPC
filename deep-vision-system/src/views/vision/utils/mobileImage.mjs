/** 手机图片统一方向后等比例缩放。结果坐标对应处理后的检测图，而非相机原始像素。 */
export function fittedSize(width, height, maxSide = 2560) {
  if (!(width > 0 && height > 0 && Number.isFinite(width) && Number.isFinite(height)))
    throw new Error('图片尺寸无效')
  const scale = Math.min(1, maxSide / Math.max(width, height))
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale))
  }
}

export async function canvasPhoto(source, width, height, maxSide = 2560) {
  const size = fittedSize(width, height, maxSide)
  const canvas = document.createElement('canvas')
  canvas.width = size.width
  canvas.height = size.height
  const context = canvas.getContext('2d')
  if (!context) throw new Error('当前浏览器无法处理图片，请更换浏览器重试')
  context.drawImage(source, 0, 0, size.width, size.height)
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.94))
  canvas.width = 0
  canvas.height = 0
  if (!blob) throw new Error('图片转换失败，请重新拍摄')
  return { file: new File([blob], 'photo.jpg', { type: 'image/jpeg' }), ...size }
}

export async function preparePhoto(file, { maxSide = 2560, maxBytes = 64 * 1024 ** 2 } = {}) {
  if (file.size > maxBytes)
    throw new Error(`原照片超过 ${maxBytes / 1024 ** 2} MiB，请先裁剪或选择较小照片`)
  if (typeof createImageBitmap === 'function') {
    let bitmap
    try {
      bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
    } catch {
      /* 对不支持该解码方式的浏览器尝试Image解码。 */
    }
    if (bitmap) {
      try {
        return await canvasPhoto(bitmap, bitmap.width, bitmap.height, maxSide)
      } finally {
        bitmap.close()
      }
    }
  }
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    await new Promise((resolve, reject) => {
      image.onload = resolve
      image.onerror = () => reject(new Error('无法读取照片，请使用JPEG/PNG格式或重新拍摄'))
      image.src = url
    })
    return await canvasPhoto(image, image.naturalWidth, image.naturalHeight, maxSide)
  } finally {
    URL.revokeObjectURL(url)
  }
}
