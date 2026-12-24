"""视觉 Agent 的模型适配与预标注执行。候选结果不会直接写入人工工作区。"""
import base64
import io
import tempfile
from pathlib import Path

from PIL import Image
from core import store
from core.agent_protocols import NoRedirect as NoRedirect, urls, generate


CONFIG_KEY = 'vision-agents:provider'


def provider_config(public=False):
    value = {'enabled': False, 'endpoint': '', 'protocol': 'openai_chat',
             'annotation_model': '', 'report_model': '', 'review_model': '',
             **(store.get_resource(CONFIG_KEY) or {})}
    if public:
        return {**{k: v for k, v in value.items() if k != 'api_key'}, 'has_api_key': bool(value.get('api_key'))}
    return value


def provider_identity(config, agent):
    return {'endpoint': config.get('endpoint'), 'protocol': config.get('protocol', 'openai_chat'),
            'model': config.get(f'{agent}_model')}


def encode_images(images):
    values = []
    for path in images:
        with Image.open(path) as image:
            image.thumbnail((1536, 1536))
            buffer = io.BytesIO()
            image.convert('RGB').save(buffer, 'JPEG', quality=95)
        values.append(base64.b64encode(buffer.getvalue()).decode())
    return values


def call_model(agent, prompt, images=(), expected_provider=None):
    """排队任务冻结发送目标和协议，密钥仅在执行时由服务端读取。"""
    config = provider_config()
    model = config.get(f'{agent}_model')
    if not config.get('enabled') or not config.get('endpoint') or not model:
        raise ValueError('请先由管理员配置并启用 Agent 模型服务')
    if expected_provider:
        previous = {**expected_provider, 'protocol': expected_provider.get('protocol', 'openai_chat')}
        if (previous['protocol'] != config['protocol'] or previous.get('model') != model or
                urls(previous)['inference_url'] != urls(config)['inference_url']):
            raise ValueError('排队期间模型服务地址、协议或模型已变化，请重新确认发送目标并提交')
    return generate(config, model, prompt, encode_images(images))


def asset_path(owner, asset_id):
    from routers.annotation_workspace import asset_key, image_root
    asset = store.get_resource(asset_key(owner, asset_id))
    if not asset:
        raise ValueError('图片不属于当前账号或已不存在')
    path = image_root(owner) / (asset_id + asset['suffix'])
    if not path.is_file():
        raise ValueError('标注原图不存在')
    return path


def validate_boxes(values, classes):
    """仅允许已声明类别和原图归一化坐标，拒绝无效输出而非静默猜测。"""
    from routers.annotation_workspace import DraftAnnotation
    if not isinstance(values, list) or len(values) > 1000:
        raise ValueError('候选标注数量无效')
    result = []
    for value in values:
        box = DraftAnnotation.model_validate(value).model_dump(by_alias=True, exclude_none=True)
        if box['class'] >= len(classes):
            raise ValueError('候选标注引用了未声明的类别')
        if box['type'] == 'polygon':
            points = box['points']
            if not all(0 <= p['x'] <= 1 and 0 <= p['y'] <= 1 for p in points):
                raise ValueError('多边形坐标超出原图')
            area = abs(sum(a['x']*b['y']-b['x']*a['y'] for a,b in zip(points, points[1:]+points[:1]))) / 2
            if area <= 1e-9:
                raise ValueError('多边形面积无效')
        elif not (0 <= box['x'] < 1 and 0 <= box['y'] < 1 and
                  box['x']+box['width'] <= 1.000001 and box['y']+box['height'] <= 1.000001):
            raise ValueError('矩形坐标超出原图')
        result.append(box)
    return result


def annotation_job(payload, task_id):
    """逐图生成持久化候选；中断前已生成的图片仍可审核。"""
    batches = payload.get('reference_batches')
    if batches is None:
        # 已排队的单样本任务仍可由新版 Worker 继续执行。
        batches = [{'group_id': '', 'name': payload['standard'].get('name', ''),
                    'standards': [payload['standard']], 'asset_ids': payload['asset_ids']}]
    assignments = {identity: (index, batch) for index, batch in enumerate(batches) for identity in batch['asset_ids']}
    classes = batches[0]['standards'][0]['classes']
    model = None
    if payload['engine'] == 'yolo':
        from ultralytics import YOLO
        model = YOLO(payload['model_path'])
        names = model.names.values() if isinstance(model.names, dict) else model.names
        if not set(names).intersection(classes):
            raise ValueError('所选YOLO模型与当前类别名称没有交集，请选择本业务模型并统一类别名称')
    from core.annotation_detail import recognize
    created, results = [], []
    cached_references = {}
    # 每个任务独立临时目录：局部图片仅用于请求，不进入数据集或人工草稿。
    with tempfile.TemporaryDirectory(prefix='vision-annotation-') as directory:
        for index, asset_id in enumerate(payload['asset_ids']):
            current = store.get_task(task_id)
            if current and current['status'] in ('cancelling', 'cancelled'):
                raise ValueError('标注任务已取消，保留此前已生成候选')
            batch_index, batch = assignments[asset_id]
            standard = batch['standards'][0]
            path = asset_path(payload['owner_key'], asset_id)
            unknown, analysis = [], {'mode':'yolo', 'coverage_complete':True}
            if model:
                prediction = model.predict(str(path), conf=payload['confidence'], imgsz=1024, verbose=False)[0]
                boxes = []
                for xyxy, category in zip(prediction.boxes.xyxyn.tolist(), prediction.boxes.cls.tolist()):
                    name = prediction.names[int(category)]
                    if name not in classes:
                        continue
                    x1,y1,x2,y2 = [max(0, min(1, float(v))) for v in xyxy]
                    if x2 > x1 and y2 > y1:
                        boxes.append({'class': classes.index(name), 'x': x1, 'y': y1, 'width': x2-x1, 'height': y2-y1})
                note = 'YOLO按类别名称精确映射；空结果不代表背景已审核。'
            else:
                if batch_index not in cached_references:
                    folder = Path(directory) / str(batch_index)
                    folder.mkdir()
                    references = [(sample, asset_path(payload['owner_key'], sample['asset_id']))
                                  for sample in batch['standards']]
                    cached_references[batch_index] = (folder, references)
                folder, references = cached_references[batch_index]
                def progress(part, total):
                    current = store.get_task(task_id)
                    if current and current['status'] in ('cancelling','cancelled'):
                        raise ValueError('标注任务已取消')
                    store.update_task(task_id, 'running', 100*(index+part/total)/len(payload['asset_ids']),
                                      f'图片{index+1}/{len(payload["asset_ids"])} · 高清局部{part+1}/{total}', {'candidate_ids':created})
                boxes, unknown, note, analysis = recognize(
                    standard, references[0][1], path, payload.get('detail_mode','whole'), folder,
                    lambda prompt, images: call_model('annotation', prompt, images, expected_provider=payload.get('provider')),
                    progress, additional_references=references[1:])
            candidate_id = f'{task_id}:{asset_id}'
            candidate = {
                'id': candidate_id, 'task_id': task_id, 'owner_key': payload['owner_key'], 'asset_id': asset_id,
                'classes': classes, 'annotations': validate_boxes(boxes, classes), 'note': note,
                'uncertain_targets': unknown, 'analysis': analysis,
                'result_kind': 'partial' if not analysis['coverage_complete'] else 'with_boxes' if boxes else 'needs_review' if unknown else 'empty',
                'engine': payload['engine'], 'standard_id': standard['id'], 'status': 'pending',
                'model': payload.get('provider', {}).get('model') or payload.get('model_path'),
                'created_at': store.now(), 'base_annotations': payload['base_annotations'][asset_id]}
            if payload['engine'] == 'vision':
                candidate.update(reference_group_id=batch['group_id'] or None, reference_name=batch['name'],
                                 reference_standards=[{'id': sample['id'], 'name': sample.get('name', '')}
                                                      for sample in batch['standards']])
            store.save_resource('annotation-candidate:' + candidate_id, 'annotation_candidate', candidate)
            results.append(candidate)
            created.append(candidate_id)
            summary = {'processed_images':len(results), 'images_with_boxes':sum(bool(c['annotations']) for c in results),
                       'empty_images':sum(not c['annotations'] and not c['uncertain_targets'] and c['analysis']['coverage_complete'] for c in results),
                       'uncertain_images':sum(bool(c['uncertain_targets']) for c in results),
                       'partial_images':sum(not c['analysis']['coverage_complete'] for c in results),
                       'box_count':sum(len(c['annotations']) for c in results),
                       'uncertain_count':sum(len(c['uncertain_targets']) for c in results)}
            store.update_task(task_id, 'running', 100*(index+1)/len(payload['asset_ids']),
                              f'已检查{index+1}/{len(payload["asset_ids"])}张 · 候选{summary["box_count"]}框 · 空结果{summary["empty_images"]}张',
                              {'candidate_ids':created, 'summary':summary})
    return {'candidate_ids': created, 'summary': summary}
