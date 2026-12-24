"""统一的网页 ONNX/PT 调试引擎：缓存有界、模型串行、原图坐标与 ROI 判定分离。"""
import base64
import hashlib
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path
import cv2
import numpy as np
from fastapi import HTTPException
from core import store
from core.accelerator import cuda_ready, onnx_session
from core.paths import within, model_path
from core.visual_contracts import DebugSettings

_cache = OrderedDict()
_cache_gate = threading.Lock()


def encode_image(frame, max_width=None, quality=85):
    if max_width and frame.shape[1] > max_width:
        frame = cv2.resize(frame, (max_width, round(frame.shape[0] * max_width / frame.shape[1])))
    success, data = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not success:
        raise HTTPException(500, '图像编码失败')
    return 'data:image/jpeg;base64,' + base64.b64encode(data).decode()


def model_descriptor(reference):
    kind, _, value = reference.partition(':')
    name, expected_hash = '', None
    if kind == 'release':
        with store.connection() as db:
            row = db.execute('''SELECT r.*,w.withdrawn_at FROM edge_releases r
                LEFT JOIN edge_release_withdrawals w ON w.release_id=r.id WHERE r.id=?''', (value,)).fetchone()
        if not row or row['withdrawn_at']:
            raise HTTPException(409, '模型版本不存在或已撤回')
        manifest = json.loads(row['manifest'])
        path = within(row['path'], ('edge/releases',))
        name = f"{manifest['name']} / v{manifest['version']}"
        expected_hash = manifest['sha256']
    elif kind == 'export':
        task = store.get_task(value)
        artifact = store.get_resource('export:' + value)
        if not task or task['status'] != 'completed' or not artifact:
            raise HTTPException(409, 'ONNX 导出尚未完成')
        path = within(artifact['path'], ('exports',))
        from core.training_artifacts import model_title
        name = artifact.get('model_name') or model_title(artifact.get('source') or path)
    elif kind == 'model':
        path = Path(model_path(value))
        from core.training_artifacts import model_title
        name = model_title(path)
    else:
        raise HTTPException(422, '请选择可用模型')
    if not path.is_file() or path.suffix.lower() not in ('.onnx', '.pt'):
        raise HTTPException(422, '仅支持现有 ONNX 或 PT 检测模型')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected_hash and digest.lower() != expected_hash.lower():
        raise HTTPException(409, '模型文件与发布哈希不一致')
    stat = path.stat()
    return {'ref': reference, 'name': name, 'path': str(path), 'sha256': digest,
            'format': path.suffix[1:], 'size': stat.st_size, 'mtime': stat.st_mtime_ns}


def available_models():
    from core.training_artifacts import model_title, artifact_catalog
    catalog, _ = artifact_catalog()
    result = []
    with store.connection() as db:
        for row in db.execute('''SELECT r.id,r.manifest FROM edge_releases r LEFT JOIN edge_release_withdrawals w
            ON w.release_id=r.id WHERE w.release_id IS NULL ORDER BY r.created_at DESC'''):
            manifest = json.loads(row['manifest'])
            result.append({'ref': 'release:' + row['id'], 'name': f"{manifest['name']} / v{manifest['version']}",
                           'format': 'onnx', 'group': '已发布 ONNX', 'product': manifest['product'], 'station': manifest['station'], 'labels': manifest.get('labels', [])})
        for row in db.execute("SELECT id,metadata FROM resources WHERE kind='export' ORDER BY rowid DESC LIMIT 200"):
            item = json.loads(row['metadata']); identity = row['id'].removeprefix('export:')
            task = db.execute('SELECT status FROM tasks WHERE id=?', (identity,)).fetchone()
            if task and task['status'] == 'completed' and Path(item['path']).suffix.lower() == '.onnx':
                title = item.get('model_name') or model_title(item.get('source') or item['path'], catalog)
                result.append({'ref': 'export:' + identity, 'name': title,
                               'format': 'onnx', 'group': '已完成导出'})
    # 复用现有模型清单，但部署校验优先选上面两类 ONNX，PT 仅用于训练结果测试。
    from routers.models import list_models
    for item in list_models()['models']:
        if item['type'] in ('trained', 'uploaded') and Path(item['path']).is_file():
            result.append({'ref': 'model:' + item['path'], 'name': item['display_name'], 'format': 'pt', 'group': '训练 / 上传 PT'})
    return result


class Model:
    def __init__(self, descriptor):
        self.lock = threading.Lock()
        self.descriptor = descriptor
        if descriptor['format'] == 'onnx':
            import onnxruntime as ort
            from routers.edge import inspect_onnx
            self.contract = inspect_onnx(Path(descriptor['path']))
            options = ort.SessionOptions(); options.intra_op_num_threads = 1; options.inter_op_num_threads = 1
            self.options = options
            self.engine = onnx_session(descriptor['path'], options)
            self.labels = self.contract['labels']
        else:
            from ultralytics import YOLO
            self.engine = YOLO(descriptor['path'])
            self.device = '0' if cuda_ready() else 'cpu'
            self.labels = list(self.engine.names.values()) if isinstance(self.engine.names, dict) else list(self.engine.names)

    def detect(self, frame, settings):
        if self.descriptor['format'] == 'pt':
            try:
                result = self.engine.predict(frame, conf=settings.confidence, iou=settings.iou, device=self.device, save=False, verbose=False)[0]
            except RuntimeError:
                if self.device == 'cpu':
                    raise
                import logging
                logging.getLogger(__name__).warning('PT GPU 推理失败，重载到 CPU', exc_info=True)
                from ultralytics import YOLO
                self.engine = YOLO(self.descriptor['path'])
                self.device = 'cpu'
                return self.detect(frame, settings)
            boxes = result.boxes
            return [dict(class_id=int(box.cls[0]), label=result.names[int(box.cls[0])], confidence=float(box.conf[0]),
                         x=float(box.xyxy[0][0]), y=float(box.xyxy[0][1]),
                         width=float(box.xyxy[0][2] - box.xyxy[0][0]), height=float(box.xyxy[0][3] - box.xyxy[0][1])) for box in boxes]
        height, width = frame.shape[:2]
        target_w, target_h = self.contract['input_width'], self.contract['input_height']
        ratio = min(target_w / width, target_h / height)
        scaled_w, scaled_h = round(width * ratio), round(height * ratio)
        left, top = (target_w - scaled_w) // 2, (target_h - scaled_h) // 2
        padded = np.full((target_h, target_w, 3), 114, np.uint8)
        padded[top:top + scaled_h, left:left + scaled_w] = cv2.resize(frame, (scaled_w, scaled_h))
        tensor = np.ascontiguousarray(padded[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255
        try:
            values = self.engine.run(None, {self.engine.get_inputs()[0].name: tensor})[0][0].T
        except Exception:
            if 'CUDAExecutionProvider' not in self.engine.get_providers():
                raise
            import logging
            logging.getLogger(__name__).warning('ONNX GPU 推理失败，重载到 CPU', exc_info=True)
            self.engine = onnx_session(self.descriptor['path'], self.options, cpu=True)
            return self.detect(frame, settings)
        scores = values[:, 4:]; classes = scores.argmax(axis=1); confidence = scores.max(axis=1)
        keep = np.flatnonzero(np.isfinite(values).all(axis=1) & (confidence >= settings.confidence))
        candidates = []
        for index in keep:
            cx, cy, bw, bh = values[index, :4]
            x1, y1 = np.clip((cx - bw / 2 - left) / ratio, 0, width), np.clip((cy - bh / 2 - top) / ratio, 0, height)
            x2, y2 = np.clip((cx + bw / 2 - left) / ratio, 0, width), np.clip((cy + bh / 2 - top) / ratio, 0, height)
            if x2 > x1 and y2 > y1:
                candidates.append(dict(class_id=int(classes[index]), label=self.labels[classes[index]], confidence=float(confidence[index]),
                                       x=float(x1), y=float(y1), width=float(x2 - x1), height=float(y2 - y1)))
        detections = []
        for category in set(item['class_id'] for item in candidates):
            items = [item for item in candidates if item['class_id'] == category]
            selected = cv2.dnn.NMSBoxes([[d['x'], d['y'], d['width'], d['height']] for d in items],
                                       [d['confidence'] for d in items], settings.confidence, settings.iou)
            detections.extend(items[int(i)] for i in np.asarray(selected).reshape(-1))
        return sorted(detections, key=lambda d: d['confidence'], reverse=True)[:300]


def loaded_model(descriptor):
    key = descriptor['path'], descriptor['sha256']
    with _cache_gate:
        if key not in _cache:
            try:
                _cache[key] = Model(descriptor)
            except HTTPException:
                raise
            except Exception as error:
                raise HTTPException(422, '模型无法加载，请检查 ONNX 合同、文件完整性及运行时依赖') from error
        _cache.move_to_end(key)
        model = _cache[key]
        while len(_cache) > 4:
            _cache.popitem(last=False)
        return model


def validate_inspection_rules(settings, labels, runtime=False):
    """保存和执行使用同一场景校验；必需类别天然属于允许集合。"""
    from core.inspection_groups import validate_groups
    validate_groups(settings, runtime=runtime)
    from core.relative_order import sequence_items
    group_labels = {i.label for i in sequence_items(settings)}
    normal = {r.label for r in settings.regions} | set(settings.allowed_labels) | group_labels
    defects = set(settings.defect_labels)
    scene = settings.inspection_scene
    if scene == 'assembly' and defects:
        raise HTTPException(422, '正常装配场景不使用缺陷类别，请清空或切换混合检查')
    if scene == 'defect' and normal:
        raise HTTPException(422, '缺陷场景不使用允许类别或装配数量规则，请切换混合检查')
    if scene == 'mixed' and normal & defects:
        raise HTTPException(422, '同一类别不能同时设为允许/必需与禁止出现')
    if scene in ('assembly', 'mixed') and any(r.expected_count < 1 for r in settings.regions):
        raise HTTPException(422, '必须出现的类别数量至少为 1；禁止类别请使用缺陷或混合场景')
    required = {r.label for r in settings.regions} | defects | group_labels
    if scene in ('assembly', 'mixed'):
        required |= set(settings.allowed_labels)
    if not required.issubset(set(labels)):
        raise HTTPException(422, '配方类别不在模型标签中：' + ', '.join(sorted(required - set(labels))))
    if settings.mode != 'recipe':
        return
    if scene in ('assembly', 'mixed') and not normal:
        raise HTTPException(422, '请配置允许出现的类别或必须出现的类别数量规则')
    if scene in ('defect', 'mixed') and not defects:
        raise HTTPException(422, '请配置禁止出现的缺陷类别')
    if scene == 'legacy' and not settings.regions and not defects and not group_labels:
        raise HTTPException(422, '请配置区域数量规则或禁止出现的缺陷类别')


def evaluate(settings, detections, labels, width, height, matrix=None, label_checks=None):
    if settings.mode == 'model':
        return 'TEST', []
    if settings.use_location:
        raise HTTPException(422, '此阶段网页配方试跑使用原图 ROI；启用定位的完整方案请到上位机验收，不会将对齐坐标套用到原图')
    if (settings.image_width, settings.image_height) != (width, height):
        raise HTTPException(422, f'实际图像为 {width}×{height}，配方为 {settings.image_width}×{settings.image_height}，请采用当前图像尺寸并检查 ROI')
    validate_inspection_rules(settings, labels, runtime=True)
    if any(r.x + r.width > width or r.y + r.height > height for r in settings.regions):
        raise HTTPException(422, '检测区域超出原图范围')
    def inside(region, detection):
        cx, cy = detection['x'] + detection['width'] / 2, detection['y'] + detection['height'] / 2
        return region.x <= cx < region.x + region.width and region.y <= cy < region.y + region.height
    assigned = {region.name: [] for region in settings.regions}
    from core.inspection_groups import group_for_detection, group_rules
    from core.label_ocr import normalize_text
    from core.relative_order import sequence_items
    from core.label_checks import row as label_row, update_verdict
    if label_checks is not None:
        for index, detection in enumerate(detections):
            detection['_check_index'] = index
    group_labels = {i.label for i in sequence_items(settings)}
    normal = set(settings.allowed_labels) | {r.label for r in settings.regions} | group_labels
    for detection in detections:
        owner = group_for_detection(settings,detection)
        matching = [r for r in settings.regions if inside(r,detection) and (not r.crop_name or r.crop_name==owner)
                    and ((r.expected_text and settings.text_verification.enabled and detection['label'] in normal) or r.label==detection['label'])]
        if matching:
            best = min(matching, key=lambda r: (r.x + r.width / 2 - detection['x'] - detection['width'] / 2)**2
                       + (r.y + r.height / 2 - detection['y'] - detection['height'] / 2)**2)
            assigned[best.name].append(detection)
    rules = []
    for region in settings.regions:
        actual = len(assigned[region.name]); ok = actual == region.expected_count
        elsewhere = any(d['label'] == region.label for d in detections)
        reason = '数量满足要求' if ok else ('检出了该类别，但目标中心在区域外或已归属其他区域' if actual == 0 and elsewhere else '未检出该类别' if actual == 0 else '目标数量与预期不一致')
        state = 'OK' if ok else 'NG'
        observed = [d.get('text',{'status':'unavailable','text':'','confidence':0}) for d in assigned[region.name]]
        if ok and region.expected_text and settings.text_verification.enabled:
            if any(o['status']!='read' for o in observed):
                state,reason='REVIEW','文字无法可靠读取，请重拍或人工复核'
            elif any(normalize_text(o['text'])!=normalize_text(region.expected_text) for o in observed):
                state,reason='NG','实际文字与该安装位预期不一致，可能装错或顺序错误'
            else:
                reason='数量、安装位置和实际文字均满足要求'
        rules.append(dict(name=region.name, label=region.label, expected=region.expected_count, actual=actual,
                          verdict=state,reason=reason,crop_name=region.crop_name,expected_text=region.expected_text,
                          observed_texts=observed if region.expected_text and settings.text_verification.enabled else []))
        if label_checks is not None and region.expected_count:
            issue = reason if not ok else ''
            if actual == 0 and not elsewhere:
                issue = '未检出'
            matches = assigned[region.name]
            if region.expected_count == 1:
                label_checks.append(label_row(region.crop_name, region.name, region,
                    matches[0] if actual == 1 else None, reason=issue,
                    check_text=settings.text_verification.enabled))
            else:
                # 数量检查显示为一项，继续保留相关线号的核验结果。
                checks = [label_row(region.crop_name, region.name, region, target,
                                    check_text=settings.text_verification.enabled) for target in matches]
                failure = next((check['reason'] for check in checks if check['verdict'] == 'NG'), '')
                label_checks.append({**label_row(region.crop_name, region.name, region,
                    matches[0] if matches else None, reason=issue or failure),
                    'expected_count': region.expected_count, 'actual_count': actual})
    rules.extend(group_rules(settings, detections, matrix, label_checks))
    for label in settings.defect_labels:
        # 历史场景保持旧作用域；新缺陷/混合场景检查整个实际推理范围。
        actual = sum(d['label'] == label and (settings.inspection_scene != 'legacy' or not settings.regions or any(inside(r, d) for r in settings.regions)) for d in detections)
        rules.append(dict(name='缺陷：' + label, label=label, expected=0, actual=actual,
                          verdict='NG' if actual else 'OK', reason='检出了禁止出现的缺陷' if actual else '未检出该缺陷'))
    if settings.inspection_scene in ('assembly', 'mixed'):
        allowed = set(settings.allowed_labels) | {r.label for r in settings.regions} | group_labels
        for label in settings.allowed_labels:
            actual = sum(d['label'] == label for d in detections)
            rules.append(dict(name='允许类别：' + label, label=label, expected='可选', actual=actual,
                              verdict='OK', reason='允许出现，不要求必须存在；必须存在请配置数量规则'))
        other = [d for d in detections if d['label'] not in allowed and d['label'] not in settings.defect_labels]
        policy = settings.other_label_policy
        verdict = {'ignore': 'INFO', 'review': 'REVIEW', 'ng': 'NG'}[policy] if other else 'OK'
        reason = ('检出了其他类别：' + '、'.join(sorted({d['label'] for d in other})) +
                  {'ignore': '；按配置忽略', 'review': '；需人工复核', 'ng': '；不符合允许范围'}[policy]) if other else '检出类别均在允许范围内'
        rules.append(dict(name='类别范围检查', label='其他类别', expected=0, actual=len(other), verdict=verdict, reason=reason))
        # 没有必需项时，空结果不能证明正常装配；不可把漏检当作合格。
        if not settings.regions and not group_labels and not any(d['label'] in allowed for d in detections):
            rules.append(dict(name='有效目标检查', label='允许类别', expected='至少识别到目标', actual=0,
                              verdict='REVIEW', reason='未检出允许类别，无法确认本次检查有效，请复核图像或配置必需数量'))
    states = {rule['verdict'] for rule in rules}
    verdict = 'NG' if 'NG' in states else 'REVIEW' if 'REVIEW' in states else 'OK'
    if label_checks is not None:
        for detection in detections:
            del detection['_check_index']
        verdict = update_verdict(verdict, label_checks)
    return verdict, rules


def active_crops(settings):
    from core.inspection_groups import checked_groups
    if settings.inference_mode == 'crop':
        return settings.crops
    return checked_groups(settings) if settings.mode == 'recipe' else []


def validate_crops(settings, width, height):
    """绝不静默截断越界 ROI，也不把手机画面自动当成已完成定位。"""
    crops = active_crops(settings)
    if not crops and settings.inference_mode != 'crop':
        return
    if (settings.image_width, settings.image_height) != (width, height):
        raise HTTPException(422, '图像尺寸与配方区域不一致，请在当前照片上确认 ROI 后再检测')
    if not crops:
        raise HTTPException(422, 'ROI 推理至少需要一个裁剪区域')
    names = [r.name.strip().casefold() for r in crops]
    if any(not name for name in names) or len(names) != len(set(names)):
        raise HTTPException(422, '裁剪区域名称须非空且唯一')
    if any(r.x + r.width > width or r.y + r.height > height for r in crops):
        raise HTTPException(422, 'ROI 超出当前图片')
    if settings.inference_mode == 'crop' and sum(r.width * r.height for r in crops) > width * height * 4:
        raise HTTPException(422, '裁剪区域总面积超过整图四倍，请减少重复区域')


def label_position(bounds, label_size, image_size, occupied):
    x, y, x2, y2 = bounds
    w, h = label_size
    gap = 8
    center_x, center_y = (x + x2) / 2, (y + y2) / 2
    positions = [(center_x - w / 2, y - h - gap), (x2 + gap, center_y - h / 2),
                 (x - w - gap, center_y - h / 2), (center_x - w / 2, y2 + gap)]
    width, height = image_size

    def penalty(position):
        left, top = position
        return sum(max(0, min(left + w, right) - max(left, x0))
                   * max(0, min(top + h, bottom) - max(top, y0))
                   for x0, y0, right, bottom in occupied)

    candidates = [(max(0, min(left, width - w)), max(0, min(top, height - h))) for left, top in positions]
    return min(candidates, key=penalty)


def annotated_preview(frame, detections, size='large', crops=(), polygons=(), *, class_only=False, coordinate_size=None):
    """在最终预览尺寸上绘字，避免大图缩小时标签再次变得难以辨认。"""
    from PIL import Image, ImageDraw, ImageFont
    height, width = frame.shape[:2]
    scale = min(1, 1280 / max(width, height))
    preview = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))))
    image = Image.fromarray(cv2.cvtColor(preview, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image)
    font_sizes = {'small': 21, 'medium': 28, 'large': 36} if class_only else {'small': 24, 'medium': 36, 'large': 56}
    pixels = min(font_sizes[size], max(10, image.height // 4))
    source_width, source_height = coordinate_size or (width, height)
    sx, sy = image.width / source_width, image.height / source_height
    font = None
    for path in ('C:/Windows/Fonts/msyh.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if Path(path).is_file():
            font = ImageFont.truetype(path, pixels); break
    font = font or ImageFont.load_default()
    for crop in crops:
        draw.rectangle((crop.x * sx, crop.y * sy, (crop.x + crop.width) * sx,
                        (crop.y + crop.height) * sy), outline='#e4a727', width=2)
    for polygon in polygons:
        points=[(float(p[0])*sx,float(p[1])*sy) for p in polygon]
        draw.line([*points,points[0]],fill='#e4a727',width=2)
    def bounds(detection):
        x, y = detection['x'] * sx, detection['y'] * sy
        return x, y, x + detection['width'] * sx, y + detection['height'] * sy

    occupied = [bounds(d) for d in detections]
    for box in occupied:
        draw.rectangle(box, outline='#168642', width=2)
    for detection in detections:
        x, y, x2, y2 = bounds(detection)
        text = (detection['label'] if class_only else
                f"{detection.get('sequence_position', '')} {detection['label']} {detection['confidence']:.2f}".strip())
        # 超长类别分行，保持字体可读；边缘标签放回画布内。
        lines, line = [], ''
        for character in text:
            if line and draw.textlength(line + character, font=font) > max(1, image.width - 12):
                lines.append(line); line = ''
            line += character
        lines.append(line)
        text = '\n'.join(lines)
        box = draw.multiline_textbbox((0, 0), text, font=font, spacing=2)
        tw, th = box[2] - box[0] + 10, box[3] - box[1] + 8
        if class_only:
            tx, ty = label_position((x, y, x2, y2), (tw, th), image.size, occupied)
            cx, cy = tx + tw / 2, ty + th / 2
            anchor = (max(x, min(x2, cx)), max(y, min(y2, cy)))
            draw.line((anchor, (cx, cy)), fill='#168642', width=2)
            occupied.append((tx, ty, tx + tw, ty + th))
        else:
            tx = max(0, min(x, image.width - tw))
            ty = max(0, min(y - th if y >= th else y2, image.height - th))
        draw.rectangle((tx, ty, tx + tw, ty + th), fill='#126334')
        draw.multiline_text((tx + 5 - box[0], ty + 4 - box[1]), text, font=font, fill='white', spacing=2)
    return encode_image(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR))


def merge_crop_detections(detections, settings):
    """还原整图坐标后按类别去重，避免重叠 ROI 把一个目标计数两次。"""
    merged = []
    for category in {d['class_id'] for d in detections}:
        items = [d for d in detections if d['class_id'] == category]
        selected = cv2.dnn.NMSBoxes([[d['x'], d['y'], d['width'], d['height']] for d in items],
                                   [d['confidence'] for d in items], settings.confidence, settings.iou)
        merged.extend(items[int(i)] for i in np.asarray(selected).reshape(-1))
    return sorted(merged, key=lambda d: d['confidence'], reverse=True)[:300]


def roi_preview(crop, image, detections, label_size, alignment=None):
    x, y, w, h = crop.x, crop.y, crop.width, crop.height
    polygon = alignment['group_polygons'][crop.name] if alignment else [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]
    return {**crop.model_dump(), 'coordinate_space': 'reference' if alignment else 'image',
            'source_polygon': polygon, 'sample_width': image.shape[1], 'sample_height': image.shape[0],
            'detections': detections, 'image': encode_image(image, max_width=800),
            'annotated_image': annotated_preview(image, detections, label_size)}


def infer_frame(frame, settings: DebugSettings, descriptor=None, *, include_label_checks=False, include_previews=True):
    start = time.perf_counter()
    descriptor = descriptor or model_descriptor(settings.model_ref)
    stat = Path(descriptor['path']).stat()
    if (stat.st_size, stat.st_mtime_ns) != (descriptor['size'], descriptor['mtime']):
        raise HTTPException(409, '运行期间模型文件已变化，请重新选择并启动')
    model = loaded_model(descriptor)
    height, width = frame.shape[:2]
    from core.relative_geometry import project
    settings, coordinate_mapping = project(settings, width, height)
    alignment = None
    matrix = None
    if settings.alignment.enabled:
        from core.recipe_alignment import locate, AlignmentFailure
        try:
            from core.inspection_recipes import reference_path
            from core.visual_workspace import read_frame
            reference = read_frame(reference_path(settings.plan_id))
            if reference.shape[:2] != (settings.image_height,settings.image_width):
                raise AlignmentFailure('参考图片尺寸与配方不一致')
            validate_inspection_rules(settings,model.labels)
            matrix,alignment = locate(reference,frame,settings)
        except (AlignmentFailure,HTTPException,ValueError,OSError,cv2.error) as error:
            reason = str(getattr(error,'detail',error))[:300]
            from core.label_checks import unavailable
            checks = unavailable(settings, '产品基准未定位') if include_label_checks else []
            return {'verdict':'NG' if checks else 'REVIEW','detections':[],'reference_detections':[],'rules':[],
                    **({'label_checks': checks} if include_label_checks else {}),
                    'labels':model.labels,'roi_results':[],'image_width':width,'image_height':height,
                    'alignment':{'status':'failed','reason':reason},'model':{k:descriptor[k] for k in ('ref','name','sha256','format')},
                    'annotated_image':annotated_preview(frame,[],settings.label_size),'timestamp':store.now(),
                    'duration_ms':round((time.perf_counter()-start)*1000,2)}
        validate_crops(settings,settings.image_width,settings.image_height)
    else:
        validate_crops(settings, width, height)
    from core.image_enhancement import enhance_image
    # 原图始终用于定位、OCR 和结果叠加；仅模型输入经过增强。
    enhanced_frame = enhance_image(frame, settings.image_enhancement)
    roi_results = []
    crops = active_crops(settings)
    with model.lock:
        if settings.inference_mode == 'crop':
            detections = []
            for crop in settings.crops:
                if matrix is not None:
                    from core.recipe_alignment import crop_original
                    local,local_scale = crop_original(enhanced_frame,crop,matrix)
                else:
                    local = enhanced_frame[crop.y:crop.y + crop.height, crop.x:crop.x + crop.width]
                    local_scale = 1
                found = model.detect(local, settings)
                if include_previews:
                    # 视频只需要当前整图，拍照详情保留各裁剪预览。
                    if settings.image_enhancement.enabled:
                        if matrix is not None:
                            original_local, _ = crop_original(frame, crop, matrix)
                        else:
                            original_local = frame[crop.y:crop.y + crop.height, crop.x:crop.x + crop.width]
                    else:
                        original_local = local
                    roi_results.append(roi_preview(crop, original_local, found, settings.label_size, alignment))
                detections.extend({**d, 'x': d['x']/local_scale + crop.x, 'y': d['y']/local_scale + crop.y,
                                   'width':d['width']/local_scale,'height':d['height']/local_scale,
                                   'roi_name': crop.name} for d in found)
            detections = merge_crop_detections(detections, settings)
        else:
            detections = model.detect(enhanced_frame, settings)
    from core.label_ocr import verify_detections
    verify_detections(frame,detections,settings,matrix,model.labels)
    checks = [] if include_label_checks else None
    verdict, rules = evaluate(settings, detections, model.labels,
                              settings.image_width if matrix is not None else width,
                              settings.image_height if matrix is not None else height, matrix, checks)
    if include_previews and settings.inference_mode == 'whole' and crops:
        from core.inspection_groups import group_for_detection
        grouped = {crop.name: [] for crop in crops}
        for detection in detections:
            owner = group_for_detection(settings, detection)
            if owner:
                grouped[owner].append(detection)
        for crop in crops:
            local = frame[crop.y:crop.y + crop.height, crop.x:crop.x + crop.width]
            found = [{**item, 'x': item['x'] - crop.x, 'y': item['y'] - crop.y} for item in grouped[crop.name]]
            roi_results.append(roi_preview(crop, local, found, settings.label_size))
    reference_detections = detections
    aligned_preview = None
    if matrix is not None:
        from core.recipe_alignment import map_detection
        if include_previews:
            preview_scale = min(1,1280/max(settings.image_width,settings.image_height))
            aligned = cv2.warpPerspective(frame,np.diag([preview_scale,preview_scale,1])@np.linalg.inv(matrix),
                (round(settings.image_width*preview_scale),round(settings.image_height*preview_scale)))
            preview_detections=[{**d,**{k:d[k]*preview_scale for k in ('x','y','width','height')}} for d in detections]
            aligned_preview=annotated_preview(aligned,preview_detections,settings.label_size)
        detections = [map_detection(d,matrix) for d in detections]
    return {'verdict': verdict, 'detections': detections, 'rules': rules, 'labels': model.labels,
            **({'label_checks': checks} if include_label_checks else {}),
            'image_width': width, 'image_height': height, 'duration_ms': round((time.perf_counter() - start) * 1000, 2),
            'model': {k: descriptor[k] for k in ('ref', 'name', 'sha256', 'format')},
            'annotated_image': annotated_preview(frame, detections, settings.label_size,
                crops if matrix is None else (),
                list(alignment['group_polygons'].values()) if alignment else (), class_only=include_label_checks),
            'reference_detections':reference_detections if matrix is not None and include_previews else [],'alignment':alignment,
            'aligned_preview':aligned_preview,'reference_width':settings.image_width,'reference_height':settings.image_height,
            'roi_results': roi_results, 'inference_mode': settings.inference_mode, 'coordinate_mapping':coordinate_mapping,
            'image_enhancement': settings.image_enhancement.model_dump(),
            'inspection_scene': settings.inspection_scene, 'timestamp': store.now()}
