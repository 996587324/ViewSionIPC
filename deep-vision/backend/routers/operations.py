"""operations HTTP routes."""
from core.inference_pool import metrics as inference_metrics
from core.runtime import video_processor
from fastapi import APIRouter
from core.runtime import (
    HTTPException,
    datetime,
    grid_sessions,
    inference_manager,
    json,
    realtime_stats,
    store
)

router = APIRouter(tags=["operations"])

@router.get("/")
async def root():
    """API根端点"""
    return {
        "message": "YOLO Training & Inference API",
        "version": "1.0.0",
        "endpoints": {
            "training": "/train",
            "inference": "/predict",
            "export": "/export",
            "status": "/status/{task_id}",
            "models": "/models",
            "docs": "/docs"
        }
    }


@router.get('/metrics')
def metrics():
    import psutil
    from core.accelerator import gpu_status
    from datetime import timezone
    with store.connection() as db:
        queue = {r['status']: r['count'] for r in db.execute('SELECT status,count(*) AS count FROM tasks GROUP BY status')}
        workers = [dict(r) for r in db.execute('SELECT * FROM workers')]
    return {'cpu_percent': psutil.cpu_percent(), 'memory_percent': psutil.virtual_memory().percent,
            'gpu': gpu_status(), 'cached_models': len(inference_manager.models_cache),
            'video_sessions': len(inference_manager.sessions), 'inference': inference_metrics(),
            'dropped_frames': sum(getattr(c, 'dropped', 0) for c in list(video_processor.captures.values())), 'tasks': queue, 'workers': workers}


@router.get('/versions')
def versions():
    with store.connection() as db:
        return [{'id': r['id'], 'kind': r['kind'], **json.loads(r['metadata'])}
                for r in db.execute("SELECT * FROM resources WHERE kind IN ('dataset_version','model_version','export') ORDER BY rowid DESC LIMIT 200")]


@router.get('/ready')
def readiness():
    with store.connection() as db:
        ready = db.execute("SELECT 1 FROM workers WHERE julianday('now')-julianday(heartbeat)<120.0/86400 LIMIT 1").fetchone()
    if not ready:
        raise HTTPException(503, '计算工作进程不可用')
    return {'status': 'ready'}


@router.get("/health")
def health_check():
    """健康检查"""
    
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "active_tasks": len([t for t in store.list_tasks() if t["status"] == "running"]),
        "total_tasks": len(store.list_tasks()),
        "cached_models": len(inference_manager.get_cached_models()),
        "realtime_sessions": len([s for s in realtime_stats.values() if s.get("is_active", False)]),
        "grid_sessions": len([g for g in grid_sessions.values() if g.get("is_active", False)])
    }

