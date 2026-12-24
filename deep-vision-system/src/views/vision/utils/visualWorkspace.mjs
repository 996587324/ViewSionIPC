// 配方、识别框及裁剪统一使用原图像素；网格位置始终保持九个独立配置。
export const layoutSize = { '1x1': 1, '2x2': 4, '2x3': 6, '3x3': 9 }
export const clone = (value) => JSON.parse(JSON.stringify(value))
export function defaultAlignment() {
  return {
    enabled: false,
    method: 'similarity',
    primary: null,
    auxiliaries: [],
    direction_degrees: 0,
    min_inliers: 10,
    min_inlier_ratio: 0.6,
    max_error: 3,
    min_scale: 0.25,
    max_scale: 4
  }
}
export function defaultTextVerification() {
  return { enabled: false, min_confidence: 0.85, rotations: [0, 180] }
}
export function defaultImageEnhancement() {
  return {
    enabled: false,
    brightness: 0,
    contrast: 1,
    gamma: 1,
    clahe_enabled: false,
    clahe_clip_limit: 2,
    clahe_grid_size: 8
  }
}
export function defaultSettings() {
  return {
    model_ref: '',
    mode: 'model',
    confidence: 0.5,
    iou: 0.45,
    image_width: 0,
    image_height: 0,
    geometry_mode: 'relative',
    image_enhancement: defaultImageEnhancement(),
    regions: [],
    defect_labels: [],
    use_location: false,
    plan_id: '',
    inference_mode: 'whole',
    crops: [],
    label_size: 'large',
    inspection_scene: 'legacy',
    allowed_labels: [],
    other_label_policy: 'ignore',
    alignment: defaultAlignment(),
    text_verification: defaultTextVerification()
  }
}
export function defaultWorkspace() {
  return {
    layout: '2x2',
    cells: Array.from({ length: 9 }, () => ({
      name: '',
      source_id: '',
      camera_device: '',
      workcell_id: '',
      inference: true,
      max_fps: 5,
      loop_video: true,
      settings: defaultSettings()
    }))
  }
}
export function rectangle(a, b, width, height) {
  const x1 = Math.max(0, Math.min(width, Math.min(a.x, b.x)))
  const y1 = Math.max(0, Math.min(height, Math.min(a.y, b.y)))
  const x2 = Math.max(0, Math.min(width, Math.max(a.x, b.x)))
  const y2 = Math.max(0, Math.min(height, Math.max(a.y, b.y)))
  return {
    x: Math.round(x1),
    y: Math.round(y1),
    width: Math.round(x2) - Math.round(x1),
    height: Math.round(y2) - Math.round(y1)
  }
}
export function cropBounds(box, width, height) {
  const x = Math.max(0, Math.floor(box.x)),
    y = Math.max(0, Math.floor(box.y))
  return {
    x,
    y,
    width: Math.max(0, Math.min(width, Math.ceil(box.x + box.width)) - x),
    height: Math.max(0, Math.min(height, Math.ceil(box.y + box.height)) - y)
  }
}
export function isStale(lastReceived, now = Date.now()) {
  return !lastReceived || now - lastReceived > 5000
}

// 同一个浏览器摄像头供多个格子共享；最后一个订阅离开后关闭设备。
export function cameraPool(getUserMedia) {
  const streams = new Map()
  return async function acquire(device = '') {
    let entry = streams.get(device)
    if (!entry) {
      entry = {
        refs: 0,
        promise: getUserMedia({
          video: device ? { deviceId: { exact: device } } : true,
          audio: false
        })
      }
      streams.set(device, entry)
    }
    entry.refs++
    try {
      const stream = await entry.promise
      let released = false
      return {
        stream,
        release() {
          if (released) return
          released = true
          if (--entry.refs === 0) {
            stream.getTracks().forEach((track) => track.stop())
            streams.delete(device)
          }
        }
      }
    } catch (error) {
      if (--entry.refs === 0) streams.delete(device)
      throw error
    }
  }
}
