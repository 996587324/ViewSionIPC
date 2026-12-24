"""训练起点的登记、类别核对与排队后校验；不允许 ONNX 作为训练权重。"""
import hashlib
import re
import shutil
from pathlib import Path
from fastapi import HTTPException
from core.paths import model_path, filename


def digest(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def sources():
    from routers.models import list_models
    from core.training_artifacts import artifact_catalog
    records, _ = artifact_catalog()
    result = []
    for item in list_models()['models']:
        if item['type'] not in ('pretrained', 'uploaded', 'trained'):
            continue
        if Path(item['name']).suffix.lower() != '.pt':
            continue
        record = records.get(Path(item.get('path', item['name'])).resolve().parent.parent, {})
        result.append({**item, 'value': item['name'] if item['type'] == 'pretrained' else str(Path(item['path']).resolve()),
                       'source_training_id': record.get('task_id', '')})
    return result


def describe(value):
    path = Path(model_path(value))
    if path.suffix.lower() != '.pt':
        raise HTTPException(422, '继续训练需要原始 PT 权重，ONNX 仅用于推理')
    basic = bool(re.fullmatch(r'(?:yolov8|yolo11)[nslmx]\.pt', path.name)) and (
        path.parent == Path.cwd() or not path.is_absolute() and path.parent == Path('.'))
    matches = [m for m in sources() if m['name'] == value or
               Path(m.get('path', m['name'])).resolve() == path.resolve()]
    if not matches and not basic:
        raise HTTPException(409, '训练起点不在可用模型列表中，请刷新后重新选择')
    item = matches[0] if matches else {'name': path.name, 'type': 'pretrained'}
    initial_hash = digest(path) if path.is_file() else None
    labels = []
    if item['type'] != 'pretrained':
        from ultralytics import YOLO
        try:
            model = YOLO(str(path))
            if model.task != 'detect':
                raise HTTPException(422, '当前训练仅支持目标检测 PT 模型')
            names = model.names
            labels = [names[k] for k in sorted(names)] if isinstance(names, dict) else list(names)
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(422, 'PT 模型无法加载，请确认文件有效且与当前 YOLO 兼容') from error
    if initial_hash and digest(path) != initial_hash:
        raise HTTPException(409, '模型在核对过程中发生变化，请刷新后重新选择')
    return {'name': item.get('display_name') or item['name'], 'model_name': value,
            'path': str(path.resolve()) if path.is_file() else str(path),
            'kind': item['type'], 'sha256': initial_hash,
            'parent_training_id': item.get('source_training_id', ''), 'labels': labels}


def compare(source, dataset_labels):
    old, new = source['labels'], list(dataset_labels)
    changed = source['kind'] != 'pretrained' and old != new
    return {'source': source, 'dataset_labels': new, 'classes_changed': changed,
            'added': [x for x in new if x not in old],
            'removed': [x for x in old if x not in new],
            'order_changed': changed and set(old) == set(new)}


def pin(config, dataset_labels):
    source = describe(config.model_name)
    check = compare(source, dataset_labels)
    if check['classes_changed'] and not config.allow_class_changes:
        raise HTTPException(422, '训练起点与数据集的类别或编号不同，请核对类别差异并明确确认')
    return {**source, 'dataset_labels': check['dataset_labels'],
            'classes_changed': check['classes_changed'], 'mode': 'fine_tune' if source['kind'] != 'pretrained' else 'base'}


def snapshot(source, task_id):
    """复制后再核对哈希，防止排队期间删除、替换或复制过程中被改写。"""
    filename(task_id)
    path = Path(model_path(source['path']))
    if not path.is_file() and source['kind'] == 'pretrained' and source['sha256'] is None:
        # 基础模型允许由现有 YOLO 下载流程在计算进程中准备。
        from ultralytics import YOLO
        model = YOLO(str(path))
        path = Path(model.ckpt_path)
    if not path.is_file():
        raise ValueError('训练起点已删除或不可用，请重新选择模型')
    target = Path('temp/training-inputs') / task_id / 'initial.pt'
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, target)
    actual = digest(target)
    if source.get('sha256') and actual != source['sha256']:
        target.unlink()
        raise ValueError('训练起点在排队后发生变化，已停止任务，请重新确认')
    return target, {**source, 'sha256': actual}
