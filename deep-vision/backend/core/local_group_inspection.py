"""工作台局部照片：只推理一次，先以类别确定组别，再检查数量与固定画面方向的顺序。"""
import time
from fastapi import HTTPException
from core.visual_contracts import AlignmentSettings, TextVerification
from core.visual_engine import infer_frame, evaluate, annotated_preview, validate_inspection_rules
from core.label_ocr import verify_detections


def match_groups(crops, detections, selected=''):
    """身份匹配不参考数量或顺序，避免把装错的产品匹配成另一个可通过的模板。

    已知组类别必须由一个模板同时解释；两组同时入镜时不任意选择其中一组。
    一个三类别组只看见一种类别时不自动确认身份，允许操作者显式选择候选。
    """
    templates = [(crop, {i.label for i in crop.sequence.items}) for crop in crops if crop.sequence]
    known = set().union(*(labels for _, labels in templates)) if templates else set()
    observed = {d['label'] for d in detections} & known
    candidates = [(c, labels) for c, labels in templates if observed and observed <= labels]
    rows = [dict(name=c.name, expected_items=[i.model_dump() for i in c.sequence.items],
                 direction=c.sequence.direction, check_order=c.sequence.check_order,
                 evidence=sorted(observed & labels)) for c, labels in candidates]
    if selected:
        chosen = next((c for c, _ in candidates if c.name == selected), None)
        if chosen is None:
            raise HTTPException(422, '所选组不是当前照片的候选模板，请重新检测或选择当前候选')
        return chosen, 'matched', rows, '已由操作者选择当前照片对应的检测组'
    if len(candidates) == 1:
        crop, labels = candidates[0]
        if len(observed) >= min(2, len(labels)):
            return crop, 'matched', rows, '已按识别类别自动匹配检测组'
        return None, 'insufficient', rows, '识别类别不足以自动确定组别，请补拍或选择候选组'
    if candidates:
        return None, 'ambiguous', rows, '多个组具有相同或重叠类别，请选择本次拍摄的组'
    if observed:
        return None, 'multiple_groups', [], '识别类别不能由单个组解释，可能拍入多个组或存在类别混淆，请重拍'
    return None, 'unmatched', [], '未识别到可匹配模板的类别，请检查拍摄范围、清晰度和模型'


def infer_local_group(frame, settings, descriptor, selected='', *, preset='', include_label_checks=False):
    started = time.perf_counter()
    templates = [c for c in settings.crops if c.sequence]
    if settings.mode != 'recipe' or not templates:
        raise HTTPException(422, '局部组检测需要按规则判定的配方，并至少配置一组类别数量或相对顺序模板')
    height, width = frame.shape[:2]
    # 全图识别，不运行整板裁剪、百分比投影或铭牌定位。预处理与框坐标沿用模型接口。
    detection_settings = settings.model_copy(update=dict(mode='model', inference_mode='whole',
        crops=[], regions=[], alignment=AlignmentSettings(), text_verification=TextVerification(),
        image_width=width, image_height=height, geometry_mode='pixel'))
    output = infer_frame(frame, detection_settings, descriptor)
    validate_inspection_rules(settings, output['labels'])
    found = output['detections']
    # OCR 使用实际照片及配方内明确的文字映射，不用顺序猜类别。
    verify_detections(frame, found, settings, None, output['labels'])
    if preset:
        group = next((template for template in templates if template.name == preset), None)
        if group is None:
            raise HTTPException(422, '固定检测组不存在，请重新选择')
        status, candidates, reason = 'matched', [], '按所选固定检测组逐项核对'
    else:
        group, status, candidates, reason = match_groups(templates, found, selected)
    scope = dict(mode='local_group', status=status, matched_group=group.name if group else None,
                 selection='preset' if preset else 'manual' if selected else 'auto', candidates=candidates, reason=reason,
                 not_inspected=[c.name for c in settings.crops if group is None or c.name != group.name],
                 full_board_verdict=None, direction_basis='operator_preset')
    verdict, rules = 'REVIEW', []
    checks = [] if include_label_checks else None
    if group:
        # 只构造本次内存中的整图检查范围，不写回配方。画面方向由操作者按预设基准保证。
        local_crop = group.model_copy(update=dict(x=0,y=0,width=width,height=height,
            sequence=group.sequence.model_copy(update={'basis':'image'})))
        effective = settings.model_copy(update=dict(crops=[local_crop], regions=[],
            inference_mode='crop', image_width=width, image_height=height, geometry_mode='pixel',
            alignment=AlignmentSettings()))
        verdict, rules = evaluate(effective, found, output['labels'], width, height, label_checks=checks)
        scope.update(direction=group.sequence.direction, expected_items=[i.model_dump() for i in group.sequence.items])
    # 不输出任何整板 ROI；局部通过绝不表示整板通过。
    return {**output, 'verdict':verdict, 'rules':rules, 'detections':found,
            **({'label_checks': checks} if include_label_checks else {}),
            'annotated_image':annotated_preview(frame,found,settings.label_size,class_only=include_label_checks),
            'roi_results':[], 'alignment':None, 'coordinate_mapping':None,
            'inspection_scope':scope, 'inspection_scene':settings.inspection_scene,
            'duration_ms':round((time.perf_counter()-started)*1000,2)}
