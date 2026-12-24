"""training HTTP routes."""
from fastapi import APIRouter
from utils.dataset_utils import training_dataset_issue
from core.runtime import (
    Dict,
    HTTPException,
    Path,
    Query,
    Request,
    TaskStatus,
    TrainingConfig,
    WebSocket,
    WebSocketDisconnect,
    asyncio,
    datetime,
    filename,
    generate_task_id,
    logger,
    resolve_model,
    store,
    within
)

router = APIRouter(tags=["training"])


@router.get('/training/sources')
def training_sources():
    from core.training_sources import sources
    return {'models': sources()}


@router.get('/training/source-check')
def check_training_source(model_name: str, dataset_id: str = '', class_names: list[str] = Query(default=[])):
    from core.training_sources import describe, compare
    source = describe(model_name)
    labels = []
    if dataset_id:
        filename(dataset_id)
        from core.dataset_audit import audit_dataset
        audit = audit_dataset(within(str(Path('datasets') / dataset_id), ('datasets',)))
        names = audit['classes']
        labels = [names[k] for k in sorted(names)]
        if class_names:
            if not set(class_names).issubset(set(labels)):
                raise HTTPException(422, '筛选类别不在数据集中')
            labels = class_names
    result = compare(source, labels)
    if not dataset_id:
        result.update(classes_changed=False, added=[], removed=[], order_changed=False)
    return {**result, 'dataset_checked': bool(dataset_id)}

@router.post("/train", response_model=Dict[str, str])
def start_training(
    config: TrainingConfig,
    request: Request,
    dataset_path: str = "",
    dataset_id: str = ""
):
    """开始模型训练（使用独立进程）"""
    # 自动导出也是导出操作，不能通过训练入口绕过独立的模型导出权限。
    if config.auto_export_onnx:
        from core.identity import require
        require(request.state.user, 'VisionExport')
    
    if dataset_id:
        filename(dataset_id)
        dataset_path = str(Path("datasets") / dataset_id)
    # 检查数据集路径
    dataset = within(dataset_path, ("datasets",))
    issue = training_dataset_issue(dataset)
    if issue:
        raise HTTPException(status_code=422, detail=issue)
    from core.dataset_audit import audit_dataset
    audit = audit_dataset(dataset)
    if audit['issues']:
        raise HTTPException(422, '数据集存在无效标注，请先修正：' + audit['issues'][0])
    if audit['review_required'] and not config.review_confirmed:
        raise HTTPException(422, audit['warning'])
    if audit['empty_images'] and not config.backgrounds_confirmed:
        raise HTTPException(422, audit['warning'])
    config.model_name = resolve_model(config.model_name)
    from core.training_sources import pin
    names = audit['classes']
    labels = config.class_names or [names[k] for k in sorted(names)]
    if len(labels) != len(set(labels)) or not set(labels).issubset(set(names.values())):
        raise HTTPException(422, '训练类别重复或不在数据集中')
    source = pin(config, labels)
    
    # 生成任务ID
    task_id = generate_task_id()
    
    payload = {"training": {**config.model_dump(), 'source_model': source}, "dataset_path": str(dataset)}
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        if config.delivery_device_id:
            from routers.edge import admin, device_row
            admin(request, 'VisionPublish')
            device = device_row(db, config.delivery_device_id)
            if not device['enabled'] or not config.auto_export_onnx:
                raise HTTPException(422, '自动下发需要启用的工位，并开启训练后导出 ONNX')
            # 产品、工位和操作者由后台冻结，不能信任浏览器自行提交的适用范围。
            payload['delivery'] = {'device_id': device['id'], 'product': device['product'], 'station': device['station'],
                                   'name': (config.project_name.strip() or '训练模型')[:100]}
        task = store.create_task(task_id, "training", payload, request.state.user["username"], db=db)
        if config.delivery_device_id:
            db.execute('''INSERT INTO edge_model_delivery_requests VALUES(?,?,?) ON CONFLICT(device_id)
                DO UPDATE SET request_id=excluded.request_id,requested_at=excluded.requested_at''',
                       (config.delivery_device_id, task_id, task['created_at']))

    return {
        "task_id": task_id,
        "status": "pending",
        "message": "训练任务已进入队列"
    }


@router.get("/status/{task_id}", response_model=TaskStatus)
def get_training_status(task_id: str, request: Request):
    task = store.get_task(task_id)
    if task is None:
        raise HTTPException(404, "任务不存在")
    if not visible_task(task, request):
        raise HTTPException(404, '任务不存在')
    return task


@router.post("/training/pause/{task_id}", response_model=TaskStatus)
def pause_training(task_id: str):
    from core.training_pause import request_pause
    return request_pause(task_id)


@router.post("/training/resume/{task_id}", response_model=TaskStatus)
def resume_training(task_id: str):
    from core.training_pause import resume
    return resume(task_id)


@router.post("/stop/{task_id}")
def stop_training(task_id: str, request: Request):
    current = store.get_task(task_id)
    if current and not visible_task(current, request):
        raise HTTPException(404, '任务不存在')
    task = store.cancel(task_id)
    if task is None:
        raise HTTPException(404, "任务不存在")
    return task


@router.get("/logs/{task_id}")
def get_training_logs(task_id: str, lines: int = Query(50, ge=1, le=1000)):
    """获取训练日志"""
    
    filename(task_id)
    log_file = Path(f"temp/training_logs/{task_id}.log")
    
    if not log_file.exists():
        raise HTTPException(status_code=404, detail="训练日志文件不存在")
    
    try:
        # 读取日志文件的最后N行
        with open(log_file, 'r', encoding='utf-8') as f:
            from collections import deque
            all_lines = list(deque(f, maxlen=lines))
        
        # 获取最后的lines行
        recent_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines
        
        return {
            "task_id": task_id,
            "total_lines": len(all_lines),
            "returned_lines": len(recent_lines),
            "logs": [line.strip() for line in recent_lines]
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"读取训练日志失败: {e}")
        raise HTTPException(status_code=500, detail=f"读取训练日志失败: {str(e)}")


@router.websocket("/ws/logs/{task_id}")
async def training_logs_websocket(websocket: WebSocket, task_id: str):
    """实时训练日志WebSocket端点"""
    await websocket.accept()
    
    filename(task_id)
    log_file = Path(f"temp/training_logs/{task_id}.log")
    last_position = 0
    
    try:
        while True:
            if log_file.exists():
                try:
                    # 检查文件是否有新内容
                    with open(log_file, 'r', encoding='utf-8') as f:
                        f.seek(last_position)
                        new_lines = f.readlines()
                        last_position = f.tell()
                    
                    # 发送新的日志行
                    if new_lines:
                        for line in new_lines:
                            await websocket.send_text(line.strip())
                    
                except HTTPException:
                    raise
                except Exception as e:
                    logger.error(f"读取日志文件失败: {e}")
            
            # 等待一秒后继续检查
            await asyncio.sleep(1)
            
    except WebSocketDisconnect:
        logger.info(f"训练日志WebSocket断开连接: {task_id}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"训练日志WebSocket错误: {e}")
        await websocket.close()


@router.get("/tasks")
def list_tasks(request: Request, limit: int = Query(200, ge=1, le=1000)):
    tasks = [task for task in store.list_tasks(limit) if visible_task(task, request)]
    return {"total_tasks": len(tasks), "tasks": tasks}


@router.delete("/task/{task_id}")
def delete_task(task_id: str, request: Request):
    task = store.get_task(task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    if not visible_task(task, request):
        raise HTTPException(404, '任务不存在')
    if task['status'] in ('pending', 'running', 'pausing', 'paused', 'cancelling'):
        raise HTTPException(409, "请先取消任务并等待终止")
    with store.connection() as db:
        db.execute('DELETE FROM tasks WHERE id=?', (task_id,))
    return {'message': '任务记录已删除，版本及产物仍保留'}


def visible_task(task, request):
    """标注Agent任务包含私人标准图和候选几何，通用任务接口同样执行账号隔离。"""
    if task['kind'] != 'annotation_agent':
        return True
    from routers.annotation_workspace import owner_key
    return task['config'].get('owner_key') == owner_key(request)

