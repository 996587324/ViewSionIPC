/** 父区域变换同步到安装位；不修改模型类别、预期文字或数量。 */
export function moveSlots(regions, before, after) {
  return regions.map((slot) =>
    slot.crop_name !== before.name
      ? slot
      : {
          ...slot,
          crop_name: after.name,
          x: after.x + ((slot.x - before.x) * after.width) / before.width,
          y: after.y + ((slot.y - before.y) * after.height) / before.height,
          width: (slot.width * after.width) / before.width,
          height: (slot.height * after.height) / before.height
        }
  )
}
export function slotTotal(regions, name) {
  return regions
    .filter((r) => r.crop_name === name)
    .reduce((sum, r) => sum + (Number(r.expected_count) || 0), 0)
}
export function syncTotals(crops, before, after) {
  return crops.map((crop) =>
    crop.expected_total != null && crop.expected_total === slotTotal(before, crop.name)
      ? { ...crop, expected_total: slotTotal(after, crop.name) }
      : crop
  )
}
export function distributeSlots(regions, crop, axis) {
  const children = regions.filter((r) => r.crop_name === crop.name),
    count = children.length
  if (!count) return regions
  let index = 0
  return regions.map((slot) => {
    if (slot.crop_name !== crop.name) return slot
    const i = index++,
      length = (axis === 'vertical' ? crop.height : crop.width) / count,
      gap = length * 0.08
    return {
      ...slot,
      x: axis === 'vertical' ? crop.x : crop.x + i * length + gap / 2,
      y: axis === 'vertical' ? crop.y + i * length + gap / 2 : crop.y,
      width: axis === 'vertical' ? crop.width : length - gap,
      height: axis === 'vertical' ? length - gap : crop.height
    }
  })
}
