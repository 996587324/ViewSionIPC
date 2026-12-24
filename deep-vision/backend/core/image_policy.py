"""图像策略统一入口：文件/像素/边长分别限制，完整大图操作共用并发槽。"""
import json
import os
import threading
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from fastapi import HTTPException

_config_path = Path(__file__).resolve().parents[1] / 'config/image_upload.json'
_config = json.loads(_config_path.read_text(encoding='utf-8'))


def setting(name, maximum):
    value = int(os.getenv('VISION_IMAGE_' + name.upper(), _config[name]))
    if not 1 <= value <= maximum:
        raise ValueError(f'图像配置 {name} 须在 1 到 {maximum} 之间')
    return value


MAX_PIXELS = setting('max_pixels', 128_000_000)
MAX_BYTES = setting('max_bytes', 256 * 1024**2)
MAX_SIDE = setting('max_side', 20000)
PREVIEW_SIDE = setting('preview_side', 4096)
DECODE_CONCURRENCY = setting('decode_concurrency', 4)
_slots = threading.BoundedSemaphore(DECODE_CONCURRENCY)
_local = threading.local()


def public_policy():
    return dict(max_pixels=MAX_PIXELS, max_bytes=MAX_BYTES, max_side=MAX_SIDE,
                preview_side=PREVIEW_SIDE, decode_concurrency=DECODE_CONCURRENCY)


def validate_dimensions(width, height):
    if width < 1 or height < 1 or width > MAX_SIDE or height > MAX_SIDE:
        raise HTTPException(413, f'图像边长不得超过 {MAX_SIDE} 像素；当前 {width}×{height}')
    if width * height > MAX_PIXELS:
        raise HTTPException(413, f'图像 {width}×{height}（{width*height/10000:g} 万像素）超过上限 {MAX_PIXELS/10000:g} 万像素')


def validate_bytes(length):
    if length > MAX_BYTES:
        raise HTTPException(413, f'单张图片不得超过 {MAX_BYTES/1024**2:g} MiB')


@contextmanager
def image_slot():
    # 同一上传流程内的解码、缩略图及保存不重复获取锁，也不提前释放容量。
    depth = getattr(_local, 'depth', 0)
    if not depth and not _slots.acquire(timeout=2):
        raise HTTPException(503, '大图处理繁忙，请稍后重新上传或检测')
    _local.depth = depth + 1
    try:
        yield
    finally:
        _local.depth -= 1
        if not depth:
            _slots.release()


def image_operation(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        with image_slot():
            return function(*args, **kwargs)
    return guarded
