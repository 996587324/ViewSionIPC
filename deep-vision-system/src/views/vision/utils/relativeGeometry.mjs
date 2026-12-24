/** 百分比用于配方定义；像素用于当前画布和原图裁剪。按边界取整以保持相邻区域衔接。 */
export function coordinateValue(value, key, width, height, unit = 'percent') {
  const size = key === 'x' || key === 'width' ? width : height
  return unit === 'pixel' ? value : size > 0 ? (value / size) * 100 : 0
}

export function pixelValue(value, key, width, height, unit = 'percent') {
  if (!Number.isFinite(value)) return null
  const size = key === 'x' || key === 'width' ? width : height
  return Math.round(unit === 'pixel' ? value : (value / 100) * size)
}

export function resizeGeometry(settings, width, height, force = false) {
  if (settings.geometry_mode === 'pixel' && !force) return JSON.parse(JSON.stringify(settings))
  const oldWidth = settings.image_width,
    oldHeight = settings.image_height
  if (!(oldWidth > 0 && oldHeight > 0 && width > 0 && height > 0))
    throw new Error('缺少参考图像尺寸，无法换算区域百分比')
  if (oldWidth === width && oldHeight === height) return JSON.parse(JSON.stringify(settings))
  const box = (value) => {
    const x = Math.round((value.x / oldWidth) * width),
      y = Math.round((value.y / oldHeight) * height)
    const right = Math.round(((value.x + value.width) / oldWidth) * width)
    const bottom = Math.round(((value.y + value.height) / oldHeight) * height)
    if (right <= x || bottom <= y)
      throw new Error(value.name + ' 在当前分辨率下不足1像素，请提高分辨率或调整区域')
    return { ...value, x, y, width: right - x, height: bottom - y }
  }
  return {
    ...JSON.parse(JSON.stringify(settings)),
    image_width: width,
    image_height: height,
    crops: (settings.crops || []).map(box),
    regions: (settings.regions || []).map(box),
    alignment: {
      ...JSON.parse(JSON.stringify(settings.alignment || {})),
      primary: settings.alignment?.primary ? box(settings.alignment.primary) : null,
      auxiliaries: (settings.alignment?.auxiliaries || []).map(box)
    }
  }
}
