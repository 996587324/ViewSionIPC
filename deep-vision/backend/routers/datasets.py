"""datasets HTTP routes."""
from tempfile import TemporaryDirectory

from fastapi import APIRouter
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from core.limits import upload_limit
from core.runtime import (
    File,
    HTTPException,
    Path,
    UploadFile,
    constants,
    dataset_manager,
    datetime,
    extract_zip,
    file_manager,
    filename,
    generate_task_id,
    logger,
    os,
    store,
    uploaded_datasets,
    within,
    zipfile
)

router = APIRouter(tags=["datasets"])

@router.get('/datasets/{dataset_id}/audit')
def audit_training_dataset(dataset_id: str):
    """按需读取数据集质量提示；不修改标签，也不自动排除真实背景。"""
    from core.dataset_audit import audit_dataset
    filename(dataset_id)
    root = within(Path(constants.DATASETS_DIR)/dataset_id, ('datasets',))
    return audit_dataset(root)

@router.get('/datasets/limits')
def dataset_upload_limits():
    """前端显示服务器实际限制，部署覆盖环境变量后无需同步修改页面文案。"""
    return {'max_upload_bytes': upload_limit(dataset=True),
            'max_extract_bytes': int(os.getenv('MAX_EXTRACT_BYTES', str(20 * 1024**3))),
            'max_extract_entries': int(os.getenv('MAX_EXTRACT_ENTRIES', '200000'))}


@router.post("/upload/dataset")
def upload_dataset(file: UploadFile = File(...)):
    """上传数据集压缩包"""
    if not (file.filename or '').lower().endswith('.zip'):
        raise HTTPException(status_code=400, detail="只支持ZIP格式的数据集")
    
    dataset_id = generate_task_id()
    filename(dataset_id)
    dataset_path = within(Path(constants.DATASETS_DIR) / dataset_id, ("datasets",), must_exist=False)
    
    try:
        # 使用FileManager保存ZIP文件
        zip_path = file_manager.save_upload_file(file, str(dataset_path), "dataset.zip", maximum=upload_limit(dataset=True))
        
        # 解压数据集
        extract_zip(zip_path, dataset_path)
        
        # 删除ZIP文件
        file_manager.cleanup_file(str(zip_path))
        
        # 先解开单一外包装目录，避免将已有 train/val 误认为散图重新拆分。
        dataset_manager.normalize_root(dataset_path)

        # 使用DatasetManager验证和修复数据集结构
        if not dataset_manager.validate_structure(dataset_path):
            logger.info("数据集结构需要修复")
            train_count, val_count = dataset_manager.fix_structure(dataset_path)
            logger.info(f"修复完成: 训练集{train_count}张, 验证集{val_count}张")
        
        # 修复YAML配置
        dataset_manager.fix_yaml_config(dataset_path)
        
        # 分析数据集统计信息
        stats = dataset_manager.analyze_dataset(dataset_path)
        
        # 构建数据集信息
        dataset_info = {
            "id": dataset_id,
            "name": Path(file.filename).stem,
            "path": str(dataset_path),
            "created_at": datetime.now().isoformat(),
            "status": constants.DATASET_STATUS_READY,
            **stats
        }
        
        store.save_resource(f"dataset:{dataset_id}", "dataset", dataset_info)
        uploaded_datasets[dataset_id] = dataset_info
        
        return {
            "dataset_id": dataset_id,
            "dataset_path": str(dataset_path),
            "message": "数据集上传成功",
            "dataset_info": dataset_info
        }
        
    except HTTPException:
        file_manager.cleanup_dir(str(dataset_path))
        raise
    except Exception as e:
        # 清理失败的上传
        file_manager.cleanup_dir(str(dataset_path))
        logger.error(f"数据集上传失败: {e}")
        raise HTTPException(status_code=500, detail=f"数据集上传失败: {str(e)}")


@router.get("/datasets")
def list_datasets(refresh: bool = False):
    datasets = []
    for directory in sorted(Path(constants.DATASETS_DIR).iterdir()):
        if not directory.is_dir():
            continue
        metadata = store.get_resource(f'dataset:{directory.name}')
        if not metadata or refresh or metadata.get('statistics_version') != 2:
            metadata = {**(metadata or {}), 'id': directory.name,
                        'name': (metadata or {}).get('name', directory.name),
                        'created_at': (metadata or {}).get('created_at', datetime.fromtimestamp(directory.stat().st_ctime).isoformat()),
                        'path': str(directory), 'status': 'ready',
                        **dataset_manager.analyze_dataset(directory)}
            store.save_resource(f'dataset:{directory.name}', 'dataset', metadata)
        uploaded_datasets[directory.name] = metadata
        datasets.append(metadata)
    return {'total_datasets': len(datasets), 'datasets': datasets}


@router.get("/download/dataset/{dataset_id}")
def download_dataset(dataset_id: str):
    filename(dataset_id)
    dataset_path = within(Path(constants.DATASETS_DIR) / dataset_id, ("datasets",), must_exist=False)
    if not dataset_path.is_dir():
        raise HTTPException(404, "数据集不存在")
    temporary = TemporaryDirectory(prefix="vision-dataset-")
    archive = Path(temporary.name) / "dataset.zip"
    try:
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as result:
            for file in sorted(dataset_path.rglob("*")):
                if file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(dataset_path):
                    result.write(file, file.relative_to(dataset_path).as_posix())
    except OSError as exc:
        temporary.cleanup()
        raise HTTPException(409, "数据集暂时无法打包，请刷新后重试") from exc
    return FileResponse(
        archive, filename=f"{dataset_id}.zip", media_type="application/zip",
        background=BackgroundTask(temporary.cleanup)
    )


@router.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: str):
    """删除单个数据集"""
    
    filename(dataset_id)
    dataset_path = within(Path(constants.DATASETS_DIR) / dataset_id, ("datasets",), must_exist=False)
    
    if not dataset_path.exists():
        raise HTTPException(status_code=404, detail="数据集不存在")
    
    assert_dataset_unused(dataset_path)
    try:
        # 使用FileManager删除数据集目录
        file_manager.cleanup_dir(str(dataset_path))
        
        # 从缓存中移除
        if dataset_id in uploaded_datasets:
            del uploaded_datasets[dataset_id]
        
        return {
            "message": f"数据集 {dataset_id} 已删除",
            "deleted_dataset_id": dataset_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"删除数据集失败: {str(e)}")


@router.post("/datasets/batch/delete")
def batch_delete_datasets(request: dict):
    """批量删除数据集"""
    
    dataset_ids = request.get("dataset_ids", [])
    
    if not dataset_ids:
        raise HTTPException(status_code=400, detail="请提供要删除的数据集ID列表")
    
    deleted_count = 0
    failed_deletions = []
    
    for dataset_id in dataset_ids:
        filename(dataset_id)
        dataset_path = within(Path(constants.DATASETS_DIR) / dataset_id, ("datasets",), must_exist=False)
        
        if not dataset_path.exists():
            failed_deletions.append({"id": dataset_id, "error": "数据集不存在"})
            continue
        
        try:
            assert_dataset_unused(dataset_path)
            # 使用FileManager删除数据集目录
            file_manager.cleanup_dir(str(dataset_path))
            
            # 从缓存中移除
            if dataset_id in uploaded_datasets:
                del uploaded_datasets[dataset_id]
            
            deleted_count += 1
            
        except HTTPException:
            raise
        except Exception as e:
            failed_deletions.append({"id": dataset_id, "error": str(e)})
    
    return {
        "message": f"批量删除完成，成功删除 {deleted_count} 个数据集",
        "deleted_count": deleted_count,
        "total_requested": len(dataset_ids),
        "failed_deletions": failed_deletions
    }



def assert_dataset_unused(path):
    with store.connection() as db:
        rows = db.execute("SELECT payload FROM tasks WHERE kind='training' AND status IN ('pending','running','pausing','paused','cancelling')").fetchall()
    import json
    if any(Path(json.loads(row['payload'])['dataset_path']).resolve().is_relative_to(path.resolve()) for row in rows):
        raise HTTPException(409, '数据集正在排队或训练中，请先停止任务')
