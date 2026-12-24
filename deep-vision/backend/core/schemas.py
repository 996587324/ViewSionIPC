"""Validated HTTP and websocket contracts."""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any, Literal

class TrainingConfig(BaseModel):
    """训练配置"""
    model_name: str = "yolov8n.pt"
    allow_class_changes: bool = False  # 自定义权重类别变化须由用户明确核对。
    epochs: int = Field(100, ge=1, le=10000)
    batch_size: int = Field(16, ge=1, le=256)
    img_size: int = Field(640, ge=32, le=4096)
    device: str = "auto"
    learning_rate: float = Field(0.01, gt=0, le=1)
    patience: int = Field(30, ge=0, le=10000)  # 连续多少轮验证未改善后早停；0=关闭。
    horizontal_flip: float = Field(0.5, ge=0, le=1)
    vertical_flip: float = Field(0.0, ge=0, le=1)
    mosaic: float = Field(1.0, ge=0, le=1)
    close_mosaic: int = Field(10, ge=0, le=10000)
    seed: int = Field(0, ge=0, le=2147483647)
    backgrounds_confirmed: bool = False  # 已核对空标签确实是背景，允许提交训练。
    review_confirmed: bool = False  # 已人工复核派生候选数据集。
    class_names: List[str] = Field(default_factory=list)  # 不提供默认值，使用数据集中已有的类别
    project_name: str = "training_project"
    auto_export_onnx: bool = True
    delivery_device_id: str = Field(default='', max_length=100)


class InferenceConfig(BaseModel):
    """推理配置"""
    confidence: float = Field(0.25, ge=0, le=1)
    iou_threshold: float = Field(0.7, ge=0, le=1)
    max_detections: int = Field(100, ge=1, le=1000)
    save_results: bool = True


class OptimizedInferenceConfig(BaseModel):
    """优化的推理配置 - 针对特定模型优化"""
    confidence: float = 0.015  # 二维码识别优化阈值
    iou_threshold: float = 0.1  # 二维码识别优化IoU
    max_detections: int = Field(100, ge=1, le=1000)
    save_results: bool = True
    model_type: str = "qr_code"  # 模型类型标识


class ExportConfig(BaseModel):
    """导出配置"""
    format: str = Field("onnx", pattern="^(onnx|torchscript|tflite|coreml)$")  # onnx, torchscript, tflite, coreml
    optimize: bool = True
    half_precision: bool = False
    img_size: int = Field(640, ge=32, le=4096)


class TaskStatus(BaseModel):
    """任务状态"""
    task_id: str
    status: Literal["pending", "running", "pausing", "paused", "cancelling", "cancelled", "completed", "failed"]
    progress: float = 0.0
    message: str = ""
    created_at: str
    updated_at: str
    results: Optional[Dict[str, Any]] = None


class RealtimeConfig(BaseModel):
    """实时推理配置"""
    model_path: str = "yolov8n.pt"
    inference_mode: Literal["detect", "track"] = "detect"
    confidence: float = Field(0.25, ge=0, le=1)
    iou_threshold: float = Field(0.7, ge=0, le=1)
    max_fps: int = Field(10, ge=1, le=60)  # 最大帧率
    frame_skip: int = Field(1, ge=1, le=120)  # 跳帧数
    save_frames: bool = False
    show_labels: bool = True
    show_confidence: bool = True
    source_type: Literal["webcam", "rtsp", "http", "file"] = "webcam"  # webcam, rtsp, http, file
    source_url: str = ""  # RTSP/HTTP URL或文件路径
    loop_video: bool = True  # 视频文件是否循环播放


class VideoSourceConfig(BaseModel):
    """视频源配置"""
    source_type: Literal["webcam", "rtsp", "http", "file"]  # webcam, rtsp, http, file
    source_url: str = ""  # 源地址
    name: str = ""  # 源名称
    resolution: str = "640x480"  # 分辨率
    fps: int = Field(30, ge=1, le=120)  # 帧率


class RealtimeStats(BaseModel):
    """实时推理统计"""
    session_id: str
    frames_processed: int = 0
    total_detections: int = 0
    avg_inference_time: float = 0.0
    current_fps: float = 0.0
    start_time: str
    last_update: str


class GridSession(BaseModel):
    """九宫格会话配置"""
    grid_id: str
    grid_name: str = "九宫格监控"
    grid_size: str = "3x3"  # 支持2x2, 3x3, 2x3等
    sessions: List[str] = Field(default_factory=list)  # 包含的session_id列表
    created_at: str
    is_active: bool = True


class GridConfig(BaseModel):
    """九宫格配置"""
    grid_name: str = "九宫格监控"
    grid_size: str = "3x3"
    video_sources: List[Dict[str, Any]] = Field(default_factory=list, max_length=9)  # 视频源配置列表
    shared_model: str = "yolov8n.pt"
    shared_confidence: float = Field(0.25, ge=0, le=1)
    shared_iou_threshold: float = Field(0.7, ge=0, le=1)
    max_fps: int = Field(10, ge=1, le=60)

