"""端子组父子关系校验与计数；坐标都在配方参考系内。"""

from fastapi import HTTPException


def inside(box, detection):
    x = detection["x"] + detection["width"] / 2
    y = detection["y"] + detection["height"] / 2
    return box.x <= x < box.x + box.width and box.y <= y < box.y + box.height


def overlap(a, b):
    return max(a.x, b.x) < min(a.x + a.width, b.x + b.width) and max(a.y, b.y) < min(
        a.y + a.height, b.y + b.height
    )


def validate_groups(settings, runtime=False):
    crops = {c.name: c for c in settings.crops}
    if len(crops) != len(settings.crops):
        raise HTTPException(422, "裁剪区域名称不能重复")
    for crop in settings.crops:
        if not crop.sequence:
            continue
        if any(r.crop_name == crop.name for r in settings.regions):
            raise HTTPException(422, '同一端子组不能同时使用固定安装位与相对顺序规则，请明确切换检查方式')
        if crop.expected_total is not None and crop.expected_total < len(crop.sequence.items):
            raise HTTPException(422, '整组数量不能小于必需目标数量')
        if crop.sequence.check_order and crop.sequence.basis == 'reference' and not settings.alignment.enabled and not runtime:
            raise HTTPException(422, '按产品基准排序需要启用铭牌与辅助自动对齐')
    for region in settings.regions:
        if not region.crop_name:
            continue
        crop = crops.get(region.crop_name)
        if not crop:
            raise HTTPException(422, f"安装位 {region.name} 关联的端子组不存在")
        if (
            region.x < crop.x
            or region.y < crop.y
            or region.x + region.width > crop.x + crop.width
            or region.y + region.height > crop.y + crop.height
        ):
            raise HTTPException(
                422, f"安装位 {region.name} 必须位于端子组 {crop.name} 内"
            )
    slots = [r for r in settings.regions if r.crop_name]
    for index, slot in enumerate(slots):
        if any(
            slot.crop_name == other.crop_name and overlap(slot, other)
            for other in slots[index + 1 :]
        ):
            raise HTTPException(
                422, "同一端子组的安装位不能重叠；请分别框选实际安装位置"
            )
    groups = [c for c in settings.crops if c.expected_total is not None or c.sequence]
    for index, crop in enumerate(groups):
        required = sum(
            r.expected_count for r in settings.regions if r.crop_name == crop.name
        )
        if crop.expected_total is not None and crop.expected_total < required:
            raise HTTPException(
                422, f"{crop.name} 整组数量不能小于安装位必需数量合计 {required}"
            )
        if any(overlap(crop, other) for other in groups[index + 1 :]):
            raise HTTPException(
                422, "启用整组计数的端子组不能重叠，避免同一目标被多个组重复验收"
            )
    if settings.text_verification.enabled:
        expected = {}
        from core.label_ocr import normalize_text

        from core.relative_order import sequence_items
        for region in [*settings.regions, *sequence_items(settings)]:
            if not region.expected_text:
                continue
            text = normalize_text(region.expected_text)
            if not text:
                raise HTTPException(422, "预期文字不能仅包含空格或分隔符")
            if text in expected and expected[text] != region.label:
                raise HTTPException(422, "同一预期文字不能映射到不同类别")
            expected[text] = region.label
        if not expected:
            raise HTTPException(422, "开启文字核验后至少一个安装位需要填写预期文字")
    alignment = settings.alignment
    if not alignment.enabled:
        return
    if (
        settings.inference_mode != "crop"
        or not alignment.primary
        or not alignment.auxiliaries
    ):
        raise HTTPException(
            422, "自动对齐需启用 ROI 裁剪，并配置铭牌及至少一个辅助固定区域"
        )
    anchors = [alignment.primary, *alignment.auxiliaries]
    for anchor in anchors:
        if (
            anchor.width < 20
            or anchor.height < 20
            or anchor.x + anchor.width > settings.image_width
            or anchor.y + anchor.height > settings.image_height
        ):
            raise HTTPException(422, "定位基准须至少 20×20 像素，且位于参考图内")
        if any(overlap(anchor, crop) for crop in settings.crops):
            raise HTTPException(
                422, "定位基准不能覆盖待检端子组，请选择独立的铭牌或固定结构"
            )
    for index, anchor in enumerate(anchors):
        if any(overlap(anchor, other) for other in anchors[index + 1 :]):
            raise HTTPException(422, "铭牌与辅助定位区域不能重叠")


def checked_groups(settings):
    return [
        c
        for c in settings.crops
        if c.expected_total is not None or c.sequence
        or any(r.crop_name == c.name for r in settings.regions)
    ]


def group_for_detection(settings, detection):
    candidates = [c for c in checked_groups(settings) if inside(c, detection)]
    return (
        min(
            candidates,
            key=lambda c: (c.x + c.width / 2 - detection["x"] - detection["width"] / 2)
            ** 2
            + (c.y + c.height / 2 - detection["y"] - detection["height"] / 2) ** 2,
        ).name
        if candidates
        else ""
    )


def group_rules(settings, detections, matrix=None, label_checks=None):
    rules = []
    for crop in settings.crops:
        if crop.expected_total is None:
            continue
        actual = sum(group_for_detection(settings, d) == crop.name for d in detections)
        rules.append(
            dict(
                name="整组数量：" + crop.name,
                label="全部检出目标",
                expected=crop.expected_total,
                actual=actual,
                verdict="OK" if actual == crop.expected_total else "NG",
                reason="整组数量满足要求"
                if actual == crop.expected_total
                else "存在缺少、重复或额外标签",
            )
        )
    from core.relative_order import sequence_rules
    rules.extend(sequence_rules(settings, detections, [group_for_detection(settings, d) for d in detections],
                                matrix, label_checks))
    return rules
