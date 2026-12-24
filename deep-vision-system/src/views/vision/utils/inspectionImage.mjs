export function inspectionLabelLines(result) {
  return (result?.label_checks || []).map((item) => ({
    ...item,
    text: `${item.label}：${item.verdict}${item.reason ? ' · ' + item.reason : ''}`
  }))
}

export function inspectionLabelTitle(result) {
  return `${result.inspection_scope?.matched_group || '整板标签'} · ${result.verdict}`
}

/** 保存带框和类别的图片，逐项判定附在图像下方。 */
export async function inspectionImageBlob(result) {
  const rows = inspectionLabelLines(result)
  if (!rows.length) return (await fetch(result.annotated_image)).blob()
  const image = new Image()
  image.src = result.annotated_image
  await image.decode()
  const canvas = document.createElement('canvas')
  canvas.width = image.naturalWidth
  const fontSize = Math.max(
    10,
    Math.min(26, Math.round(Math.min(canvas.width, image.naturalHeight) * 0.04))
  )
  const margin = Math.max(3, Math.round(fontSize * 0.4))
  const rowHeight = Math.ceil(fontSize * 1.4)
  const width = canvas.width - margin * 4
  if (width <= 0) return (await fetch(result.annotated_image)).blob()
  const capacity = Math.max(1, Math.floor((image.naturalHeight - margin * 4) / rowHeight) - 1)
  const overflow = rows.length > capacity
  const visible = rows.slice(0, overflow ? capacity - 1 : capacity)
  const height = (visible.length + 1 + Number(overflow)) * rowHeight + margin * 4
  canvas.height = image.naturalHeight + height
  const context = canvas.getContext('2d')
  context.drawImage(image, 0, 0)
  context.fillStyle = '#ffffff'
  context.fillRect(0, image.naturalHeight, canvas.width, height)
  context.font = `600 ${fontSize}px "Microsoft YaHei", sans-serif`
  context.textBaseline = 'top'
  const text = (value, color, index) => {
    context.fillStyle = color
    context.fillText(value, margin * 2, image.naturalHeight + margin * 2 + index * rowHeight, width)
  }
  text(inspectionLabelTitle(result), '#172840', 0)
  visible.forEach((item, index) =>
    text(item.text, item.verdict === 'OK' ? '#166534' : '#a61924', index + 1)
  )
  if (overflow)
    text(`另有 ${rows.length - visible.length} 项，详见工作台`, '#172840', visible.length + 1)
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (file) => (file ? resolve(file) : reject(new Error('无法编码结果图'))),
      'image/jpeg',
      0.92
    )
  )
}
