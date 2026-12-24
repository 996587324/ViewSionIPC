from core.schemas import TrainingConfig, InferenceConfig, OptimizedInferenceConfig, ExportConfig, TaskStatus, RealtimeConfig, VideoSourceConfig, RealtimeStats, GridSession, GridConfig
#!/usr/bin/env python3
"""
YOLO训练和推理API服务
提供完整的YOLO模型训练、推理、导出等功能的RESTful API接口

功能包括:
- 模型训练
- 图片/视频推理
- 模型导出
- 训练状态监控
- 结果查询
"""

from fastapi import Depends, Query, Request, FastAPI, File, UploadFile, HTTPException, BackgroundTasks, WebSocket, WebSocketDisconnect, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.openapi.docs import get_swagger_ui_html, get_redoc_html
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
import os
import json
import uuid
import shutil
from pathlib import Path
import asyncio
import logging
import anyio
from datetime import datetime
import zipfile
import tempfile
import time
import base64
import cv2
import numpy as np
from PIL import Image
import io

from yolo_trainer import YOLOTrainer

# 导入工具类
from utils import (
    ImageProcessor,
    VideoProcessor,
    TaskManager,
    DatasetManager,
    InferenceManager,
    FileManager,
    ResultManager,
    constants
)

from contextlib import asynccontextmanager
from core import store
from core.paths import within, filename, model_path as resolve_model, extract_zip
from core.limits import BodyLimitMiddleware
from core.security import AccessMiddleware, bootstrap, router as auth_router
from core.inference_pool import run as run_inference

@asynccontextmanager
async def lifespan(app):
    bootstrap()
    uploaded_datasets.clear()
    video_sources.clear()
    store.import_legacy_statuses()
    load_datasets_from_disk()
    with store.connection() as db:
        for row in db.execute("SELECT id,metadata FROM resources WHERE kind='video'"):
            video_sources[row['id'].split(':', 1)[1]] = json.loads(row['metadata'])
    from core.inspection_upload import dispatch_loop
    uploader = asyncio.create_task(dispatch_loop())
    try:
        yield
    finally:
        uploader.cancel()
        await asyncio.gather(uploader, return_exceptions=True)
        with anyio.CancelScope(shield=True):
            tasks = list(stream_tasks.values())
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            stream_tasks.clear()
            await asyncio.to_thread(video_processor.cleanup_all)
            inference_manager.clear_cache()

# 设置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 创建FastAPI应用
app = FastAPI(
    lifespan=lifespan,
    title="YOLO Training & Inference API",
    description="完整的YOLO模型训练和推理API服务",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    servers=[{'url': '.', 'description': '当前 API 入口'}]
)


@app.get('/docs', include_in_schema=False)
def swagger_docs():
    # Relative schema URL works both directly and behind the /api/ proxy.
    return get_swagger_ui_html(openapi_url='openapi.json', title='Deep Vision API · Swagger')


@app.get('/redoc', include_in_schema=False)
def redoc_docs():
    return get_redoc_html(openapi_url='openapi.json', title='Deep Vision API · ReDoc')

app.add_middleware(BodyLimitMiddleware)
app.add_middleware(AccessMiddleware)
app.include_router(auth_router)
from routers.identity_admin import router as identity_router
app.include_router(identity_router)

# 初始化工具类实例
task_manager = TaskManager()
dataset_manager = DatasetManager()
video_processor = VideoProcessor()
inference_manager = InferenceManager()
image_processor = ImageProcessor()
file_manager = FileManager()
result_manager = ResultManager()

# 静态文件服务 - 创建必要的目录
file_manager.ensure_dir(constants.STATIC_DIR)
file_manager.ensure_dir(constants.RESULTS_DIR)
app.mount("/static", StaticFiles(directory="static"), name="static")

# 全局变量
uploaded_datasets = {}  # 上传的数据集信息(向后兼容)
realtime_connections = {}  # WebSocket连接管理
realtime_stats = {}  # 实时推理统计
video_sources = {}  # 视频源管理
grid_sessions = {}  # 九宫格会话管理
stream_tasks = {}
grid_connections = {}  # 九宫格WebSocket连接


def load_datasets_from_disk():
    """从磁盘加载已存在的数据集信息"""
    datasets_dir = Path(constants.DATASETS_DIR)
    if not datasets_dir.exists():
        return
    
    for dataset_id_dir in datasets_dir.iterdir():
        if dataset_id_dir.is_dir():
            dataset_id = dataset_id_dir.name
            
            # 使用DatasetManager分析数据集
            stats = dataset_manager.analyze_dataset(dataset_id_dir)
            
            # 创建数据集信息
            dataset_info = {
                "id": dataset_id,
                "name": f"数据集_{dataset_id[:8]}",
                "path": str(dataset_id_dir),
                "created_at": datetime.now().isoformat(),
                "status": constants.DATASET_STATUS_READY,
                **stats
            }
            
            dataset_info.update(store.get_resource(f"dataset:{dataset_id}") or {})
            store.save_resource(f"dataset:{dataset_id}", "dataset", dataset_info)
            uploaded_datasets[dataset_id] = dataset_info

    logger.info(f"从磁盘加载了 {len(uploaded_datasets)} 个数据集")

# 数据集元信息在应用启动阶段加载


# 数据模型定义


# 辅助函数
def generate_task_id():
    """生成唯一任务ID"""
    return task_manager.generate_id()


def decode_base64_image(base64_string: str) -> np.ndarray:
    """解码base64图片为numpy数组(包装工具类)"""
    return image_processor.decode_base64_image(base64_string)


def encode_image_to_base64(image: np.ndarray) -> str:
    """将numpy图片数组编码为base64(包装工具类)"""
    return image_processor.encode_image_to_base64(image)


def create_video_capture(source_type: str, source_url: str = "") -> cv2.VideoCapture:
    """创建视频捕获对象(包装工具类)"""
    return video_processor.create_capture(source_type, source_url)


def get_frame_from_source(session_id: str, config: RealtimeConfig, on_loop=None) -> np.ndarray:
    """从视频源获取帧"""
    try:
        # 检查是否需要创建新的视频捕获
        cap = video_processor.get_capture(session_id)
        if cap is None:
            cap = video_processor.create_capture(config.source_type, config.source_url)
            if cap is None:
                return None
            video_processor.register_capture(session_id, cap)
        
        # 读取帧
        frame = video_processor.read_frame(cap, convert_to_rgb=True)
        if frame is None:
            # 如果是视频文件且需要循环播放
            if config.source_type == "file" and config.loop_video:
                video_processor.reset_to_start(cap)
                frame = video_processor.read_frame(cap, convert_to_rgb=True)
                if frame is not None and config.inference_mode == "track":
                    inference_manager.reset_tracking(session_id)
                    if on_loop:
                        on_loop()
            
            if frame is None:
                logger.warning(f"无法读取帧: {session_id}")
                return None
        
        return frame
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取视频帧失败: {e}")
        return None


async def cancel_stream(session_id):
    task = stream_tasks.pop(session_id, None)
    if task:
        with anyio.CancelScope(shield=True):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def cleanup_video_capture(session_id: str):
    """清理视频捕获资源(包装工具类)"""
    video_processor.cleanup_capture(session_id)
    inference_manager.release_session(session_id)


async def process_server_stream(websocket, session_id: str, config: RealtimeConfig):
    """处理服务器端视频流的后台任务"""
    try:
        logger.info(f"启动服务器端视频流处理: {session_id}, 源类型: {config.source_type}")
        
        frame_interval = 1.0 / config.max_fps  # 帧间隔
        counted_ids = set()
        object_counts = {}

        def reset_counts():
            counted_ids.clear()
            object_counts.clear()
        
        while websocket in realtime_connections.values():
            start_time = time.time()
            
            # 获取视频帧
            image = await run_inference(get_frame_from_source, session_id, config, reset_counts)
            
            if image is None:
                # 如果无法获取帧，等待一段时间后重试
                await asyncio.sleep(0.1)
                continue
            
            # 处理推理
            result = await run_inference(process_realtime_frame, image, config.model_path, config, session_id)

            # 更新唯一对象计数
            if "detections" in result:
                for detection in result["detections"]:
                    track_id = detection.get("track_id")
                    if track_id is not None and track_id != -1 and track_id not in counted_ids:
                        counted_ids.add(track_id)
                        class_name = detection["class"]
                        object_counts[class_name] = object_counts.get(class_name, 0) + 1
                        logger.info(f"发现新跟踪对象: track_id={track_id}, class_name='{class_name}'")
            
            # 更新统计
            if session_id in realtime_stats:
                stats = realtime_stats[session_id]
                stats["frames_processed"] += 1
                stats["total_detections"] += result["detections_count"]
                stats["inference_times"].append(result["inference_time"])
                
                # 计算平均推理时间和FPS
                if len(stats["inference_times"]) > 30:
                    stats["inference_times"] = stats["inference_times"][-30:]
                
                avg_inference_time = sum(stats["inference_times"]) / len(stats["inference_times"])
                current_fps = 1000 / avg_inference_time if avg_inference_time > 0 else 0
                
                stats["avg_inference_time"] = avg_inference_time
                stats["current_fps"] = min(current_fps, config.max_fps)
                stats["last_update"] = datetime.now().isoformat()
                
                # 编码标注图像
                annotated_image_base64 = None
                if config.show_labels and "annotated_image" in result:
                    annotated_image_base64 = encode_image_to_base64(result["annotated_image"])
                
                # 发送结果
                response = {
                    "type": "inference_result",
                    "session_id": session_id,
                    "detections": result["detections"],
                    "detections_count": result["detections_count"],
                    "inference_time": result["inference_time"],
                    "annotated_image": annotated_image_base64,
                    "stats": {
                        "frames_processed": stats["frames_processed"],
                        "total_detections": stats["total_detections"],
                        "avg_inference_time": round(avg_inference_time, 2),
                        "current_fps": round(current_fps, 1),
                        "unique_object_counts": object_counts
                    },
                    "timestamp": result["timestamp"]
                }
                
                if "error" in result:
                    response["error"] = result["error"]
                
                try:
                    await websocket.send_json(response)
                except:
                    # WebSocket连接已断开
                    break
            
            # 控制帧率
            elapsed = time.time() - start_time
            sleep_time = max(0, frame_interval - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)
                
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"服务器端视频流处理错误 {session_id}: {e}")
    finally:
        logger.info(f"服务器端视频流处理结束: {session_id}")
        with anyio.CancelScope(shield=True):
            await asyncio.to_thread(cleanup_video_capture, session_id)


def process_realtime_frame(image: np.ndarray, model_path: str, config: RealtimeConfig, session_id: str) -> Dict:
    """处理实时推理帧(包装工具类)"""
    return inference_manager.process_realtime_frame(
        image, 
        model_path, 
        config.confidence, 
        config.iou_threshold,
        session_id=session_id,
        tracking=config.inference_mode == "track"
    )


# API端点


async def process_grid_stream(websocket, session_id: str, config: RealtimeConfig, grid_position: int):
    """处理九宫格中单个视频流"""
    try:
        logger.info(f"启动九宫格视频流: {session_id}, 位置: {grid_position}")
        
        frame_interval = 1.0 / config.max_fps
        
        while websocket in grid_connections.values() and realtime_stats.get(session_id, {}).get("is_active", False):
            start_time = time.time()
            
            # 获取视频帧
            image = await run_inference(get_frame_from_source, session_id, config)
            
            if image is None:
                await asyncio.sleep(0.1)
                continue
            
            # 处理推理
            result = await run_inference(process_realtime_frame, image, config.model_path, config, session_id)
            
            # 更新统计
            if session_id in realtime_stats:
                stats = realtime_stats[session_id]
                stats["frames_processed"] += 1
                stats["total_detections"] += result["detections_count"]
                stats["inference_times"].append(result["inference_time"])
                
                if len(stats["inference_times"]) > 30:
                    stats["inference_times"] = stats["inference_times"][-30:]
                
                avg_inference_time = sum(stats["inference_times"]) / len(stats["inference_times"])
                current_fps = 1000 / avg_inference_time if avg_inference_time > 0 else 0
                
                stats["avg_inference_time"] = avg_inference_time
                stats["current_fps"] = min(current_fps, config.max_fps)
                stats["last_update"] = datetime.now().isoformat()
                
                # 编码标注图像
                annotated_image_base64 = None
                if config.show_labels and "annotated_image" in result:
                    annotated_image_base64 = encode_image_to_base64(result["annotated_image"])
                
                # 发送九宫格结果
                response = {
                    "type": "grid_cell_result",
                    "grid_position": grid_position,
                    "session_id": session_id,
                    "detections": result["detections"],
                    "detections_count": result["detections_count"],
                    "inference_time": result["inference_time"],
                    "annotated_image": annotated_image_base64,
                    "stats": {
                        "frames_processed": stats["frames_processed"],
                        "total_detections": stats["total_detections"],
                        "avg_inference_time": round(avg_inference_time, 2),
                        "current_fps": round(current_fps, 1)
                    },
                    "timestamp": result["timestamp"]
                }
                
                if "error" in result:
                    response["error"] = result["error"]
                
                try:
                    await websocket.send_json(response)
                except:
                    break
            
            # 控制帧率
            elapsed = time.time() - start_time
            sleep_time = max(0, frame_interval - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)
                
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"九宫格视频流处理错误 {session_id}: {e}")
    finally:
        logger.info(f"九宫格视频流处理结束: {session_id}")
        with anyio.CancelScope(shield=True):
            await asyncio.to_thread(cleanup_video_capture, session_id)


