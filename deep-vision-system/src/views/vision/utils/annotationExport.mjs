/**
 * 导出为统一的 YOLO 标签格式。存在多边形时使用分割标签，混合矩形转成四个顶点，
 * 保留多边形轮廓；纯矩形工作区继续使用目标检测标签。
 */
export function prepareAnnotationExport(snapshot) {
  if (!snapshot.classes.length) throw new Error('请先设置标注类别，草稿已保留')
  const task = snapshot.images.some((image) =>
    image.annotations.some((box) => box.type === 'polygon')
  )
    ? 'segment'
    : 'detect'
  const coordinate = (value) => {
    if (!Number.isFinite(value) || value < 0 || value > 1.000001)
      throw new Error('标注坐标超出图片范围，草稿已保留')
    return Math.min(1, value)
  }
  const images = snapshot.images.map((image, index) => {
    if (![image.width, image.height].every((value) => Number.isFinite(value) && value > 0))
      throw new Error(`${image.name} 的图片尺寸无效，草稿已保留`)
    const labels = image.annotations
      .map((box) => {
        if (!Number.isInteger(box.class) || box.class < 0 || box.class >= snapshot.classes.length)
          throw new Error(`${image.name} 的标注类别无效，草稿已保留`)
        let points
        if (box.type === 'polygon') {
          if (!Array.isArray(box.points) || box.points.length < 3)
            throw new Error(`${image.name} 的多边形至少需要三个顶点，草稿已保留`)
          // 画布和草稿使用归一化顶点，不能再次除以图片尺寸。
          points = box.points.map((point) => ({ x: coordinate(point.x), y: coordinate(point.y) }))
        } else {
          let { x, y, width, height } = box
          if (![x, y, width, height].every(Number.isFinite) || width <= 0 || height <= 0)
            throw new Error(`${image.name} 的矩形坐标无效，草稿已保留`)
          if ([x, y, width, height].some((value) => value > 1)) {
            x /= image.width
            width /= image.width
            y /= image.height
            height /= image.height
          }
          x = coordinate(x)
          y = coordinate(y)
          const right = coordinate(x + width),
            bottom = coordinate(y + height)
          if (task === 'detect')
            return [box.class, x + width / 2, y + height / 2, width, height]
              .map((value, i) => (i ? value.toFixed(6) : value))
              .join(' ')
          points = [
            { x, y },
            { x: right, y },
            { x: right, y: bottom },
            { x, y: bottom }
          ]
        }
        const area =
          Math.abs(
            points.reduce((sum, point, i) => {
              const next = points[(i + 1) % points.length]
              return sum + point.x * next.y - next.x * point.y
            }, 0)
          ) / 2
        if (area < 1e-12) throw new Error(`${image.name} 的多边形面积为零，草稿已保留`)
        return `${box.class} ${points.flatMap((point) => [point.x.toFixed(6), point.y.toFixed(6)]).join(' ')}`
      })
      .join('\n')
    // 独立编号避免同名图片/不同后缀的标签在 ZIP 中互相覆盖。
    const suffix = image.name.match(/\.[a-zA-Z0-9]+$/)?.[0] || '.png'
    const stem = `${String(index + 1).padStart(6, '0')}_${image.name.replace(/\.[^/.]+$/, '').replace(/[\\/:*?"<>|]/g, '_')}`
    return { ...image, exportName: stem + suffix, labelName: stem + '.txt', labels }
  })
  return { task, images }
}
