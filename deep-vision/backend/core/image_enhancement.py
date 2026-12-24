"""检测输入的亮度增强。定位、OCR 与原图保存仍使用原始图像。"""
import cv2
import numpy as np


def enhance_image(frame, config):
    if not config.enabled:
        return frame
    # 固定顺序：亮度/对比度、Gamma，再对 LAB 亮度通道执行 CLAHE。
    values = np.arange(256, dtype=np.float64)
    values = np.clip(values * config.contrast + config.brightness, 0, 255)
    values = np.power(values / 255.0, config.gamma) * 255
    lookup = np.floor(values + .5).astype(np.uint8)
    result = cv2.LUT(frame, lookup)
    if config.clahe_enabled:
        lab = cv2.cvtColor(result, cv2.COLOR_BGR2LAB)
        light, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=config.clahe_clip_limit,
                                tileGridSize=(config.clahe_grid_size, config.clahe_grid_size))
        result = cv2.cvtColor(cv2.merge((clahe.apply(light), a, b)), cv2.COLOR_LAB2BGR)
    return result
