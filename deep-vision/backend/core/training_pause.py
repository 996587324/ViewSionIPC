"""Persist only checkpoints written by the worker for this training task."""
import json
from pathlib import Path
from fastapi import HTTPException
from core import store
from core.paths import filename
from core.training_sources import digest


class PauseAtCheckpoint(Exception):
    pass


def paths(task_id):
    filename(task_id)
    return (Path('runs/train') / f'training_{task_id}' / 'weights/last.pt',
            Path('runs/datasets') / task_id / 'dataset.yaml')


def request_pause(task_id):
    with store.connection() as db:
        changed = db.execute("""UPDATE tasks SET status='pausing',updated_at=?,
            message='等待本轮完成并保存断点，请勿关闭服务'
            WHERE id=? AND kind='training' AND status='running' AND progress<90""",
            (store.now(), task_id))
        if not changed.rowcount:
            raise HTTPException(409, '仅可暂停正在训练且尚未收尾的任务')
    return store.get_task(task_id)


def save_pause(task_id, epoch, epochs):
    last, data = paths(task_id)
    if not 0 < epoch < epochs or not data.is_file():
        raise ValueError('无法保存有效的训练断点')
    checkpoint = dict(epoch=epoch, sha256=digest(last), data_sha256=digest(data))
    with store.connection() as db:
        changed = db.execute("""UPDATE tasks SET status='paused',worker=NULL,
            payload=json_set(payload,'$.checkpoint',json(?)),progress=?,message=?,updated_at=?
            WHERE id=? AND kind='training' AND status='pausing'""",
            (json.dumps(checkpoint), 15+75*epoch/epochs,
             f'已保存第 {epoch}/{epochs} 轮，继续时从第 {epoch+1} 轮开始', store.now(), task_id))
        return bool(changed.rowcount)


def verify(task_id, checkpoint):
    last, data = paths(task_id)
    if not checkpoint or not store.get_resource(f'dataset-version:{task_id}'):
        raise ValueError('缺少原训练断点或数据集快照记录')
    if not last.is_file() or digest(last) != checkpoint['sha256']:
        raise ValueError('训练断点丢失或已更改，无法继续')
    if not data.is_file() or digest(data) != checkpoint['data_sha256']:
        raise ValueError('原训练数据集配置丢失或已更改，无法继续')
    return last


def resume(task_id):
    task = store.get_task(task_id)
    if not task or task['kind'] != 'training' or task['status'] != 'paused':
        raise HTTPException(409, '只能继续已暂停的训练')
    checkpoint = task['config'].get('checkpoint')
    try:
        verify(task_id, checkpoint)
    except (OSError, ValueError) as error:
        raise HTTPException(409, str(error)) from error
    with store.connection() as db:
        changed = db.execute("""UPDATE tasks SET status='pending',message=?,updated_at=?
            WHERE id=? AND status='paused' AND updated_at=?""",
            (f"等待从第 {checkpoint['epoch']+1} 轮继续", store.now(), task_id, task['updated_at']))
        if not changed.rowcount:
            raise HTTPException(409, '任务状态已变化，请刷新')
    return store.get_task(task_id)
