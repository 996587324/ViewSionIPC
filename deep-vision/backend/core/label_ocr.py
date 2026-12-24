"""本地 ONNX 文字核验。保留实际识别文本，不按安装位或相似字符猜测正确答案。"""

import hashlib
import json
import re
import threading
import unicodedata
from pathlib import Path
import cv2
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1] / "models/label-ocr"
_engine = None
_engine_key = None
_gate = threading.RLock()


def normalize_text(text):
    return re.sub(r"[\s\-‐‑–—_]+", "", unicodedata.normalize("NFKC", str(text)).upper())


def status():
    try:
        import rapidocr

        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        ready = bool(manifest.get("files")) and all(
            (ROOT / item["path"]).is_file() for item in manifest["files"]
        )
        fingerprint = hashlib.sha256(
            json.dumps(manifest, sort_keys=True).encode()
        ).hexdigest()
        return {
            "ready": ready,
            "engine": "RapidOCR ONNX CPU",
            "version": manifest.get("version"),
            "sha256": fingerprint,
            "reason": "本地文字模型已准备"
            if ready
            else "本地模型不完整，请运行 OCR 准备脚本",
        }
    except (ImportError, OSError, ValueError):
        return {
            "ready": False,
            "engine": "RapidOCR ONNX CPU",
            "reason": "请安装 requirements-ocr.txt 并运行 prepare_label_ocr.py",
        }


def engine():
    global _engine, _engine_key
    with _gate:
        if not status()["ready"]:
            raise RuntimeError(status()["reason"])
        from rapidocr import RapidOCR

        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        key = (
            status()["sha256"],
            tuple(
                (
                    (ROOT / item["path"]).stat().st_size,
                    (ROOT / item["path"]).stat().st_mtime_ns,
                )
                for item in manifest["files"]
            ),
        )
        if _engine is not None and key == _engine_key:
            return _engine
        for item in manifest["files"]:
            if (
                hashlib.sha256((ROOT / item["path"]).read_bytes()).hexdigest()
                != item["sha256"]
            ):
                raise RuntimeError("OCR 模型校验失败，请重新准备模型")
        # 显式本地模型路径绕过默认下载分支；服务运行中不依赖外网。
        params = {
            "Global.model_root_dir": str(ROOT),
            "Global.log_level": "warning",
            "EngineConfig.onnxruntime.intra_op_num_threads": 1,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
        params.update(
            {
                f"{role}.model_path": str(ROOT / path)
                for role, path in manifest["models"].items()
            }
        )
        _engine = RapidOCR(params=params)
        _engine_key = key
        return _engine


def read_label(image, config):
    if image.size == 0:
        return {
            "status": "unreadable",
            "text": "",
            "confidence": 0,
            "reason": "标签裁剪为空",
        }
    candidates = []
    try:
        with _gate:
            reader = engine()
            for angle in dict.fromkeys(config.rotations):
                rotated = (
                    image
                    if angle == 0
                    else cv2.rotate(
                        image,
                        {
                            90: cv2.ROTATE_90_CLOCKWISE,
                            180: cv2.ROTATE_180,
                            270: cv2.ROTATE_90_COUNTERCLOCKWISE,
                        }[angle],
                    )
                )
                result = reader(rotated, use_cls=True, text_score=0.1)
                texts = list(result.txts or [])
                scores = list(result.scores) if result.scores is not None else []
                if len(texts) == 1 and len(scores) == 1:
                    candidates.append(
                        {
                            "text": texts[0],
                            "confidence": float(scores[0]),
                            "rotation": angle,
                        }
                    )
        if not candidates:
            return {
                "status": "unreadable",
                "text": "",
                "confidence": 0,
                "reason": "未获得唯一清晰文本行",
            }
        best = max(candidates, key=lambda r: r["confidence"])
        high = {
            normalize_text(c["text"])
            for c in candidates
            if c["confidence"] >= config.min_confidence
        }
        state = (
            "read"
            if best["confidence"] >= config.min_confidence and len(high) == 1
            else "unreadable"
        )
        return {
            **best,
            "status": state,
            "reason": "文字识别通过"
            if state == "read"
            else "文字置信度不足或不同方向结果冲突",
            "candidates": candidates,
        }
    except Exception as error:
        return {
            "status": "unavailable",
            "text": "",
            "confidence": 0,
            "reason": str(error)[:200],
        }


def verify_detections(frame, detections, settings, matrix=None, labels=()):
    """识别独立文字后才能映射类别，绝不拿预期类别覆盖实际文字。"""
    if not settings.text_verification.enabled:
        return
    from core.recipe_alignment import project
    import numpy as np

    from core.relative_order import sequence_items
    items = [*settings.regions, *sequence_items(settings)]
    mapping = {
        normalize_text(r.expected_text): r.label
        for r in items
        if r.expected_text
    }
    normal = set(settings.allowed_labels) | {r.label for r in items}
    used = 0
    for detection in detections:
        if detection["label"] not in normal:
            continue
        x, y, w, h = [detection[k] for k in ("x", "y", "width", "height")]
        if used >= 64:
            detection["text"] = {
                "status": "unreadable",
                "text": "",
                "confidence": 0,
                "reason": "本帧文字目标超过64个，请缩小检测范围",
            }
            continue
        used += 1
        margin = 0.05
        x, y = x - w * margin, y - h * margin
        w, h = w * (1 + 2 * margin), h * (1 + 2 * margin)
        if matrix is None:
            image = frame[
                max(0, int(y)) : min(frame.shape[0], int(y + h + 1)),
                max(0, int(x)) : min(frame.shape[1], int(x + w + 1)),
            ]
        else:
            points = project([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], matrix)
            if (
                (points < 0).any()
                or (points[:, 0] >= frame.shape[1]).any()
                or (points[:, 1] >= frame.shape[0]).any()
            ):
                detection["text"] = {
                    "status": "unreadable",
                    "text": "",
                    "confidence": 0,
                    "reason": "标签边界不完整",
                }
                continue
            width = max(1, min(2048, round(np.linalg.norm(points[1] - points[0]))))
            height = max(1, min(1024, round(np.linalg.norm(points[3] - points[0]))))
            transform = cv2.getPerspectiveTransform(
                points.astype(np.float32),
                np.float32([[0, 0], [width, 0], [width, height], [0, height]]),
            )
            image = cv2.warpPerspective(frame, transform, (width, height))
        observed = read_label(image, settings.text_verification)
        detection["text"] = observed
        if observed["status"] == "read" and normalize_text(observed["text"]) in mapping:
            detection["model_label"] = detection["label"]
            detection["label"] = mapping[normalize_text(observed["text"])]
            detection['label_source']='ocr_exact_text'
            if detection["label"] in labels:
                detection["model_class_id"] = detection["class_id"]
                detection["class_id"] = list(labels).index(detection["label"])
