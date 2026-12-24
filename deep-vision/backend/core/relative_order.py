"""裁剪组内的类别数量与相对顺序。方向来自配置/固定基准，绝不按预期标签猜方向。"""
from collections import Counter
import numpy as np


def sequence_items(settings):
    return [item for crop in settings.crops if crop.sequence for item in crop.sequence.items]


def project_points(points, matrix):
    points = np.asarray(points, dtype=float)
    if not points.size:
        return np.empty((0, 2), dtype=float)
    if points.ndim != 2 or points.shape[1] != 2 or not np.isfinite(points).all():
        raise ValueError('投影点坐标必须是有限的二维点')
    if matrix is None:
        return points
    transform = np.asarray(matrix, dtype=float)
    if transform.shape != (3, 3) or not np.isfinite(transform).all():
        raise ValueError('投影矩阵必须是有限的 3×3 矩阵')
    with np.errstate(over='ignore', invalid='ignore', divide='ignore'):
        values = np.c_[points, np.ones(len(points))] @ transform.T
        if not np.isfinite(values).all() or np.any(values[:, 2] == 0):
            raise ValueError('投影点无法转换为有限坐标')
        projected = values[:, :2] / values[:, 2:3]
    if not np.isfinite(projected).all():
        raise ValueError('投影点无法转换为有限坐标')
    return projected


def sequence_rules(settings, detections, owners, matrix=None, label_checks=None):
    from core.label_ocr import normalize_text
    from core.label_checks import sequence_rows
    rules = []
    for crop in settings.crops:
        config = crop.sequence
        if not config:
            continue
        found = [d for d, owner in zip(detections, owners) if owner == crop.name]
        expected = Counter(i.label for i in config.items)
        for label, count in expected.items():
            actual = sum(d['label'] == label for d in found)
            rules.append(dict(name=f'{crop.name} · 必需类别 {label}', label=label,
                              expected=count, actual=actual, crop_name=crop.name,
                              verdict='OK' if actual == count else 'NG', reason='数量满足要求' if actual == count else '缺少或重复目标'))
        # 文字按独立识别结果核验，不用安装位置或预期顺序修正模型类别。
        if settings.text_verification.enabled:
            for label in expected:
                texts = [normalize_text(i.expected_text) for i in config.items if i.label == label and i.expected_text]
                if not texts:
                    continue
                observed = [d.get('text', {}) for d in found if d['label'] == label]
                if len(observed) != expected[label]:
                    continue  # 缺少/重复由数量规则报告。
                if any(o.get('status') != 'read' for o in observed):
                    state, reason = 'REVIEW', '文字无法可靠读取，请重拍或复核'
                else:
                    counts = Counter(normalize_text(o.get('text', '')) for o in observed)
                    ok = all(counts[t] >= n for t, n in Counter(texts).items())
                    state, reason = ('OK', '实际文字满足要求') if ok else ('NG', '实际文字与必需目标不一致')
                rules.append(dict(name=f'{crop.name} · 文字 {label}', label=label, expected=' / '.join(texts),
                                  actual=' / '.join(o.get('text', '') for o in observed), verdict=state, reason=reason))
        targets = [d for d in found if d['label'] in expected]
        if not config.check_order:
            if label_checks is not None:
                label_checks.extend(sequence_rows(crop, targets, settings.text_verification.enabled))
            continue
        centers = [[d['x'] + d['width']/2, d['y'] + d['height']/2] for d in targets]
        corners = [[crop.x, crop.y], [crop.x+crop.width, crop.y],
                   [crop.x+crop.width, crop.y+crop.height], [crop.x, crop.y+crop.height]]
        # 自动定位后的检测坐标位于参考系；按画面排序时需先还原到实拍方向。
        transform = matrix if config.basis == 'image' else None
        projection_failed = False
        try:
            points = project_points(centers, transform)
            bounds = project_points(corners, transform)
        except ValueError:
            # 保留原始检测身份以便对照，几何失效时不给出通过或排序位置。
            projection_failed = True
            points = np.asarray(centers, dtype=float).reshape(-1, 2)
            bounds = np.asarray(corners, dtype=float)
        axis = 0 if config.direction in ('left_to_right', 'right_to_left') else 1
        reverse = config.direction in ('right_to_left', 'bottom_to_top')
        indices = sorted(range(len(targets)), key=lambda i: points[i, axis], reverse=reverse)
        gap = (bounds[:, axis].max()-bounds[:, axis].min()) * config.min_gap_ratio
        too_close = any(abs(points[a, axis]-points[b, axis]) <= gap for a, b in zip(indices, indices[1:]))
        if label_checks is not None:
            label_checks.extend(sequence_rows(
                crop, [targets[i] for i in indices], settings.text_verification.enabled,
                order_unreliable=projection_failed or too_close or (config.basis == 'reference' and matrix is None)))
        actual = [targets[i]['label'] for i in indices]
        desired = [i.label for i in config.items]
        state, reason = 'OK', '类别、数量与相对顺序满足要求'
        if Counter(actual) != expected:
            state, reason = 'NG', '必需目标缺少或重复，无法满足排列要求'
        elif projection_failed:
            state, reason = 'REVIEW', '画面坐标投影无效，请重新定位后检测'
        elif config.basis == 'reference' and matrix is None:
            state, reason = 'REVIEW', '未获得可靠的产品基准方向，请自动对齐后再判断顺序'
        else:
            if too_close:
                state, reason = 'REVIEW', '目标沿排序方向距离过近，顺序不明确，请重拍或复核'
            elif actual != desired:
                state, reason = 'NG', '实际排列顺序与预期不一致'
            elif settings.text_verification.enabled:
                for item, index in zip(config.items, indices):
                    if not item.expected_text:
                        continue
                    observed = targets[index].get('text', {})
                    if observed.get('status') != 'read':
                        state, reason = 'REVIEW', '排序位置的文字无法可靠读取'
                        break
                    if normalize_text(observed.get('text', '')) != normalize_text(item.expected_text):
                        state, reason = 'NG', '实际排列位置的文字与预期不一致'
                        break
        if not projection_failed:
            for rank, i in enumerate(indices, 1):
                targets[i]['sequence_position'] = rank
                targets[i]['sequence_group'] = crop.name
        direction_name = {'left_to_right':'从左到右', 'right_to_left':'从右到左', 'top_to_bottom':'从上到下', 'bottom_to_top':'从下到上'}[config.direction]
        rules.append(dict(name=f'相对顺序：{crop.name}', label=direction_name, crop_name=crop.name,
                          expected=' → '.join(desired), actual=' → '.join(actual) or '未检出',
                          verdict=state, reason=reason, expected_order=desired, actual_order=actual,
                          direction=config.direction, basis=config.basis))
    return rules
