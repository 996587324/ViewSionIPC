"""铭牌与辅助固定结构联合定位。只在独立参考区匹配，绝不按待检标签推断方向。"""

import math
import cv2
import numpy as np
from fastapi import HTTPException


class AlignmentFailure(Exception):
    pass


def resize_for_match(frame, side=1600):
    scale = min(1, side / max(frame.shape[:2]))
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if scale < 1:
        gray = cv2.resize(
            gray, (round(gray.shape[1] * scale), round(gray.shape[0] * scale))
        )
    return gray, scale


def corners(box):
    return np.float32(
        [
            [box.x, box.y],
            [box.x + box.width, box.y],
            [box.x + box.width, box.y + box.height],
            [box.x, box.y + box.height],
        ]
    )


def project(points, matrix):
    return cv2.perspectiveTransform(
        np.asarray(points, np.float32).reshape(-1, 1, 2), matrix
    ).reshape(-1, 2)


def locate(reference, current, settings):
    """返回参考原图→当前原图的变换，并要求每个独立基准均支持该变换。"""
    config = settings.alignment
    ref, rs = resize_for_match(reference)
    target, ts = resize_for_match(current)
    anchors = [config.primary, *config.auxiliaries]
    mask = np.zeros_like(ref)
    for anchor in anchors:
        x, y, w, h = [
            round(v * rs) for v in (anchor.x, anchor.y, anchor.width, anchor.height)
        ]
        mask[y : y + h, x : x + w] = 255
    detector = cv2.SIFT_create(nfeatures=5000)
    rk, rd = detector.detectAndCompute(ref, mask)
    tk, td = detector.detectAndCompute(target, None)
    if (
        rd is None
        or td is None
        or len(rd) < config.min_inliers
        or len(td) < config.min_inliers
    ):
        raise AlignmentFailure("铭牌或辅助结构缺少清晰特征，请靠近拍摄并避免反光、遮挡")
    pairs = cv2.BFMatcher().knnMatch(rd, td, k=2)
    candidates = sorted(
        [
            a
            for pair in pairs
            if len(pair) == 2
            for a, b in [pair]
            if a.distance < 0.7 * b.distance
        ],
        key=lambda m: m.distance,
    )
    matches, used = [], set()
    for match in candidates:
        if match.trainIdx not in used:
            used.add(match.trainIdx)
            matches.append(match)
    if len(matches) < config.min_inliers:
        raise AlignmentFailure("独立固定区域匹配不足，无法确定电路板位置和朝向")
    src = np.float32([rk[m.queryIdx].pt for m in matches])
    dst = np.float32([tk[m.trainIdx].pt for m in matches])
    if config.method == "perspective":
        matrix, inliers = cv2.findHomography(
            src, dst, cv2.RANSAC, config.max_error, maxIters=5000, confidence=0.995
        )
    else:
        affine, inliers = cv2.estimateAffinePartial2D(
            src,
            dst,
            method=cv2.RANSAC,
            ransacReprojThreshold=config.max_error,
            maxIters=5000,
            confidence=0.995,
        )
        matrix = np.vstack([affine, [0, 0, 1]]) if affine is not None else None
    if matrix is None or inliers is None or not np.isfinite(matrix).all():
        raise AlignmentFailure("无法求得可靠对齐变换")
    keep = inliers.ravel().astype(bool)
    ratio = float(keep.mean())
    if keep.sum() < config.min_inliers or ratio < config.min_inlier_ratio:
        raise AlignmentFailure("匹配一致性不足，可能为不同板型、铭牌遮挡或拍摄角度过大")
    errors = np.linalg.norm(project(src[keep], matrix) - dst[keep], axis=1)
    if float(np.percentile(errors, 90)) > config.max_error:
        raise AlignmentFailure("对齐误差过大，请调整拍摄角度")
    reports = []
    for anchor in anchors:
        x, y, w, h = [v * rs for v in (anchor.x, anchor.y, anchor.width, anchor.height)]
        local = (
            keep
            & (src[:, 0] >= x)
            & (src[:, 0] <= x + w)
            & (src[:, 1] >= y)
            & (src[:, 1] <= y + h)
        )
        points = src[local]
        area = cv2.contourArea(cv2.convexHull(points)) if len(points) >= 3 else 0
        if len(points) < 6 or area / max(1, w * h) < 0.04:
            raise AlignmentFailure(
                f"基准“{anchor.name}”缺少分布充分的一致匹配，不能仅凭其他区域通过"
            )
        reports.append({"name": anchor.name, "inliers": int(local.sum())})
    full = np.diag([1 / ts, 1 / ts, 1]) @ matrix @ np.diag([rs, rs, 1])
    primary = config.primary
    quad = project(corners(primary), full)
    if not cv2.isContourConvex(quad) or cv2.contourArea(quad, oriented=True) <= 0:
        raise AlignmentFailure("对齐出现镜像或折叠，不能确认方向")
    sx = np.linalg.norm(quad[1] - quad[0]) / primary.width
    sy = np.linalg.norm(quad[3] - quad[0]) / primary.height
    if (
        min(sx, sy) < config.min_scale
        or max(sx, sy) > config.max_scale
        or max(sx, sy) / min(sx, sy) > 3
    ):
        raise AlignmentFailure("缩放或透视变化超出允许范围")
    all_quads = {}
    for crop in settings.crops:
        q = project(corners(crop), full)
        if (
            not np.isfinite(q).all()
            or not cv2.isContourConvex(q)
            or np.any(q[:, 0] < 0)
            or np.any(q[:, 1] < 0)
            or np.any(q[:, 0] > current.shape[1])
            or np.any(q[:, 1] > current.shape[0])
        ):
            raise AlignmentFailure(f"端子组“{crop.name}”未完整出现在照片中，请重拍")
        all_quads[crop.name] = q.tolist()
    delta = math.degrees(math.atan2((quad[1] - quad[0])[1], (quad[1] - quad[0])[0]))
    return full, {
        "status": "passed",
        "reason": "铭牌与辅助结构联合对齐通过",
        "method": config.method,
        "inliers": int(keep.sum()),
        "inlier_ratio": round(ratio, 3),
        "error_pixels": round(float(np.percentile(errors, 90)), 3),
        "rotation_degrees": round(delta, 2),
        "reference_direction_degrees": config.direction_degrees,
        "current_direction_degrees": round(
            (config.direction_degrees + delta + 180) % 360 - 180, 2
        ),
        "scale": round(float((sx + sy) / 2), 3),
        "matrix": full.tolist(),
        "anchors": reports,
        "group_polygons": all_quads,
    }


def crop_original(frame, crop, matrix):
    """直接从当前原图采样局部，不先把整张照片缩小到参考图。"""
    quad = project(corners(crop), matrix)
    scale = max(
        np.linalg.norm(quad[1] - quad[0]) / crop.width,
        np.linalg.norm(quad[3] - quad[0]) / crop.height,
    )
    scale = float(min(scale, 4096 / max(crop.width, crop.height)))
    width, height = (
        max(1, round(crop.width * scale)),
        max(1, round(crop.height * scale)),
    )
    transform = (
        np.diag([scale, scale, 1])
        @ np.array([[1, 0, -crop.x], [0, 1, -crop.y], [0, 0, 1]])
        @ np.linalg.inv(matrix)
    )
    return cv2.warpPerspective(
        frame, transform, (width, height), flags=cv2.INTER_CUBIC
    ), scale


def map_detection(detection, matrix):
    box = type("Box", (), detection)()
    quad = project(corners(box), matrix)
    x, y = quad.min(axis=0)
    x2, y2 = quad.max(axis=0)
    return {
        **detection,
        "reference_box": {k: detection[k] for k in ("x", "y", "width", "height")},
        "x": float(x),
        "y": float(y),
        "width": float(x2 - x),
        "height": float(y2 - y),
        "polygon": quad.tolist(),
    }
