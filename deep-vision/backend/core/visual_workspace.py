"""按后台用户隔离调试/监控配置及快照；配置 CAS 保存，图像只作为调试资产。"""
import hashlib
import io
import json
import uuid
from pathlib import Path
import cv2
import numpy as np
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from core import store
from core.paths import within
from core.image_policy import validate_bytes, validate_dimensions, image_operation, image_slot, PREVIEW_SIDE

MAX_DEBUG_TOTAL_BYTES = 256 * 1024**2

def owner_key(request):
    from core.identity import workspace_key
    return workspace_key(request.state.user)


def workspace(owner, kind, default):
    return store.get_resource(f'visual-{kind}:{owner}') or {'revision': 0, 'data': default, 'updated_at': None}


def save_workspace(owner, kind, revision, data):
    identity = f'visual-{kind}:{owner}'
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT metadata FROM resources WHERE id=?', (identity,)).fetchone()
        previous = json.loads(row[0]) if row else {'revision': 0}
        if previous['revision'] != revision:
            raise HTTPException(409, '配置已被其他页面更新，请重新加载后编辑')
        result = {'revision': revision + 1, 'data': data, 'updated_at': store.now()}
        db.execute('INSERT OR REPLACE INTO resources VALUES(?,?,?)', (identity, 'visual_workspace', json.dumps(result)))
    return result


@image_operation
def decode_image(data):
    validate_bytes(len(data))
    try:
        with Image.open(io.BytesIO(data)) as image:
            validate_dimensions(image.width, image.height)
            image.verify()
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError('decode failed')
        validate_dimensions(frame.shape[1], frame.shape[0])
        return frame
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise HTTPException(422, '图像无法解码') from error


def write_preview(frame, original_path):
    """缩略图只用于显示，推理与坐标始终使用转正后的原分辨率图像。"""
    scale = min(1, PREVIEW_SIDE / max(frame.shape[:2]))
    preview = cv2.resize(frame, (max(1, round(frame.shape[1]*scale)), max(1, round(frame.shape[0]*scale))))
    target = Path(original_path).with_suffix('.preview.jpg')
    success, encoded = cv2.imencode('.jpg', preview, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not success:
        raise HTTPException(500, '图像缩略图保存失败')
    encoded.tofile(str(target))
    return target


@image_operation
def read_frame(path):
    # 内部保存的无损 PNG 可能比上传的 JPEG 大；只复核像素，不套用上传字节上限。
    with Image.open(path) as image:
        validate_dimensions(image.width, image.height)
    # numpy 文件读取支持 Windows 中文路径；OpenCV 直接 imread 在部分构建中不支持。
    frame = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(422, '已保存图片无法读取，请重新上传')
    return frame


def preview_asset(original_path):
    target = Path(original_path).with_suffix('.preview.jpg')
    if not target.is_file():
        with image_slot():
            if not target.is_file():
                # 已有缩略图直接发送，不占用大图解码槽。
                frame = read_frame(original_path)
                write_preview(frame, original_path)
    return target


@image_operation
def save_frame(owner, frame, name='监控快照', context=None):
    identity = uuid.uuid4().hex
    directory = Path('temp/visual-debug') / owner
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (identity + '.png')
    if not cv2.imwrite(str(path), frame):
        raise HTTPException(500, '调试图像保存失败')
    thumbnail = write_preview(frame, path)
    result = {'id': identity, 'owner': owner, 'name': Path(name).name[:255], 'path': str(path.resolve()),
              'width': frame.shape[1], 'height': frame.shape[0], 'size': path.stat().st_size + thumbnail.stat().st_size,
              'created_at': store.now(), 'context': context or {}}
    store.save_resource('visual-frame:' + identity, 'visual_frame', result)
    # 每个用户保留最近 50 张 / 256 MiB。单张解码后的大图可能超过配额，
    # 始终保留本次上传的图片，避免接口返回成功后立即删除该图片。
    with store.connection() as db:
        rows = db.execute("SELECT id,metadata FROM resources WHERE kind='visual_frame' ORDER BY rowid DESC").fetchall()
        count, size = 0, 0
        for row in rows:
            item = json.loads(row['metadata'])
            if item['owner'] != owner:
                continue
            count += 1; size += item.get('size', 0)
            if item['id'] != identity and (count > 50 or size > MAX_DEBUG_TOTAL_BYTES):
                asset = within(item['path'], ('temp/visual-debug',), must_exist=False)
                asset.unlink(missing_ok=True)
                asset.with_suffix('.preview.jpg').unlink(missing_ok=True)
                db.execute('DELETE FROM resources WHERE id=?', (row['id'],))
    return result


def frame_asset(owner, identity):
    item = store.get_resource('visual-frame:' + identity)
    if not item or item.get('owner') != owner:
        raise HTTPException(404, '调试图像不存在或不属于当前账号')
    within(item['path'], ('temp/visual-debug',))
    return item
