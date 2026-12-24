"""inference HTTP routes."""
from core.inference_pool import limit_sync
from fastapi import APIRouter
from core.runtime import (
    Depends,
    File,
    HTTPException,
    InferenceConfig,
    List,
    Query,
    Request,
    UploadFile,
    constants,
    file_manager,
    generate_task_id,
    image_processor,
    inference_manager,
    logger,
    os,
    resolve_model,
    result_manager,
    store,
    video_processor,
    within
)

router = APIRouter(tags=["inference"])

@router.post("/predict")
@limit_sync
def predict_image(
    file: UploadFile = File(...),
    model_path: str = "yolov8n.pt",
    config: InferenceConfig = Depends()
):
    """图片推理"""
    
    tmp_path = None
    model_path = resolve_model(model_path)
    # 检查文件类型
    if not (file.content_type or '').startswith('image/'):
        raise HTTPException(status_code=400, detail="只支持图片文件")
    
    try:
        # 使用FileManager创建临时文件
        file_ext = file_manager.get_file_extension(file.filename)
        tmp_path = file_manager.create_temp_file(suffix=f".{file_ext}")
        
        # 保存上传的文件
        with open(tmp_path, "wb") as buffer:
            file_manager.copy_upload(file.file, buffer)
        
        # 加载模型(使用InferenceManager的缓存)
        trainer = inference_manager.get_or_load_model(model_path)
        
        # 执行推理
        prediction_id = generate_task_id()
        results = trainer.predict(
            source=tmp_path,
            name=f"prediction_{prediction_id}",
            conf=config.confidence,
            iou=config.iou_threshold,
            save_results=config.save_results,
            max_det=config.max_detections
        )
        
        # 清理临时文件
        file_manager.cleanup_file(tmp_path)
        
        # 提取检测详情
        detections = []
        if results and len(results) > 0:
            result = results[0]
            if hasattr(result, 'boxes') and result.boxes is not None:
                detections = inference_manager._extract_detections(result.boxes, result)
        
        # 使用ResultManager复制结果到静态目录
        result_images, annotated_images = result_manager.copy_prediction_results(
            prediction_id, 
            result_type="predict"  # YOLO使用predict目录,不是prediction
        )
        
        return {
            "prediction_id": prediction_id,
            "status": constants.TASK_STATUS_COMPLETED,
            "results": {
                "result_images": result_images,
                "annotated_images": annotated_images,
                "detections": detections,
                "detections_count": len(detections),
                "confidence_threshold": config.confidence,
                "model_used": model_path
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"推理失败: {str(e)}")
    finally:
        if tmp_path:
            file_manager.cleanup_file(tmp_path)


@router.post("/predict/batch")
@limit_sync
def predict_batch(
    files: List[UploadFile] = File(...),
    model_path: str = "yolov8n.pt",
    config: InferenceConfig = Depends()
):
    """批量图片推理"""
    
    model_path = resolve_model(model_path)
    temp_dir = None
    if len(files) > constants.MAX_BATCH_IMAGES:
        raise HTTPException(status_code=400, detail=f"批量推理最多支持{constants.MAX_BATCH_IMAGES}张图片")
    
    try:
        # 创建临时目录
        batch_id = generate_task_id()
        temp_dir = file_manager.create_temp_dir(prefix=f"batch_{batch_id}_")
        
        # 保存所有上传的文件
        saved_files = []
        for i, file in enumerate(files):
            if not (file.content_type or '').startswith('image/'):
                continue
            
            file_ext = file_manager.get_file_extension(file.filename)
            file_path = os.path.join(temp_dir, f"image_{i}.{file_ext}")
            with open(file_path, "wb") as buffer:
                file_manager.copy_upload(file.file, buffer)
            saved_files.append(file_path)
        
        if not saved_files:
            raise HTTPException(status_code=400, detail="没有有效的图片文件")
        
        # 加载模型(使用InferenceManager的缓存)
        trainer = inference_manager.get_or_load_model(model_path)
        
        # 批量推理
        results = trainer.predict(
            source=temp_dir,
            name=f"batch_{batch_id}",
            conf=config.confidence,
            iou=config.iou_threshold,
            save_results=config.save_results,
            max_det=config.max_detections
        )
        
        # 清理临时文件
        file_manager.cleanup_dir(temp_dir)
        
        # 使用ResultManager复制结果
        result_images, _ = result_manager.copy_prediction_results(
            batch_id,
            result_type="batch"
        )
        
        # 统计检测结果
        total_detections = sum(len(result.boxes) if result.boxes is not None else 0 for result in results)
        
        return {
            "batch_id": batch_id,
            "status": constants.TASK_STATUS_COMPLETED,
            "results": {
                "processed_images": len(saved_files),
                "result_images": result_images,
                "total_detections": total_detections,
                "confidence_threshold": config.confidence
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"批量推理失败: {str(e)}")
    finally:
        if temp_dir:
            file_manager.cleanup_dir(temp_dir)


@router.post("/annotation/video/upload")
def upload_video_for_annotation(file: UploadFile = File(...)):
    """上传视频文件用于数据标注"""
    if not (file.content_type or '').startswith('video/'):
        raise HTTPException(status_code=400, detail="只支持视频文件")
    
    try:
        # 使用FileManager保存视频文件
        video_id = generate_task_id()
        file_ext = file_manager.get_file_extension(file.filename)
        video_filename = f"annotation_video_{video_id}.{file_ext}"
        video_path = file_manager.save_upload_file(file, constants.TEMP_DIR, video_filename)
        
        # 使用VideoProcessor获取视频信息
        cap = video_processor.create_capture("file", video_path)
        if not cap:
            file_manager.cleanup_file(video_path)
            raise HTTPException(status_code=400, detail="无效的视频文件")
        
        video_info = video_processor.get_video_info(cap)
        video_processor.release_capture(cap)
        
        return {
            "video_id": video_id,
            "video_path": video_path,
            "filename": file.filename,
            "size": file_manager.get_file_size(video_path),
            "message": "视频上传成功",
            **video_info
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"视频上传失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"视频上传失败: {str(e)}")


@router.post("/annotation/video/extract-frames", status_code=202)
def extract_frames_from_video(request: Request, video_id: str, video_path: str,
                              frame_interval: float = Query(1, gt=0, le=30),
                              max_frames: int = Query(100, ge=1, le=500)):
    path = within(video_path, ('temp', 'static/videos'))
    task_id = generate_task_id()
    store.create_task(task_id, 'frames', {'video_id': video_id, 'video_path': str(path),
                      'frame_interval': frame_interval, 'max_frames': max_frames}, request.state.user['username'])
    return {'task_id': task_id, 'status': 'pending'}


@router.post("/annotation/ai-assist")
@limit_sync
def ai_assist_annotation(request: dict):
    """AI辅助预标注 - 使用YOLO模型自动检测目标并生成标注框"""
    try:
        # 从请求体中获取参数
        image_data = request.get("image_data")
        model_path = request.get("model_path", "yolo11n.pt")
        confidence = request.get("confidence", constants.DEFAULT_CONFIDENCE)
        
        if not image_data:
            raise HTTPException(status_code=400, detail="缺少图片数据")
        
        # 使用ImageProcessor解码图片
        img = image_processor.decode_base64_image(image_data)
        if img is None:
            raise HTTPException(status_code=400, detail="无效的图片数据")
        
        # 转换为BGR格式供OpenCV使用
        img_bgr = image_processor.convert_rgb_to_bgr(img)
        
        # 获取图片尺寸
        img_height, img_width = image_processor.get_image_size(img)
        
        model_path = resolve_model(model_path)
        if not 0 <= confidence <= 1:
            raise HTTPException(422, "置信度必须在0到1之间")
        trainer = inference_manager.get_or_load_model(model_path)
        results = trainer.predict(img_bgr, conf=confidence, save_results=False)

        # 提取检测结果
        annotations = []
        if len(results) > 0:
            result = results[0]
            boxes = result.boxes
            
            for box in boxes:
                # 获取边界框坐标 (xyxy格式)
                x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                
                # 转换为YOLO格式的相对坐标
                center_x = ((x1 + x2) / 2) / img_width
                center_y = ((y1 + y2) / 2) / img_height
                width = (x2 - x1) / img_width
                height = (y2 - y1) / img_height
                
                # 获取类别
                class_id = int(box.cls[0].cpu().numpy())
                confidence_score = float(box.conf[0].cpu().numpy())
                class_name = result.names[class_id]
                
                annotations.append({
                    "class": class_id,
                    "class_name": class_name,
                    "x": float(center_x - width/2),
                    "y": float(center_y - height/2),
                    "width": float(width),
                    "height": float(height),
                    "confidence": confidence_score
                })
        
        return {
            "annotations": annotations,
            "count": len(annotations),
            "model": model_path,
            "message": f"检测到 {len(annotations)} 个目标"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"AI辅助预标注失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"AI辅助预标注失败: {str(e)}")

