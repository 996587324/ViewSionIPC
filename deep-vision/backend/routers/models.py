"""models HTTP routes."""
from fastapi import APIRouter
from core.runtime import (
    ExportConfig,
    File,
    FileResponse,
    Form,
    HTTPException,
    Path,
    Request,
    UploadFile,
    asyncio,
    constants,
    file_manager,
    filename,
    generate_task_id,
    inference_manager,
    logger,
    os,
    resolve_model,
    store,
    within
)

router = APIRouter(tags=["models"])

@router.post("/export", status_code=202)
def export_model(model_path: str, request: Request, config: ExportConfig = ExportConfig()):
    source = resolve_model(model_path)
    if not Path(source).is_file():
        raise HTTPException(404, "请先下载模型")
    task_id = generate_task_id()
    store.create_task(task_id, "export", {"model_path": source, "config": config.model_dump()}, request.state.user['username'])
    return {"task_id": task_id, "status": "pending"}


@router.get("/download/export/{task_id}")
def download_export(task_id: str):
    resource = store.get_resource(f"export:{task_id}")
    if not resource:
        raise HTTPException(404, "导出产物不存在")
    path = within(resource['path'], ('exports',))
    if not path.is_file():
        raise HTTPException(400, "此导出格式为目录，请从服务器导出目录获取")
    return FileResponse(path, filename=path.name)


@router.get("/models")
def list_models():
    """列出可用模型"""
    
    models = []
    
    # 预训练模型
    pretrained_models = ["yolo11n.pt", "yolov8n.pt", "yolov8s.pt", "yolov8m.pt", "yolov8l.pt", "yolov8x.pt"]
    for model in pretrained_models:
        if os.path.exists(model):
            stat = os.stat(model)
            models.append({
                "name": model,
                "type": "pretrained",
                "path": model,
                "size": stat.st_size,
                "created_time": stat.st_ctime,
                "modified_time": stat.st_mtime,
                "display_name": model.replace('.pt', '').upper()
            })
    
    # 上传的自定义模型
    models_dir = Path(constants.MODELS_DIR)
    logger.info(f"扫描自定义模型目录: {models_dir}")
    if models_dir.exists():
        uploaded_count = 0
        for model_file in models_dir.glob("*.pt"):
            # models/ 目录下的所有 .pt 文件都视为自定义上传的模型
            # 不再排除预训练模型名称，因为它们在不同的目录
            stat = model_file.stat()
            models.append({
                "name": model_file.name,
                "type": "uploaded",
                "path": str(model_file),
                "size": stat.st_size,
                "created_time": stat.st_ctime,
                "modified_time": stat.st_mtime,
                "display_name": model_file.stem.replace('_', ' '),
                "is_latest": False
            })
            uploaded_count += 1
        logger.info(f"找到 {uploaded_count} 个自定义上传模型")
    
    # 训练的模型 - 按修改时间排序，最新的在前
    runs_dir = Path("runs/train")
    trained_models = []
    
    from core.training_artifacts import artifact_catalog
    catalog, task_states = artifact_catalog()
    if runs_dir.exists():
        for exp_dir in runs_dir.iterdir():
            if not exp_dir.is_dir(): continue
            weights_dir = exp_dir / 'weights'
            if not weights_dir.is_dir(): continue
            record = catalog.get(exp_dir.resolve())
            status = record['status'] if record else task_states.get(exp_dir.name)
            # 不展示训练过程中仍在写入的权重，避免导出请求在最终改名后引用失效。
            if status and status != 'completed': continue
            if record:
                weight_file = record['path']
                # 已删除的最佳模型不能用last/epoch悄悄替代并重新出现。
                if not weight_file.is_file(): continue
            else:
                weight_file = weights_dir / 'best.pt'
                if not weight_file.is_file(): continue
            dataset_info, epochs_info = '未知数据集', ''
            args_file = exp_dir / 'args.yaml'
            if args_file.is_file():
                try:
                    import yaml
                    args_data = yaml.safe_load(args_file.read_text(encoding='utf-8-sig')) or {}
                    if isinstance(args_data.get('data'), str): dataset_info = Path(args_data['data']).stem
                    if 'epochs' in args_data: epochs_info = f" ({args_data['epochs']}轮)"
                except (OSError, ValueError, TypeError, yaml.YAMLError):
                    pass
            stat = weight_file.stat()
            title = record['title'] if record else exp_dir.name
            trained_models.append({
                'name': f'{exp_dir.name}/{weight_file.name}', 'type': 'trained', 'path': str(weight_file),
                'size': stat.st_size, 'created_time': stat.st_ctime, 'modified_time': stat.st_mtime,
                'display_name': title, 'project_name': title, 'experiment_name': exp_dir.name,
                'weight_type': 'best', 'file_name': weight_file.name,
                'source_model': record.get('source_model') if record else None,
                'dataset': dataset_info, 'epochs': epochs_info, 'is_latest': False
            })

    # 按修改时间排序训练模型，最新的在前
    trained_models.sort(key=lambda x: x['modified_time'], reverse=True)
    
    # 标记最新训练的模型
    if trained_models:
        trained_models[0]['is_latest'] = True
    
    models.extend(trained_models)
    
    return {
        "total_models": len(models),
        "models": models
    }


@router.post("/models/upload")
async def upload_model(
    file: UploadFile = File(...),
    name: str = Form(""),
    description: str = Form(None)
):
    """
    上传自定义模型文件
    """
    
    # 检查文件类型
    if not file.filename.endswith('.pt'):
        raise HTTPException(status_code=400, detail="只支持.pt格式的模型文件")
    
    try:
        # 创建自定义模型目录
        custom_models_dir = Path(constants.MODELS_DIR)
        custom_models_dir.mkdir(parents=True, exist_ok=True)
        
        # 使用原始文件名
        model_filename = filename(file.filename)
        model_path = custom_models_dir / model_filename
        
        if model_filename in [f"{prefix}{size}.pt" for prefix in ("yolov8", "yolo11") for size in "nslmx"]:
            raise HTTPException(403, "不能覆盖基础模型")
        # 检查文件是否已存在
        file_exists = model_path.exists()
        if file_exists:
            logger.warning(f"模型文件已存在，将被覆盖: {model_filename}")
        
        # Publish atomically only after a complete, bounded upload.
        assert_model_unused(model_path)
        inference_manager.invalidate(str(model_path.resolve()))
        temporary = file_manager.create_temp_file(suffix='.pt')
        try:
            with open(temporary, 'wb') as buffer:
                size = await asyncio.to_thread(file_manager.copy_upload, file.file, buffer)
            if size == 0:
                raise HTTPException(400, '模型文件为空')
            os.replace(temporary, model_path)
        finally:
            file_manager.cleanup_file(temporary)
        
        inference_manager.invalidate(str(model_path.resolve()))
        logger.info(f"模型上传成功: {model_path}, 大小: {size} bytes")
        
        return {
            "message": "模型上传成功" if not file_exists else "模型文件已存在并已覆盖",
            "filename": model_filename,
            "path": str(model_path),
            "size": size,
            "overwritten": file_exists
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"模型上传失败: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"模型上传失败: {str(e)}"
        )


@router.get("/download/model/{model_name:path}")
def download_model(model_name: str):
    path = Path(resolve_model(model_name))
    if not path.is_file():
        raise HTTPException(404, "模型尚未下载")
    from core.training_artifacts import model_title, model_stem
    return FileResponse(path, filename=model_stem(model_title(path)) + path.suffix, media_type='application/octet-stream')


@router.delete("/models/{model_path:path}")
def delete_model(model_path: str):
    """
    删除训练模型
    注意：基础预训练模型（如yolov8n.pt等）不允许删除
    """
    
    # 定义受保护的基础模型列表
    protected_models = [
        "yolo11n.pt", "yolo11s.pt", "yolo11m.pt", "yolo11l.pt", "yolo11x.pt",
        "yolov8n.pt", "yolov8s.pt", "yolov8m.pt", "yolov8l.pt", "yolov8x.pt"
    ]
    
    # 检查是否是基础模型
    model_filename = os.path.basename(model_path)
    if model_filename in protected_models:
        raise HTTPException(
            status_code=403, 
            detail=f"基础预训练模型 '{model_filename}' 受保护，不允许删除"
        )
    
    full_path = Path(resolve_model(model_path))
    assert_model_unused(full_path)

    # 检查文件是否存在
    full_path = within(full_path, ("models", "runs/train"))
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="模型文件不存在")
    
    try:
        # 删除模型文件
        inference_manager.invalidate(str(full_path.resolve()))
        full_path.unlink()
        logger.info(f"已删除模型文件: {full_path}")
        
        return {
            "message": f"模型 {model_path} 已成功删除",
            "deleted_model": str(full_path)
        }
        
    except PermissionError:
        raise HTTPException(
            status_code=403, 
            detail="没有权限删除该模型文件"
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除模型失败: {e}")
        raise HTTPException(
            status_code=500, 
            detail=f"删除模型失败: {str(e)}"
        )



def assert_model_unused(path):
    import json
    with store.connection() as db:
        rows = db.execute("SELECT payload FROM tasks WHERE status IN ('pending','running','pausing','paused','cancelling')").fetchall()
    for row in rows:
        payload = json.loads(row['payload'])
        source = payload.get('model_path') or payload.get('training', {}).get('model_name')
        if source and Path(source).resolve() == path.resolve():
            raise HTTPException(409, '模型被排队或运行中的任务使用，请先停止任务')
