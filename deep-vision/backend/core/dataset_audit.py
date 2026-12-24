"""训练前只读核对标注覆盖、类别数量和缩放后目标大小，不把空标签自动判成背景。"""
import math
import json
from pathlib import Path
import statistics
import yaml
from PIL import Image


def audit_dataset(root: Path):
    root = root.parent if root.is_file() else root
    config = yaml.safe_load((root/'dataset.yaml').read_text(encoding='utf-8-sig')) if (root/'dataset.yaml').is_file() else {}
    names = (config or {}).get('names', [])
    names = {int(k): str(v) for k, v in names.items()} if isinstance(names, dict) else dict(enumerate(names))
    if not names:
        from utils.dataset_utils import read_classes_file
        names = read_classes_file(root/'classes.txt')
    result = {'classes': names, 'splits': {}, 'images': [], 'issues': [], 'empty_images': 0, 'missing_labels': 0}
    for split in ('train', 'val', 'test'):
        counts = {key: 0 for key in names}
        coverage = {key: 0 for key in names}
        summary = {'images': 0, 'annotated_images': 0, 'empty_images': 0, 'missing_labels': 0,
                   'objects': 0, 'objects_per_class': counts, 'images_per_class': coverage}
        sizes = []
        for image in sorted((root/split/'images').rglob('*')):
            if not image.is_file() or image.suffix.lower() not in {'.jpg','.jpeg','.png','.webp','.bmp','.tif','.tiff'}:
                continue
            relative = image.relative_to(root/split/'images')
            label = root/split/'labels'/relative.with_suffix('.txt')
            rows = label.read_text(encoding='utf-8-sig', errors='replace').splitlines() if label.is_file() else []
            try:
                with Image.open(image) as source:
                    width, height = source.size
            except (OSError, ValueError):
                summary['images'] += 1
                result['issues'].append(f'{split}/images/{relative}: 图片无法读取')
                continue
            item = {'image': str(image.relative_to(root)).replace('\\','/'), 'split': split,
                    'width': width, 'height': height, 'label_exists': label.is_file(), 'objects': [], 'issues': []}
            for line_number, line in enumerate(rows, 1):
                if not line.strip():
                    continue
                try:
                    row = line.split(); category = int(row[0]); values = list(map(float, row[1:]))
                    if category not in names or not all(math.isfinite(v) and 0 <= v <= 1 for v in values):
                        raise ValueError()
                    if len(values) == 4:
                        x,y,w,h = values
                        if w <= 0 or h <= 0 or x-w/2 < -1e-6 or y-h/2 < -1e-6 or x+w/2 > 1.000001 or y+h/2 > 1.000001:
                            raise ValueError()
                        points = [[x-w/2,y-h/2],[x+w/2,y-h/2],[x+w/2,y+h/2],[x-w/2,y+h/2]]
                    elif len(values) >= 6 and len(values) % 2 == 0:
                        points = [values[i:i+2] for i in range(0,len(values),2)]
                        w = max(p[0] for p in points)-min(p[0] for p in points)
                        h = max(p[1] for p in points)-min(p[1] for p in points)
                        if w <= 0 or h <= 0: raise ValueError()
                    else:
                        raise ValueError()
                    item['objects'].append({'class': category, 'name': names[category], 'points': points,
                                            'type': 'rect' if len(values) == 4 else 'polygon'})
                    sizes.append(min(w*width,h*height)*640/max(width,height))
                    counts[category] += 1
                except (ValueError, IndexError):
                    item['issues'].append(f'第 {line_number} 行类别或坐标无效')
            for category in {box['class'] for box in item['objects']}:
                coverage[category] += 1
            item['status'] = 'invalid' if item['issues'] else ('labeled' if item['objects'] else 'needs_review')
            summary['images'] += 1
            summary['objects'] += len(item['objects'])
            if item['objects']: summary['annotated_images'] += 1
            else: summary['empty_images'] += 1
            if not label.is_file(): summary['missing_labels'] += 1
            result['images'].append(item)
            result['issues'].extend(f"{item['image']}: {issue}" for issue in item['issues'])
        summary['short_side_at_640'] = {'min': round(min(sizes),2), 'median': round(statistics.median(sizes),2)} if sizes else None
        result['splits'][split] = summary
        result['empty_images'] += summary['empty_images']
        result['missing_labels'] += summary['missing_labels']
    result['warning'] = (f"发现 {result['empty_images']} 张空标签或缺失标签图片。请确认它们是真实无目标背景，或先补齐标注；空标签不等于已人工核验。"
                         if result['empty_images'] else '')
    manifest = root/'review_manifest.json'
    result['review_required'] = False
    if manifest.is_file():
        result['review_required'] = bool(json.loads(manifest.read_text(encoding='utf-8')).get('review_required'))
        if result['review_required']:
            result['warning'] = '这是待人工核对的派生候选数据集，必须检查裁剪范围、类别和漏标后再训练。' + result['warning']
    return result
