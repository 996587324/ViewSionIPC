"""工作台拍照复核，按候选和配方快照核验实拍证据。"""
import base64
import json
import logging
import math
import re
import secrets
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np
from fastapi import HTTPException
from pydantic import Field, ValidationError

from core.agent_protocols import generate, urls
from core.label_ocr import normalize_text
from core.vision_agents import provider_config
from core.visual_contracts import Contract, DebugSettings, SequenceCheck

MAX_TARGETS = 12
MAX_PENDING = 12
TICKET_TTL = 90
PROVIDER_TIMEOUT = 35
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(2)
_pending = {}
_logger = logging.getLogger(__name__)
TARGET_CHANGED = 'AI 复核服务配置已变化，请关闭 AI 复核，刷新配置后重新开启'

DIRECTIONS = {
    'left_to_right': '画面从左到右', 'right_to_left': '画面从右到左',
    'top_to_bottom': '画面从上到下', 'bottom_to_top': '画面从下到上',
}


class ReviewTarget(Contract):
    endpoint: str = Field(min_length=1, max_length=1000)
    model: str = Field(min_length=1, max_length=150)
    protocol: Literal['openai_chat', 'openai_responses', 'anthropic', 'ollama']


class ReviewTicket(Contract):
    ticket: str = Field(pattern=r'^[A-Za-z0-9_-]{32}$')


class Observation(Contract):
    candidate_id: int | None = Field(strict=True, ge=1, le=MAX_TARGETS)
    status: Literal['read', 'uncertain', 'absent']
    label: str = Field(max_length=100)
    text: str = Field(max_length=100)


class Evidence(Contract):
    coverage_complete: bool | None = Field(default=None, strict=True)
    observations: list[Observation] = Field(max_length=MAX_TARGETS * 2)
    total_targets: int | None = Field(default=None, strict=True, ge=0, le=1000)


@dataclass(frozen=True)
class BoardReview:
    settings: DebugSettings
    labels: list
    reference_detections: list
    matrix: np.ndarray | None
    width: int
    height: int
    photo_size: tuple[int, int]
    group_polygons: list


@dataclass(frozen=True)
class Snapshot:
    owner: str
    base_verdict: str
    target: ReviewTarget
    sequence: SequenceCheck
    expected_total: int | None
    detections: list
    images: list
    positions: list
    label_checks: list
    expires: float
    timer: threading.Timer
    board: BoardReview | None = None


def review_target(config):
    if not config.get('enabled') or not config.get('endpoint') or not config.get('review_model'):
        return None
    return ReviewTarget(endpoint=urls(config)['inference_url'], model=config['review_model'],
                        protocol=config['protocol'])


def _result(base_verdict, status, reason, rows=(), **details):
    return {
        'verdict': 'OK' if status == 'confirmed' else 'NG',
        'ai_review': dict(status=status, reason=reason, base_verdict=base_verdict,
                          observations=list(rows), **details),
    }


def _jpeg(frame, max_side):
    height, width = frame.shape[:2]
    scale = max_side / max(width, height)
    if scale < 1:
        frame = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))),
                           interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ValueError('无法编码复核图片')
    return base64.b64encode(encoded).decode('ascii')


def _images_and_positions(frame, detections):
    height, width = frame.shape[:2]
    images = [_jpeg(frame, 1536)]
    positions = []
    for detection in detections:
        x, y, w, h = (detection[key] for key in ('x', 'y', 'width', 'height'))
        pad = max(6, min(32, round(min(w, h) * .12)))
        left, top = max(0, math.floor(x) - pad), max(0, math.floor(y) - pad)
        right = min(width, math.ceil(x + w) + pad)
        bottom = min(height, math.ceil(y + h) + pad)
        images.append(_jpeg(frame[top:bottom, left:right], 512))
        positions.append([round(100 * (x + w / 2) / width, 1),
                          round(100 * (y + h / 2) / height, 1)])
    return images, positions


def _expire(ticket):
    with _lock:
        _pending.pop(ticket, None)


def prepare(owner, frame, settings, output, target, *, whole=False, standard_path=None):
    """保存已执行配方和同一张照片的证据，第二次请求不接受替换图片或结果。"""
    base = output['verdict']
    scope = output.get('inspection_scope', {})
    if not whole and not scope.get('matched_group'):
        return _result(base, 'unresolved', scope.get('reason', '检测组未匹配'))
    try:
        current = review_target(provider_config())
    except ValueError:
        current = None
    if current != target:
        return _result(base, 'error', TARGET_CHANGED)

    group = next((group for group in settings.crops if group.name == scope.get('matched_group')), None)
    sequence = group.sequence if group else None
    labels = {item.label for item in sequence.items} if sequence else set()
    # 同时保留经 OCR 修正前属于本组的候选，便于发现 YOLO 与实拍间的冲突。
    candidates = [(index, row) for index, row in enumerate(output['detections'])
                  if whole or row['label'] in labels or row.get('model_label') in labels]
    detections = [row for _, row in candidates]
    candidate_ids = {index: number for number, (index, _) in enumerate(candidates, 1)}
    checks = [(row, candidate_ids.get(row['detection_index'])) for row in output.get('label_checks', [])]
    if whole and not checks:
        return _result(base, 'unresolved', '配方未配置可逐项复核的标签标准')
    if whole and not detections:
        return _result(base, 'unresolved', '整板检测未检出可复核的 YOLO 目标')
    if (sequence and len(sequence.items) > MAX_TARGETS) or len(detections) > MAX_TARGETS:
        return _result(base, 'error', f'本组超过 AI 复核的 {MAX_TARGETS} 个目标上限')
    board = None
    try:
        images, positions = _images_and_positions(frame, detections)
        if whole:
            if not standard_path:
                return _result(base, 'error', '请在检测配方中上传 AI 复核标准图')
            from core.paths import within
            from core.relative_geometry import project
            from core.visual_workspace import read_frame
            standard = read_frame(within(standard_path, ('edge/recipes',)))
            images.insert(0, _jpeg(standard, 1536))
            height, width = frame.shape[:2]
            projected, _ = project(settings, width, height)
            alignment = output.get('alignment') or {}
            matrix = alignment.get('matrix')
            reference_detections = output.get('reference_detections', []) if matrix is not None else detections
            if len(reference_detections) != len(detections):
                return _result(base, 'error', '复核候选与配方坐标无法对应')
            board = BoardReview(projected, output['labels'], reference_detections,
                                np.asarray(matrix) if matrix is not None else None,
                                projected.image_width if matrix is not None else width,
                                projected.image_height if matrix is not None else height,
                                (width, height), list(alignment.get('group_polygons', {}).values()))
    except (HTTPException, OSError):
        return _result(base, 'error', '无法读取配方标准图，请检查参考图片后重新检测')
    except (cv2.error, ValueError, OverflowError):
        return _result(base, 'error', '无法生成本次 AI 复核图片')
    ticket = secrets.token_urlsafe(24)
    timeout = threading.Timer(TICKET_TTL, _expire, args=(ticket,))
    timeout.daemon = True
    with _lock:
        if len(_pending) >= MAX_PENDING:
            return _result(base, 'error', 'AI 复核请求较多，请稍后重新检测')
        _pending[ticket] = Snapshot(owner, base, target, sequence, group.expected_total if group else None, detections, images, positions, checks,
                                    time.monotonic() + TICKET_TTL, timeout, board)
        timeout.start()
    return _result(base, 'pending', '正在等待 AI 复核', ticket=ticket)


def _prompt(snapshot):
    if snapshot.board:
        return (
            '第一张是同一配方的标准图，第二张是本次实拍全览，第三张起是本次 YOLO 候选的实拍裁片，依次编号 1、2……。'
            '标准图用于对照字形和目标外观。逐张查看实拍裁片中心的目标。判断只依据本次实拍，'
            '即使实拍与标准图在同一位置的类别不同，也填写实拍类别。不要猜测类别或照抄标准图文字。'
            f'类别字典：{json.dumps(snapshot.board.labels, ensure_ascii=False)}。候选中心百分比：{snapshot.positions}。'
            '看清类别使用 read，label 从类别字典选，text 原样抄录实拍文字。看不清使用 uncertain，无目标使用 absent。'
            '每个编号恰好返回一项。只核对给出的候选，无需判断整张照片是否覆盖完整或扫描其他位置。'
            '只返回 JSON：{"observations":'
            '[{"candidate_id":1,"status":"read","label":"实际类别","text":"实物文字"}]}。'
        )
    labels = sorted({item.label for item in snapshot.sequence.items})
    direction = (f'按{DIRECTIONS[snapshot.sequence.direction]}记录。'
                 if snapshot.sequence.check_order else '记录顺序不限。')
    total = ('请另外填写 total_targets，表示整组实际目标总数（包含可选目标）。无法确认总数时填 null。'
             if snapshot.expected_total is not None else '')
    return (
        '独立检查同一张局部组照片中的全部本组目标。第一张是未标注的全览，后续是候选位置裁片，'
        '按输入次序编号 1、2……，每张裁片中心就是待核对位置；不要把邻近目标误记到这张裁片。'
        f'本组可识别类别字典（无顺序含义）：{json.dumps(labels, ensure_ascii=False)}。'
        f'候选中心相对全览的 X、Y 百分比（按编号）：{snapshot.positions}。'
        f'{direction}逐一检查全览上本组类别的实际目标，额外或漏掉的目标也要报告。'
        '候选之外的本组目标 candidate_id 用 null。同一候选最多记录一次。'
        '看清类别用 read，label 从字典里选，text 原样抄录可见线号（没有可见线号用空字符串）。'
        '有目标但分不清用 uncertain，候选位置没有本组目标用 absent，后两种的 label 和 text 可留空。'
        '整组照片截断、反光、遮挡或无法确认是否还有目标时，coverage_complete 必须为 false。'
        f'不要用编号、类别字典或相邻位置推测看不清的线号。{total}只返回一个 JSON 对象，'
        '格式为 {"coverage_complete": true, "observations": '
        '[{"candidate_id": 1, "status": "read", "label": "实际类别", "text": "实拍文字"}]}。'
    )


def evaluate(snapshot, response):
    # 允许供应商使用常见的 JSON 代码围栏，仍按严格字段合同解析。
    fenced = re.fullmatch(r'```(?:json)?\s*(.*?)\s*```', response.strip(), re.DOTALL | re.IGNORECASE)
    evidence = Evidence.model_validate_json(fenced[1] if fenced else response)
    if snapshot.board:
        return _evaluate_board(snapshot, evidence)
    issues, rows = [], []
    seen = set()
    observed = []
    for item in evidence.observations:
        index = item.candidate_id
        detection = None
        if index is not None:
            if index in seen or index > len(snapshot.detections):
                raise ValueError('AI 返回了不存在或重复的候选编号')
            seen.add(index)
            detection = snapshot.detections[index - 1]
        yolo = (detection.get('model_label') or detection['label']) if detection else ''
        disagreement = ''
        if index is None:
            disagreement = 'AI 发现未对应到 YOLO 的目标'
        elif item.status == 'absent':
            disagreement = 'AI 在该位置未确认目标'
        elif item.status == 'uncertain':
            disagreement = 'AI 无法从实拍确认类别'
        elif not item.label or item.label != yolo or item.label != detection['label']:
            disagreement = 'AI 类别与检测结果不一致'
        elif detection.get('text', {}).get('status') == 'read' and (
                normalize_text(item.text) != normalize_text(detection['text']['text'])):
            disagreement = 'AI 读取的线号与本地 OCR 不一致'
        if disagreement:
            issues.append(disagreement)
        rows.append({**item.model_dump(), 'yolo_label': yolo, 'reason': disagreement,
                     'position': detection.get('sequence_position') if detection else None})
        if item.status == 'read':
            observed.append(item)

    expected = snapshot.sequence.items
    if not evidence.coverage_complete:
        issues.append('无法确认照片完整覆盖本组')
    if len(seen) != len(snapshot.detections):
        issues.append('AI 未逐项确认全部 YOLO 候选')
    desired = Counter(item.label for item in expected)
    if Counter(item.label for item in observed) != desired:
        issues.append('实拍类别或数量与配方不一致')
    if snapshot.expected_total is not None and evidence.total_targets != snapshot.expected_total:
        issues.append('AI 未确认配方要求的整组目标总数')
    if snapshot.sequence.check_order:
        axis = 0 if snapshot.sequence.direction in ('left_to_right', 'right_to_left') else 1
        reverse = snapshot.sequence.direction in ('right_to_left', 'bottom_to_top')
        ids = [item.candidate_id for item in observed]
        positioned = all(index is not None for index in ids)
        if (not positioned or ids != sorted(ids, key=lambda index: snapshot.positions[index - 1][axis], reverse=reverse)
                or [item.label for item in observed] != [item.label for item in expected]):
            issues.append('实拍排列顺序与配方或候选位置不一致')
        if any(want.expected_text and normalize_text(want.expected_text) != normalize_text(got.text)
               for want, got in zip(expected, observed)):
            issues.append('排列位置的线号与配方不一致或无法读取')
    else:
        required_texts = Counter((item.label, normalize_text(item.expected_text))
                                 for item in expected if item.expected_text)
        actual_texts = Counter((item.label, normalize_text(item.text)) for item in observed)
        if required_texts - actual_texts:
            issues.append('实拍线号与配方不一致或无法读取')
    checked_rows = _reviewed_checks(snapshot, rows)
    if any(row['verdict'] == 'NG' for row in checked_rows) and not issues:
        issues.append('存在 AI 未确认的标签')
    if issues:
        return {**_result(snapshot.base_verdict, 'disagreed', '；'.join(dict.fromkeys(issues)), rows),
                'label_checks': checked_rows}
    return {**_result(snapshot.base_verdict, 'confirmed', '实拍类别、数量及配方规定的顺序和线号均已核对', rows),
            'label_checks': checked_rows}


def _evaluate_board(snapshot, evidence):
    from core.relative_order import sequence_items
    from core.visual_engine import evaluate as evaluate_rules

    board = snapshot.board
    text_classes = defaultdict(set)
    for label in board.labels:
        text_classes[normalize_text(label)].add(label)
    for item in [*board.settings.regions, *sequence_items(board.settings)]:
        if item.expected_text:
            text_classes[normalize_text(item.expected_text)].add(item.label)

    detections = [dict(d) for d in board.reference_detections]
    rows, corrections, issues = [], [], []
    candidate_issues = {}
    for item in evidence.observations:
        index = item.candidate_id
        issue = ''
        detection = None
        correction = None
        if index is None:
            issue = 'AI 提示存在未定位的额外目标，请人工核对'
        else:
            if index in candidate_issues or index > len(detections):
                raise ValueError('AI 返回了不存在或重复的候选编号')
            detection = detections[index - 1]
            previous = detection['label']
            if item.status == 'absent':
                issue = 'AI 在该候选框内未确认目标'
            elif item.status == 'uncertain' or item.label not in board.labels:
                issue = 'AI 无法从实拍确认类别'
            elif detection.get('text', {}).get('status') == 'read' and (
                    normalize_text(item.text) != normalize_text(detection['text']['text'])):
                issue = 'AI 读取的线号与本地 OCR 不一致'
            elif item.label != previous:
                if text_classes.get(normalize_text(item.text)) == {item.label}:
                    correction = dict(candidate_id=index, previous_label=previous, label=item.label, text=item.text)
                    detection.update(label=item.label, class_id=board.labels.index(item.label),
                                     model_label=detection.get('model_label') or previous, label_source='ai_review')
                    corrections.append(correction)
                else:
                    issue = 'AI 建议变更类别，实拍文字不足以确认，请人工核对'
            candidate_issues[index] = issue
        if issue:
            issues.append(issue)
        source = snapshot.detections[index - 1] if detection is not None else {}
        rows.append({**item.model_dump(), 'yolo_label': source.get('model_label') or source.get('label', ''),
                     'reason': issue, 'correction': correction, 'position': source.get('sequence_position')})

    if len(candidate_issues) != len(detections):
        issues.append('AI 未逐项确认全部检测目标')
    for detection in detections:
        detection.pop('sequence_position', None)
        detection.pop('sequence_group', None)
    checks = []
    verdict, rules = evaluate_rules(board.settings, detections, board.labels, board.width, board.height,
                                    matrix=board.matrix, label_checks=checks)
    for check in checks:
        index = check['detection_index']
        if index is not None and check['verdict'] == 'OK':
            issue = candidate_issues.get(index + 1, 'AI 未确认该标签')
            if issue:
                check.update(verdict='NG', reason=issue)
    if verdict != 'OK':
        issues.append('复核后的配方未通过，请检查类别、数量、顺序和缺陷规则')
    status = 'disagreed' if issues else 'confirmed'
    reason = '；'.join(dict.fromkeys(issues)) if issues else '实拍候选已逐项确认，配方复判通过'
    if corrections:
        reason = f'已按实拍线号修正 {len(corrections)} 个类别。{reason}'
    result = {**_result(snapshot.base_verdict, status, reason, rows, corrections=corrections),
              'label_checks': checks, 'rules': rules, 'detections': detections}
    if board.matrix is not None:
        from core.recipe_alignment import map_detection
        result.update(reference_detections=detections,
                      detections=[map_detection(d, board.matrix) for d in detections])
    if corrections:
        from core.visual_engine import active_crops, annotated_preview
        photo = cv2.imdecode(np.frombuffer(base64.b64decode(snapshot.images[1]), np.uint8), cv2.IMREAD_COLOR)
        if photo is None:
            raise ValueError('无法读取复核预览图')
        result['annotated_image'] = annotated_preview(
            photo, result['detections'], board.settings.label_size,
            active_crops(board.settings) if board.matrix is None else (), board.group_polygons,
            class_only=True, coordinate_size=board.photo_size)
    return result


def _reviewed_checks(snapshot, rows):
    observations = {row['candidate_id']: row for row in rows if row['candidate_id'] is not None}
    checks = []
    for check, candidate_id in snapshot.label_checks:
        observation = observations.get(candidate_id)
        issue = ''
        if check['verdict'] == 'OK':
            if not observation or observation['status'] != 'read':
                issue = 'AI 未确认该标签'
            elif observation['reason']:
                issue = observation['reason']
            elif check['expected_text'] and normalize_text(observation['text']) != normalize_text(check['expected_text']):
                issue = 'AI 读取线号与配方不符'
        checks.append({**check, 'verdict': 'NG', 'reason': issue} if issue else check)
    return checks


def review(owner, ticket):
    with _lock:
        snapshot = _pending.get(ticket)
        if not snapshot or snapshot.owner != owner or snapshot.expires <= time.monotonic():
            return None
        del _pending[ticket]
        snapshot.timer.cancel()
    base = snapshot.base_verdict
    if not _slots.acquire(blocking=False):
        return _result(base, 'error', 'AI 复核请求较多，请稍后重新检测')
    try:
        config = provider_config()
        if review_target(config) != snapshot.target:
            return _result(base, 'error', TARGET_CHANGED)
        response = generate(config, snapshot.target.model, _prompt(snapshot), snapshot.images,
                            max_tokens=4096, timeout=PROVIDER_TIMEOUT)
        try:
            return evaluate(snapshot, response)
        except (ValidationError, ValueError):
            return _result(base, 'error', 'AI 未返回有效的逐项复核证据')
    except ValueError as error:
        return _result(base, 'error', str(error))
    except Exception:
        _logger.exception('工作台 AI 复核执行失败')
        return _result(base, 'error', 'AI 复核服务暂不可用')
    finally:
        _slots.release()
