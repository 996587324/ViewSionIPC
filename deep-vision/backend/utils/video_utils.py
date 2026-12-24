"""
视频处理工具类
封装视频捕获、帧提取等操作
"""

import os
from urllib.parse import urlsplit
from core.paths import within
from core.streams import LatestCapture
import cv2
import numpy as np
import logging
from typing import Optional, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)


class VideoProcessor:
    """视频处理器"""
    
    def __init__(self):
        """初始化视频处理器"""
        self.captures = {}  # 存储视频捕获对象
    
    def create_capture(self, source_type: str, source_url: str = "") -> Optional[cv2.VideoCapture]:
        """
        创建视频捕获对象
        
        Args:
            source_type: 视频源类型(webcam, rtsp, http, file)
            source_url: 视频源URL或文件路径
            
        Returns:
            cv2.VideoCapture对象,失败返回None
        """
        cap = None
        try:
            if source_type == "webcam":
                cap = cv2.VideoCapture(0)
            elif source_type in ["rtsp", "http"]:
                allowed = {host.strip() for host in os.getenv('VIDEO_ALLOWED_HOSTS', '').split(',') if host.strip()}
                parsed = urlsplit(source_url)
                if parsed.scheme not in ('rtsp', 'rtsps', 'http', 'https') or parsed.hostname not in allowed:
                    raise ValueError('视频源主机不在 VIDEO_ALLOWED_HOSTS 白名单中')
                cap = LatestCapture(source_url)
            elif source_type == "file":
                cap = cv2.VideoCapture(str(within(source_url, ("static/videos", "temp"))))
            else:
                raise ValueError(f"不支持的视频源类型: {source_type}")
            
            if not cap.isOpened():
                raise ValueError(f"无法打开视频源: {source_url}")
            
            return cap
        except Exception as e:
            if cap is not None:
                self.release_capture(cap)
            logger.error(f"创建视频捕获失败: {e}")
            return None
    
    def get_video_info(self, cap: cv2.VideoCapture) -> dict:
        """
        获取视频信息
        
        Args:
            cap: 视频捕获对象
            
        Returns:
            包含视频信息的字典
        """
        fps = int(cap.get(cv2.CAP_PROP_FPS))
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        duration = frame_count / fps if fps > 0 else 0
        
        return {
            "fps": fps,
            "frame_count": frame_count,
            "width": width,
            "height": height,
            "duration": duration
        }
    
    def read_frame(self, cap: cv2.VideoCapture, convert_to_rgb: bool = True) -> Optional[np.ndarray]:
        """
        从视频捕获对象读取一帧
        
        Args:
            cap: 视频捕获对象
            convert_to_rgb: 是否转换为RGB格式
            
        Returns:
            图像帧,失败返回None
        """
        try:
            ret, frame = cap.read()
            if not ret:
                return None
            
            if convert_to_rgb:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            return frame
        except Exception as e:
            logger.error(f"读取视频帧失败: {e}")
            return None
    
    def get_frame_at_position(self, cap: cv2.VideoCapture, frame_index: int, 
                             convert_to_rgb: bool = True) -> Optional[np.ndarray]:
        """
        获取指定位置的帧
        
        Args:
            cap: 视频捕获对象
            frame_index: 帧索引
            convert_to_rgb: 是否转换为RGB格式
            
        Returns:
            图像帧,失败返回None
        """
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            return self.read_frame(cap, convert_to_rgb)
        except Exception as e:
            logger.error(f"获取指定帧失败: {e}")
            return None
    
    def reset_to_start(self, cap: cv2.VideoCapture):
        """
        重置视频到开始位置
        
        Args:
            cap: 视频捕获对象
        """
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    
    def release_capture(self, cap: cv2.VideoCapture):
        """
        释放视频捕获对象
        
        Args:
            cap: 视频捕获对象
        """
        try:
            if cap is not None:
                cap.release()
        except Exception as e:
            logger.error(f"释放视频捕获失败: {e}")
    
    def register_capture(self, session_id: str, cap: cv2.VideoCapture):
        """
        注册视频捕获对象到管理器
        
        Args:
            session_id: 会话ID
            cap: 视频捕获对象
        """
        self.captures[session_id] = cap
    
    def get_capture(self, session_id: str) -> Optional[cv2.VideoCapture]:
        """
        获取注册的视频捕获对象
        
        Args:
            session_id: 会话ID
            
        Returns:
            视频捕获对象,不存在返回None
        """
        return self.captures.get(session_id)
    
    def cleanup_capture(self, session_id: str):
        """
        清理指定的视频捕获资源
        
        Args:
            session_id: 会话ID
        """
        cap = self.captures.pop(session_id, None)
        if cap is not None:
            try:
                cap.release()
                logger.info(f"清理视频捕获资源: {session_id}")
            except Exception as e:
                logger.error(f"清理视频捕获失败: {e}")
    
    def cleanup_all(self):
        """清理所有视频捕获资源"""
        for session_id in list(self.captures.keys()):
            self.cleanup_capture(session_id)
