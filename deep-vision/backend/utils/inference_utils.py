"""
推理管理工具类
封装YOLO模型推理相关操作
"""

import os
import threading
from collections import OrderedDict
import time
import tempfile
import cv2
import numpy as np
from typing import Dict, List, Optional
import logging
from yolo_trainer import YOLOTrainer

logger = logging.getLogger(__name__)


class InferenceManager:
    """推理管理器"""
    
    def __init__(self):
        """初始化推理管理器"""
        self.models_cache = OrderedDict()
        self.lock = threading.RLock()
        self.max_models = int(os.getenv("MAX_CACHED_MODELS", "4"))
        self.max_sessions = int(os.getenv("MAX_VIDEO_SESSIONS", "9"))
        self.sessions = {}  # 模型缓存
    
    def get_or_load_model(self, model_path: str, session_id=None) -> YOLOTrainer:
        from core.paths import model_path as resolve_model
        from fastapi import HTTPException
        model_path = resolve_model(model_path)
        with self.lock:
            cache = self.sessions if session_id else self.models_cache
            key = session_id or model_path
            if key in cache:
                trainer = cache[key]
                if trainer.model_name == model_path:
                    if not session_id:
                        cache.move_to_end(key)
                    return trainer
                del cache[key]
            if session_id and len(cache) >= self.max_sessions:
                raise HTTPException(503, "视频会话数已达到上限")
            if not session_id and len(cache) >= self.max_models:
                cache.popitem(last=False)
            trainer = YOLOTrainer(model_name=model_path)
            trainer.load_model()
            cache[key] = trainer
            return trainer

    def release_session(self, session_id):
        with self.lock:
            self.sessions.pop(session_id, None)

    def reset_tracking(self, session_id):
        with self.lock:
            trainer = self.sessions.get(session_id)
        if trainer:
            trainer.reset_tracking()

    def invalidate(self, model_path):
        from fastapi import HTTPException
        with self.lock:
            if any(t.model_name == model_path for t in self.sessions.values()):
                raise HTTPException(409, "模型正在视频推理中，请先停止会话")
            self.models_cache.pop(model_path, None)

    def process_realtime_frame(self, image: np.ndarray, model_path: str, 
                              confidence: float = 0.25, iou_threshold: float = 0.7, session_id=None,
                              *, tracking: bool = False) -> Dict:
        """
        处理实时推理帧
        
        Args:
            image: 输入图像(RGB格式)
            model_path: 模型路径
            confidence: 置信度阈值
            iou_threshold: IoU阈值
            
        Returns:
            包含检测结果的字典
        """
        try:
            start_time = time.time()
            
            # 加载模型
            trainer = self.get_or_load_model(model_path, session_id)
            
            source = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
            if tracking:
                results = trainer.track(source=source, conf=confidence, iou=iou_threshold)
            else:
                results = trainer.predict(source=source, conf=confidence, iou=iou_threshold, save_results=False)

            # 处理结果
            detections = []
            annotated_image = image.copy()
            
            if results and len(results) > 0:
                result = results[0]
                # 绘制标注
                annotated_image = result.plot()
                # 转换回RGB格式
                annotated_image = cv2.cvtColor(annotated_image, cv2.COLOR_BGR2RGB)
                
                if hasattr(result, 'boxes') and result.boxes is not None:
                    boxes = result.boxes
                    detections = self._extract_detections(boxes, result)
            
            inference_time = (time.time() - start_time) * 1000  # 转换为毫秒
            
            return {
                "detections": detections,
                "detections_count": len(detections),
                "annotated_image": annotated_image,
                "inference_time": inference_time,
                "timestamp": time.time()
            }
            
        except Exception as e:
            logger.error(f"实时推理处理失败: {e}")
            return {
                "detections": [],
                "detections_count": 0,
                "annotated_image": image,
                "inference_time": 0,
                "error": str(e),
                "timestamp": time.time()
            }
    
    def _extract_detections(self, boxes, result) -> List[Dict]:
        """
        从YOLO结果中提取检测信息
        
        Args:
            boxes: YOLO boxes对象
            result: YOLO result对象
            
        Returns:
            检测结果列表
        """
        detections = []
        
        for i in range(len(boxes)):
            # 获取边界框坐标
            box = boxes.xyxy[i].cpu().numpy()
            x1, y1, x2, y2 = box.astype(int)
            
            # 获取置信度和类别
            confidence = float(boxes.conf[i].cpu().numpy())
            class_id = int(boxes.cls[i].cpu().numpy())
            class_name = result.names[class_id] if hasattr(result, 'names') else f"class_{class_id}"
            track_id = int(boxes.id[i].cpu().numpy()) if boxes.id is not None else -1
            
            detection = {
                "id": i,
                "track_id": track_id,
                "class": class_name,
                "class_id": class_id,
                "confidence": confidence,
                "bbox": {
                    "x1": int(x1), "y1": int(y1),
                    "x2": int(x2), "y2": int(y2),
                    "width": int(x2 - x1),
                    "height": int(y2 - y1),
                    "center_x": int((x1 + x2) / 2),
                    "center_y": int((y1 + y2) / 2)
                }
            }
            detections.append(detection)
        
        return detections
    
    def clear_cache(self):
        """清空模型缓存"""
        with self.lock:
            self.models_cache.clear()
            self.sessions.clear()
        logger.info("模型缓存已清空")
    
    def get_cached_models(self) -> List[str]:
        """
        获取已缓存的模型列表
        
        Returns:
            模型路径列表
        """
        return list(self.models_cache.keys())
