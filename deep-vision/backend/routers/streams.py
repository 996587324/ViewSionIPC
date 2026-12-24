"""streams HTTP routes."""
from fastapi import APIRouter
import anyio
from core import store
from core.runtime import (
    File,
    GridConfig,
    HTTPException,
    RealtimeConfig,
    UploadFile,
    VideoSourceConfig,
    WebSocket,
    WebSocketDisconnect,
    asyncio,
    cancel_stream,
    cleanup_video_capture,
    create_video_capture,
    cv2,
    datetime,
    decode_base64_image,
    encode_image_to_base64,
    file_manager,
    generate_task_id,
    get_frame_from_source,
    grid_connections,
    grid_sessions,
    logger,
    os,
    process_grid_stream,
    process_realtime_frame,
    process_server_stream,
    realtime_connections,
    realtime_stats,
    run_inference,
    stream_tasks,
    video_processor,
    video_sources
)

router = APIRouter(tags=["streams"])

@router.websocket("/ws/realtime/{session_id}")
async def websocket_realtime_inference(websocket: WebSocket, session_id: str):
    """实时推理WebSocket端点"""
    if session_id in realtime_connections or len(realtime_connections) >= int(os.getenv('MAX_VIDEO_SESSIONS', '9')):
        await websocket.close(code=4429)
        return
    await websocket.accept()

    # 初始化会话统计
    realtime_stats[session_id] = {
        "session_id": session_id,
        "frames_processed": 0,
        "total_detections": 0,
        "inference_times": [],
        "start_time": datetime.now().isoformat(),
        "last_update": datetime.now().isoformat(),
        "is_active": True
    }
    
    realtime_connections[session_id] = websocket
    counted_ids = set()
    object_counts = {}
    server_config = None
    
    try:
        while True:
            # 接收消息
            message = await websocket.receive_json()
            
            if message["type"] == "frame":
                # 处理图像帧
                config_data = message.get("config", {})
                
                # 创建配置对象
                config = RealtimeConfig(**config_data)
                
                # 根据视频源类型获取图像
                if config.source_type == "webcam" and "data" in message:
                    # 来自前端摄像头的base64数据
                    image_data = message["data"]
                    image = decode_base64_image(image_data)
                else:
                    # 来自服务器端视频源（RTSP/HTTP/文件）
                    image = await run_inference(get_frame_from_source, session_id, config)
                
                if image is None:
                    await websocket.send_json({
                        "type": "error",
                        "message": "无法获取图像数据"
                    })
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
                stats = realtime_stats[session_id]
                stats["frames_processed"] += 1
                stats["total_detections"] += result["detections_count"]
                stats["inference_times"].append(result["inference_time"])

                # 计算平均推理时间和FPS
                if len(stats["inference_times"]) > 30:  # 保持最近30帧的记录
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
                        "current_fps": round(current_fps, 1)
                    },
                    "timestamp": result["timestamp"]
                }

                if "error" in result:
                    response["error"] = result["error"]

                await websocket.send_json(response)

            elif message["type"] == "start_server_stream":
                # 启动服务器端视频流处理
                config_data = message.get("config", {})
                config = RealtimeConfig(**config_data)
                server_config = config

                # 启动后台任务处理服务器端视频流
                if config.source_type in ["rtsp", "http", "file"]:
                    previous = stream_tasks.get(session_id)
                    if previous:
                        previous.cancel()
                        await asyncio.gather(previous, return_exceptions=True)
                    stream_tasks[session_id] = asyncio.create_task(process_server_stream(websocket, session_id, config))

                await websocket.send_json({
                    "type": "server_stream_started",
                    "message": "服务器端视频流已启动"
                })
                continue

            elif message["type"] == "config_update":
                config = RealtimeConfig(**message.get('config', {}))
                if server_config is not None:
                    config.source_type = server_config.source_type
                    config.source_url = server_config.source_url
                    await cancel_stream(session_id)
                    server_config = config
                    stream_tasks[session_id] = asyncio.create_task(process_server_stream(websocket, session_id, config))
                await websocket.send_json({
                    "type": "config_updated",
                    "message": "配置已更新"
                })
                
            elif message["type"] == "get_stats":
                # 获取统计信息
                stats = realtime_stats.get(session_id, {})
                await websocket.send_json({
                    "type": "stats",
                    "data": stats
                })
    
    except WebSocketDisconnect:
        logger.info(f"WebSocket连接断开: {session_id}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"WebSocket错误 {session_id}: {e}")
        try:
            await websocket.send_json({
                "type": "error",
                "message": f"连接错误: {str(e)}"
            })
        except:
            pass
    finally:
        server_config = None
        # 清理连接和统计
        if session_id in realtime_connections:
            realtime_connections.pop(session_id, None)
        if session_id in realtime_stats:
            realtime_stats[session_id]["is_active"] = False
        with anyio.CancelScope(shield=True):
            await cancel_stream(session_id)
            await asyncio.to_thread(cleanup_video_capture, session_id)


@router.get("/realtime/stats/{session_id}")
async def get_realtime_stats(session_id: str):
    """获取实时推理统计"""
    if session_id not in realtime_stats:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    return realtime_stats[session_id]


@router.get("/realtime/sessions")
async def list_realtime_sessions():
    """列出所有实时推理会话"""
    active_sessions = []
    for session_id, stats in realtime_stats.items():
        if stats.get("is_active", False):
            active_sessions.append({
                "session_id": session_id,
                "frames_processed": stats["frames_processed"],
                "total_detections": stats["total_detections"],
                "start_time": stats["start_time"],
                "last_update": stats["last_update"]
            })
    
    return {
        "active_sessions": len(active_sessions),
        "sessions": active_sessions
    }


@router.delete("/realtime/session/{session_id}")
async def stop_realtime_session(session_id: str):
    """停止实时推理会话"""
    if session_id in realtime_connections:
        try:
            await realtime_connections[session_id].close()
        except:
            pass
        realtime_connections.pop(session_id, None)
    
    if session_id in realtime_stats:
        realtime_stats[session_id]["is_active"] = False
    
    await cancel_stream(session_id)
    await asyncio.to_thread(cleanup_video_capture, session_id)
    
    return {"message": f"会话 {session_id} 已停止"}


@router.post("/upload/video")
def upload_video_file(file: UploadFile = File(...)):
    """上传视频文件用于实时推理"""
    if not file.filename or not (file.content_type or '').startswith('video/'):
        raise HTTPException(status_code=400, detail="只支持视频文件")

    video_id = generate_task_id()
    file_ext = file_manager.get_file_extension(file.filename)
    video_filename = f"video_{video_id}.{file_ext}"
    video_path = os.path.join("static", "videos", video_filename)
    try:
        video_path = file_manager.save_upload_file(file, "static/videos", video_filename)
        cap = video_processor.create_capture("file", video_path)
        if not cap:
            raise HTTPException(status_code=400, detail="无效的视频文件")
        try:
            video_info_data = video_processor.get_video_info(cap)
        finally:
            video_processor.release_capture(cap)

        # 构建完整的视频信息
        video_info = {
            "id": video_id,
            "name": file.filename,
            "path": video_path,
            "url": f"/static/videos/{video_filename}",
            "type": "file",
            "size": file_manager.get_file_size(video_path),
            "created_at": datetime.now().isoformat(),
            **video_info_data
        }
        
        store.save_resource(f"video:{video_id}", "video", video_info)
        video_sources[video_id] = video_info
        
        return {
            "video_id": video_id,
            "message": "视频上传成功",
            "video_info": video_info
        }
    
    except HTTPException:
        file_manager.cleanup_file(video_path)
        raise
    except Exception as error:
        file_manager.cleanup_file(video_path)
        logger.exception("视频上传失败")
        raise HTTPException(status_code=500, detail="视频上传失败，请稍后重试") from error


@router.get("/video/sources")
def list_video_sources():
    """获取视频源列表"""
    try:
        sources = []
        
        # 添加默认摄像头源
        sources.append({
            "id": "webcam",
            "name": "摄像头",
            "type": "webcam",
            "url": "",
            "status": "available"
        })
        
        # 添加所有视频源（文件和RTSP/HTTP）
        for video_id, video_info in video_sources.items():
            video_type = video_info.get("type", "unknown")
            
            # 检查视频源是否可用
            is_available = True
            if video_type == "file":
                # 文件类型检查路径是否存在
                is_available = "path" in video_info and os.path.exists(video_info["path"])
                source_url = video_info.get("path", "")
            else:
                # RTSP/HTTP类型使用URL
                source_url = video_info.get("url", "")
            
            if is_available:
                source_data = {
                    "id": video_id,
                    "name": video_info["name"],
                    "type": video_type,
                    "url": source_url,
                    "fps": video_info.get("fps", 30),
                    "resolution": f"{video_info.get('width', 0)}x{video_info.get('height', 0)}",
                    "created_at": video_info.get("created_at", ""),
                    "status": "available"
                }
                
                # 为文件类型添加额外信息
                if video_type == "file":
                    source_data.update({
                        "duration": video_info.get("duration", 0),
                        "size": video_info.get("size", 0)
                    })
                
                sources.append(source_data)
        
        return {
            "total_sources": len(sources),
            "sources": sources
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取视频源列表失败: {e}")
        raise HTTPException(status_code=500, detail=f"获取视频源列表失败: {str(e)}")


@router.post("/video/source/add")
def add_video_source(config: VideoSourceConfig):
    """添加视频源（RTSP/HTTP）"""
    try:
        source_id = generate_task_id()
        
        # 验证视频源连接
        cap = create_video_capture(config.source_type, config.source_url)
        if cap is None:
            raise HTTPException(status_code=400, detail="无法连接到视频源")
        
        # 获取视频信息
        fps = int(cap.get(cv2.CAP_PROP_FPS)) or config.fps
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        
        cap.release()
        
        # 保存视频源信息
        source_info = {
            "id": source_id,
            "name": config.name or f"{config.source_type.upper()}源",
            "type": config.source_type,
            "url": config.source_url,
            "fps": fps,
            "width": width,
            "height": height,
            "resolution": config.resolution,
            "created_at": datetime.now().isoformat(),
            "status": "available"
        }
        
        store.save_resource(f"video:{source_id}", "video", source_info)
        video_sources[source_id] = source_info
        
        return {
            "source_id": source_id,
            "message": "视频源添加成功",
            "source_info": source_info
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"添加视频源失败: {str(e)}")


@router.delete("/video/source/{source_id}")
def delete_video_source(source_id: str):
    """删除视频源"""
    if source_id not in video_sources:
        raise HTTPException(status_code=404, detail="视频源不存在")
    
    try:
        source_info = video_sources[source_id]
        
        # 如果是上传的视频文件，删除文件
        if source_info["type"] == "file" and "path" in source_info:
            if os.path.exists(source_info["path"]):
                os.remove(source_info["path"])
        
        # 删除视频源记录
        del video_sources[source_id]
        with store.connection() as db:
            db.execute("DELETE FROM resources WHERE id=?", (f"video:{source_id}",))
        
        return {
            "message": f"视频源 {source_id} 已删除",
            "deleted_source": source_info["name"]
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"删除视频源失败: {str(e)}")


@router.post("/video/source/test")
def test_video_source(config: VideoSourceConfig):
    """测试视频源连接"""
    try:
        cap = create_video_capture(config.source_type, config.source_url)
        if cap is None:
            return {
                "status": "failed",
                "message": "无法连接到视频源"
            }
        
        # 尝试读取一帧
        ret, frame = cap.read()
        cap.release()
        
        if not ret:
            return {
                "status": "failed",
                "message": "无法从视频源读取帧"
            }
        
        return {
            "status": "success",
            "message": "视频源连接成功",
            "frame_size": frame.shape[:2] if frame is not None else None
        }
        
    except HTTPException:
        raise
    except Exception as e:
        return {
            "status": "failed",
            "message": f"测试失败: {str(e)}"
        }


@router.websocket("/ws/grid/{grid_id}")
async def websocket_grid_inference(websocket: WebSocket, grid_id: str):
    """九宫格推理WebSocket端点"""
    if grid_id in grid_connections or len(grid_connections) >= int(os.getenv("MAX_GRID_CONNECTIONS", "2")):
        await websocket.close(code=4409)
        return
    await websocket.accept()

    # 初始化九宫格会话
    if grid_id not in grid_sessions:
        grid_sessions[grid_id] = {
            "grid_id": grid_id,
            "grid_name": "九宫格监控",
            "sessions": {},
            "created_at": datetime.now().isoformat(),
            "is_active": True,
            "total_detections": 0,
            "active_sources": 0
        }
    
    grid_connections[grid_id] = websocket
    
    try:
        while True:
            message = await websocket.receive_json()
            
            if message["type"] == "start_grid":
                # 启动九宫格监控
                config_data = message.get("config", {})
                grid_config = GridConfig(**config_data)
                
                # 为每个视频源创建会话
                for info in grid_sessions[grid_id].get('sessions', {}).values():
                    await cancel_stream(info['session_id'])
                requested = sum(bool(source) for source in grid_config.video_sources)
                existing = sum(stats.get('is_active', False) for key, stats in realtime_stats.items() if not key.startswith(grid_id+'_cell_'))
                if requested + existing > int(os.getenv('MAX_VIDEO_SESSIONS', '9')):
                    await websocket.send_json({'type': 'error', 'message': '视频会话数超限，请停止其他会话'})
                    continue
                sessions = {}
                for i, source_config in enumerate(grid_config.video_sources):
                    if source_config:  # 跳过空的格子
                        session_id = f"{grid_id}_cell_{i}"
                        
                        # 创建单独的推理会话
                        realtime_config = RealtimeConfig(
                            model_path=grid_config.shared_model,
                            inference_mode="track",
                            confidence=grid_config.shared_confidence,
                            iou_threshold=grid_config.shared_iou_threshold,
                            max_fps=grid_config.max_fps,
                            source_type=source_config.get("type", "webcam"),
                            source_url=source_config.get("url", ""),
                            show_labels=True,
                            show_confidence=True
                        )
                        
                        # 初始化会话统计
                        realtime_stats[session_id] = {
                            "session_id": session_id,
                            "frames_processed": 0,
                            "total_detections": 0,
                            "inference_times": [],
                            "start_time": datetime.now().isoformat(),
                            "last_update": datetime.now().isoformat(),
                            "is_active": True,
                            "grid_position": i
                        }
                        
                        sessions[i] = {
                            "session_id": session_id,
                            "config": realtime_config,
                            "source_info": source_config
                        }
                        
                        # 启动服务器端视频流处理
                        if realtime_config.source_type in ["rtsp", "http", "file"]:
                            stream_tasks[session_id] = asyncio.create_task(
                                process_grid_stream(websocket, session_id, realtime_config, i)
                            )
                
                grid_sessions[grid_id]["sessions"] = sessions
                grid_sessions[grid_id]["active_sources"] = len(sessions)
                
                await websocket.send_json({
                    "type": "grid_started",
                    "grid_id": grid_id,
                    "active_sources": len(sessions),
                    "message": f"九宫格监控已启动，{len(sessions)}个视频源"
                })
                
            elif message["type"] == "stop_grid":
                # 停止九宫格监控
                if grid_id in grid_sessions:
                    sessions = grid_sessions[grid_id].get("sessions", {})
                    for position, session_info in sessions.items():
                        session_id = session_info["session_id"]
                        await cancel_stream(session_id)
                        await asyncio.to_thread(cleanup_video_capture, session_id)
                        if session_id in realtime_stats:
                            realtime_stats[session_id]["is_active"] = False
                    
                    grid_sessions[grid_id]["is_active"] = False
                
                await websocket.send_json({
                    "type": "grid_stopped",
                    "message": "九宫格监控已停止"
                })
                
            elif message["type"] == "get_grid_stats":
                # 获取九宫格统计
                if grid_id in grid_sessions:
                    grid_data = grid_sessions[grid_id]
                    sessions_stats = {}
                    
                    for position, session_info in grid_data.get("sessions", {}).items():
                        session_id = session_info["session_id"]
                        if session_id in realtime_stats:
                            sessions_stats[position] = realtime_stats[session_id]
                    
                    await websocket.send_json({
                        "type": "grid_stats",
                        "grid_id": grid_id,
                        "sessions": sessions_stats,
                        "total_detections": grid_data.get("total_detections", 0),
                        "active_sources": grid_data.get("active_sources", 0)
                    })
    
    except WebSocketDisconnect:
        logger.info(f"九宫格WebSocket连接断开: {grid_id}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"九宫格WebSocket错误 {grid_id}: {e}")
    finally:
        # 清理九宫格会话
        if grid_id in grid_connections:
            del grid_connections[grid_id]
        if grid_id in grid_sessions:
            grid_sessions[grid_id]["is_active"] = False
            with anyio.CancelScope(shield=True):
                for info in grid_sessions[grid_id].get('sessions', {}).values():
                    await cancel_stream(info['session_id'])
                    await asyncio.to_thread(cleanup_video_capture, info['session_id'])
                    realtime_stats.pop(info['session_id'], None)

