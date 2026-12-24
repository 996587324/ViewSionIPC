import { fittedSize } from './mobileImage.mjs'

export async function decodeBarcodePhoto(file) {
  if (file.size > 64 * 1024 ** 2) throw new Error('照片超过 64 MiB，请裁剪后再试')
  const { BrowserMultiFormatReader } = await import('@zxing/browser')
  const reader = new BrowserMultiFormatReader()
  const url = URL.createObjectURL(file)
  const canvas = document.createElement('canvas')
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    const { width, height } = fittedSize(image.naturalWidth, image.naturalHeight)
    // 横向和竖向的一维条码分别尝试一次。
    for (const rotated of [false, true]) {
      canvas.width = rotated ? height : width
      canvas.height = rotated ? width : height
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new Error('浏览器无法处理照片，请手动输入条码')
      if (rotated) {
        ctx.translate(height, 0)
        ctx.rotate(Math.PI / 2)
      }
      ctx.drawImage(image, 0, 0, width, height)
      let code
      try {
        code = reader.decodeFromCanvas(canvas).getText().trim()
      } catch {
        continue
      }
      if (code.length > 256) throw new Error('条码超过 256 个字符，请确认拍摄的是产品条码')
      if (code) return code
    }
    throw new Error('未识别到条码，请将单个条码居中、对焦后重拍，或手动输入')
  } finally {
    URL.revokeObjectURL(url)
    canvas.width = canvas.height = 0
  }
}
