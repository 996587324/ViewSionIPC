"""配方以宽高比例保存区域，执行时投影到当前原图像素；不替代姿态对齐。"""

import math
from fastapi import HTTPException
from core.visual_contracts import DebugSettings


def normalized(settings):
    width, height = settings.image_width, settings.image_height
    if width <= 0 or height <= 0:
        raise HTTPException(422, "百分比区域需要有效的参考图像宽高")

    def box(value):
        result = value.model_dump()
        result.update(
            x=value.x / width,
            y=value.y / height,
            width=value.width / width,
            height=value.height / height,
        )
        return result

    return {
        "contract": "normalized-roi-v1",
        "crops": [box(b) for b in settings.crops],
        "regions": [box(b) for b in settings.regions],
        "primary": box(settings.alignment.primary)
        if settings.alignment.primary
        else None,
        "auxiliaries": [box(b) for b in settings.alignment.auxiliaries],
    }


def restore(settings, geometry, width, height, *, snap=True):
    if geometry.get("contract") != "normalized-roi-v1":
        raise HTTPException(422, "百分比区域合同不受支持，请重新保存配方")

    def box(value, integer):
        x, y, w, h = [value[k] for k in ("x", "y", "width", "height")]
        if min(x, y) < 0 or min(w, h) <= 0 or x + w > 1.000001 or y + h > 1.000001:
            raise HTTPException(422, "区域百分比越界，请检查参考区域")
        if snap or integer:
            # 与浏览器 Math.round 对非负像素的一致规则，避免恰好半像素时差一格。
            left, top = math.floor(x * width + 0.5), math.floor(y * height + 0.5)
            right, bottom = (
                math.floor((x + w) * width + 0.5),
                math.floor((y + h) * height + 0.5),
            )
            if right <= left or bottom <= top:
                raise HTTPException(
                    422,
                    f"{value['name']} 在当前分辨率下不足1像素，请提高分辨率或调整区域",
                )
            return {
                **value,
                "x": left,
                "y": top,
                "width": right - left,
                "height": bottom - top,
            }
        return {
            **value,
            "x": round(x * width, 6),
            "y": round(y * height, 6),
            "width": round(w * width, 6),
            "height": round(h * height, 6),
        }

    data = settings.model_dump()
    data.update(
        image_width=width,
        image_height=height,
        crops=[box(b, True) for b in geometry["crops"]],
        regions=[box(b, False) for b in geometry["regions"]],
    )
    data["alignment"].update(
        primary=box(geometry["primary"], True) if geometry["primary"] else None,
        auxiliaries=[box(b, True) for b in geometry["auxiliaries"]],
    )
    return DebugSettings.model_validate(data)


def recipe_settings(spec):
    # 历史网页配方没有此字段时，利用原参考尺寸计算比例，不原地改写已发布记录。
    raw = {"geometry_mode": "relative", **spec["settings"]}
    settings = DebugSettings.model_validate(raw)
    if settings.geometry_mode == "relative" and spec.get("relative_geometry"):
        return restore(
            settings,
            spec["relative_geometry"],
            settings.image_width,
            settings.image_height,
            snap=False,
        )
    return settings


def project(settings, width, height):
    if settings.alignment.enabled or settings.geometry_mode != "relative":
        return settings, None
    if not (settings.crops or settings.regions):
        return settings, None
    source_w, source_h = settings.image_width, settings.image_height
    if source_w <= 0 or source_h <= 0:
        raise HTTPException(422, "请先设置百分比区域的参考图像尺寸")
    if (source_w, source_h) == (width, height):
        return settings, None
    adjusted = restore(settings, normalized(settings), width, height)
    aspect_changed = abs((width / height) / (source_w / source_h) - 1) > 0.01
    return adjusted, {
        "mode": "relative",
        "reference_size": [source_w, source_h],
        "image_size": [width, height],
        "scale_x": width / source_w,
        "scale_y": height / source_h,
        "aspect_ratio_changed": aspect_changed,
        "reason": "已按当前图片宽高百分比换算区域；宽高比变化，请核对拍摄范围"
        if aspect_changed
        else "已按当前图片宽高百分比换算区域",
    }
