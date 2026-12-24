"""工作台按配方逐项列出实物标签，缺失项也保留独立的结果。"""
from collections import Counter, defaultdict

from core.label_ocr import normalize_text


def row(group, slot, item, detection=None, *, reason='', check_text=False):
    expected_text = item.expected_text.strip()
    observed = detection.get('text', {}) if detection else {}
    observed_label = detection['label'] if detection else ''
    observed_text = observed.get('text', '') if observed.get('status') == 'read' else ''
    if not reason:
        if detection is None:
            reason = '未检出'
        elif observed_label != item.label:
            reason = '位置不符'
        elif expected_text and check_text and not observed_text:
            reason = '线号读不清'
        elif expected_text and normalize_text(observed_text or observed_label) != normalize_text(expected_text):
            reason = '线号不符' if observed_text else '线号未核实'
    return dict(group=group, slot=slot, label=expected_text or item.label, model_label=item.label,
                expected_text=expected_text, observed_label=observed_label, observed_text=observed_text,
                detection_index=detection.get('_check_index') if detection else None,
                verdict='NG' if reason else 'OK', reason=reason)


def sequence_rows(crop, ordered, check_text, *, order_unreliable=False):
    config = crop.sequence
    items = config.items
    desired = Counter(item.label for item in items)
    counts = Counter(d['label'] for d in ordered)
    if config.check_order and not order_unreliable and counts == desired:
        # 目标齐全时按物理顺序逐位判定，交换 U、V 时两个位置都必须报错。
        return [row(crop.name, index, item, detection, check_text=check_text)
                for index, (item, detection) in enumerate(zip(items, ordered), 1)]

    # 有缺项时按身份保留已有证据，避免把后续目标向前挪位或把缺项从清单移除。
    by_label = defaultdict(list)
    for detection in ordered:
        by_label[detection['label']].append(detection)
    assignments = {}
    for index, item in enumerate(items):
        if item.expected_text and len(by_label[item.label]) and desired[item.label] > 1:
            for position, detection in enumerate(by_label[item.label]):
                observed = detection.get('text', {})
                if observed.get('status') == 'read' and (
                        normalize_text(observed.get('text', '')) == normalize_text(item.expected_text)):
                    assignments[index] = by_label[item.label].pop(position)
                    break
    rows = []
    rank = {id(detection): index for index, detection in enumerate(ordered)}
    positioned = []
    for index, item in enumerate(items):
        detection = assignments.get(index)
        issue = ''
        if counts[item.label] > desired[item.label]:
            issue = '同类标签重复'
        elif detection is None and by_label[item.label]:
            if desired[item.label] > 1 and counts[item.label] < desired[item.label]:
                issue = '同类目标缺少，位置无法确认'
            else:
                detection = by_label[item.label].pop(0)
        if detection and config.check_order and order_unreliable:
            issue = issue or '顺序无法确认'
        rows.append(row(crop.name, index + 1, item, detection, reason=issue, check_text=check_text))
        if detection and config.check_order:
            positioned.append((index, rank[id(detection)]))
    for i, (left, left_rank) in enumerate(positioned):
        for right, right_rank in positioned[i + 1:]:
            if left_rank > right_rank:
                for index in (left, right):
                    if rows[index]['verdict'] == 'OK':
                        rows[index].update(verdict='NG', reason='相对顺序不符')
    return rows


def unavailable(settings, reason):
    rows = [row(region.crop_name, region.name, region, reason=reason)
            for region in settings.regions if region.expected_count]
    for crop in settings.crops:
        if crop.sequence:
            rows.extend(row(crop.name, index, item, reason=reason)
                        for index, item in enumerate(crop.sequence.items, 1))
    return rows


def update_verdict(verdict, rows):
    if rows and (verdict != 'OK' or any(item['verdict'] == 'NG' for item in rows)):
        return 'NG'
    return verdict
