"""
图像处理工具类
封装图像编解码、转换等操作
"""

import base64
import io
import cv2
import numpy as np
from PIL import Image
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class ImageProcessor:
    """图像处理器"""
    
    @staticmethod
    def decode_base64_image(base64_string: str) -> Optional[np.ndarray]:
        """
        解码base64图片为numpy数组
        
        Args:
            base64_string: base64编码的图片字符串
            
        Returns:
            numpy数组格式的图片,失败返回None
        """
        try:
            if len(base64_string) > 8 * 1024**2:
                raise ValueError("图像数据超过8MB")
            # 移除data URL前缀
            if ',' in base64_string:
                base64_string = base64_string.split(',')[1]
            
            # 解码base64
            image_data = base64.b64decode(base64_string)
            
            # 转换为PIL图片
            pil_image = Image.open(io.BytesIO(image_data))
            
            if pil_image.width * pil_image.height > 25_000_000:
                raise ValueError("图像像素数超限")
            # 转换为RGB格式
            if pil_image.mode != 'RGB':
                pil_image = pil_image.convert('RGB')
            
            # 转换为numpy数组
            image_array = np.array(pil_image)
            
            return image_array
        except Exception as e:
            logger.error(f"解码base64图片失败: {e}")
            return None
    
    @staticmethod
    def encode_image_to_base64(image: np.ndarray, quality: int = 85) -> Optional[str]:
        """
        将numpy图片数组编码为base64
        
        Args:
            image: numpy数组格式的图片
            quality: JPEG质量(1-100)
            
        Returns:
            base64编码的图片字符串,失败返回None
        """
        try:
            # 转换为PIL图片
            pil_image = Image.fromarray(image)
            
            # 保存到字节流
            buffer = io.BytesIO()
            pil_image.save(buffer, format='JPEG', quality=quality)
            
            # 编码为base64
            image_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
            
            return f"data:image/jpeg;base64,{image_base64}"
        except Exception as e:
            logger.error(f"编码图片为base64失败: {e}")
            return None
    
    @staticmethod
    def convert_bgr_to_rgb(image: np.ndarray) -> np.ndarray:
        """
        将BGR格式图片转换为RGB格式
        
        Args:
            image: BGR格式的图片
            
        Returns:
            RGB格式的图片
        """
        return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    
    @staticmethod
    def convert_rgb_to_bgr(image: np.ndarray) -> np.ndarray:
        """
        将RGB格式图片转换为BGR格式
        
        Args:
            image: RGB格式的图片
            
        Returns:
            BGR格式的图片
        """
        return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    
    @staticmethod
    def get_image_size(image: np.ndarray) -> tuple:
        """
        获取图片尺寸
        
        Args:
            image: numpy数组格式的图片
            
        Returns:
            (height, width)元组
        """
        return image.shape[:2]
    
    @staticmethod
    def resize_image(image: np.ndarray, target_size: tuple) -> np.ndarray:
        """
        调整图片大小
        
        Args:
            image: 原始图片
            target_size: 目标大小(width, height)
            
        Returns:
            调整后的图片
        """
        return cv2.resize(image, target_size)
