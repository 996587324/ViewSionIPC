"""按登录用户保存标注工作区；原图独立落盘，草稿元数据使用修订号避免覆盖。"""
import hashlib
import io
import json
import os
import shutil
import uuid
import warnings
import threading
import yaml
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

from core import store
from core.dataset_audit import audit_dataset
from core.limits import upload_limit
from core.paths import filename, within

router = APIRouter(prefix='/annotation/workspace', tags=['annotation'])
thumbnail_slots = threading.BoundedSemaphore(2)


class DraftModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class DraftPoint(DraftModel):
    x: FiniteFloat
    y: FiniteFloat


class DraftAnnotation(DraftModel):
    # 草稿保留原始归一化几何，可保留拖动后尚待调整的越界点；训练导出另行校验。
    category: int = Field(alias='class', ge=0)
    type: Literal['rect', 'polygon'] = 'rect'
    x: FiniteFloat | None = None
    y: FiniteFloat | None = None
    width: FiniteFloat | None = Field(default=None, gt=0)
    height: FiniteFloat | None = Field(default=None, gt=0)
    points: list[DraftPoint] = Field(default_factory=list, max_length=4096)

    @model_validator(mode='after')
    def valid_geometry(self):
        if self.type == 'polygon':
            if len(self.points) < 3:
                raise ValueError('完整多边形至少需要三个顶点')
        elif any(value is None for value in (self.x, self.y, self.width, self.height)):
            raise ValueError('矩形标注缺少坐标或尺寸')
        return self


class DraftImage(DraftModel):
    asset_id: str
    name: str = Field(min_length=1, max_length=255)
    annotations: list[DraftAnnotation] = Field(default_factory=list, max_length=20000)
    frame_index: int | None = Field(default=None, ge=0)
    timestamp: FiniteFloat | None = Field(default=None, ge=0)
    split: Literal['train', 'val', 'test'] | None = None

    @field_validator('name')
    @classmethod
    def safe_name(cls, value):
        if value in ('.', '..') or any(char in value for char in ('/', '\\', '\x00')):
            raise ValueError('图片名称不能包含路径')
        return value


class WorkspaceSave(DraftModel):
    revision: int = Field(ge=0)
    classes: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=1000)
    images: list[DraftImage] = Field(max_length=2000)
    current_image_id: str | None = None
    current_class: int = Field(default=0, ge=0)
    tool: Literal['rect', 'polygon', 'select', 'delete'] = 'rect'
    selected_annotation: int = Field(default=-1, ge=-1)
    draft_polygon: list[DraftPoint] = Field(default_factory=list, max_length=4096)

    @field_validator('classes')
    @classmethod
    def valid_classes(cls, values):
        if any(not value.strip() or len(value.splitlines()) != 1 for value in values):
            raise ValueError('类别名称必须为非空单行文本')
        if len(set(values)) != len(values):
            raise ValueError('类别名称不能重复')
        return values

    @model_validator(mode='after')
    def consistent_selection(self):
        ids = [image.asset_id for image in self.images]
        if len(set(ids)) != len(ids):
            raise ValueError('工作区图片编号重复')
        if self.current_image_id is not None and self.current_image_id not in ids:
            raise ValueError('当前图片不在工作区中')
        if self.classes and self.current_class >= len(self.classes):
            raise ValueError('当前类别超出类别列表')
        for image in self.images:
            if any(box.category >= len(self.classes) for box in image.annotations):
                raise ValueError('标注引用了不存在的类别')
        current = next((image for image in self.images if image.asset_id == self.current_image_id), None)
        if self.selected_annotation >= (len(current.annotations) if current else 0):
            raise ValueError('选中标注不在当前图片中')
        if self.draft_polygon and current is None:
            raise ValueError('未完成多边形必须关联当前图片')
        return self


def owner_key(request: Request) -> str:
    """使用服务端保存的稳定身份；迁移账号沿用旧草稿归属。"""
    from core.identity import workspace_key
    return workspace_key(request.state.user)


def asset_key(owner: str, asset_id: str) -> str:
    try:
        if str(uuid.UUID(asset_id)) != asset_id:
            raise ValueError()
    except ValueError:
        raise HTTPException(422, '图片编号无效')
    return f'annotation-asset:{owner}:{asset_id}'


def image_root(owner: str) -> Path:
    # 与平台数据库位于同一持久化目录，不依赖会被清理的视频帧或浏览器 Blob URL。
    return Path(os.getenv('DATABASE_PATH', 'state/platform.db')).resolve().parent / 'annotation-workspaces' / owner


def empty_workspace():
    return {'revision': 0, 'classes': [], 'images': [], 'current_image_id': None,
            'current_class': 0, 'tool': 'rect', 'selected_annotation': -1, 'draft_polygon': [], 'updated_at': None}


def workspace_key(owner, dataset_id):
    return f'annotation-workspace:{owner}:dataset:{filename(dataset_id)}' if dataset_id else f'annotation-workspace:{owner}'


@router.get('')
def get_workspace(request: Request, dataset_id: str = ''):
    return store.get_resource(workspace_key(owner_key(request), dataset_id)) or empty_workspace()


def imported_annotation(box, class_ids):
    category = class_ids[box['class']]
    if box['type'] == 'polygon':
        return {'class': category, 'type': 'polygon', 'points': [{'x': x, 'y': y} for x, y in box['points']]}
    (left, top), _, (right, bottom), _ = box['points']
    return {'class': category, 'type': 'rect', 'x': max(0, left), 'y': max(0, top),
            'width': min(1, right) - max(0, left), 'height': min(1, bottom) - max(0, top)}


@router.post('/datasets/{dataset_id}')
def import_workspace_dataset(dataset_id: str, request: Request):
    """打开或创建副本。原数据集和普通标注草稿独立于这份草稿。"""
    owner = owner_key(request)
    key = workspace_key(owner, dataset_id)
    current = store.get_resource(key)
    if current:
        return {'revision': current['revision']}
    root = within(Path('datasets') / dataset_id, ('datasets',))
    if not root.is_dir():
        raise HTTPException(404, '数据集不存在')
    try:
        audit = audit_dataset(root)
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise HTTPException(422, '无法读取数据集图片或类别配置') from error
    if audit['issues']:
        raise HTTPException(422, f"请先修正数据集文件后再导入。{audit['issues'][0]}")
    if not audit['images'] or not audit['classes']:
        raise HTTPException(422, '数据集需要包含图片和类别配置')
    names = sorted(audit['classes'])
    class_ids = {category: index for index, category in enumerate(names)}
    entries = []
    images = []
    folder = image_root(owner)
    for item in audit['images']:
        source = (root / item['image']).resolve()
        if not source.is_relative_to(root):
            raise HTTPException(422, '图片路径超出数据集')
        asset_id = str(uuid.uuid4())
        suffix = source.suffix.lower()
        convert = suffix in ('.tif', '.tiff')
        if convert:
            suffix = '.png'
        asset = {'id': asset_id, 'suffix': suffix, 'width': item['width'], 'height': item['height'],
                 'url': f'/api/annotation/workspace/images/{asset_id}'}
        entries.append((source, folder / (asset_id + suffix), asset, convert))
        images.append({'asset_id': asset_id, 'name': source.with_suffix(suffix).name, 'split': item['split'],
                       'annotations': [imported_annotation(box, class_ids) for box in item['objects']]})
    try:
        data = WorkspaceSave(revision=0,
                             classes=[audit['classes'][category] for category in names], images=images,
                             current_image_id=images[0]['asset_id'])
    except ValueError as error:
        raise HTTPException(422, '数据集超出标注草稿支持的图片数量、类别或标注范围') from error
    result = data.model_dump(by_alias=True, mode='json', exclude_none=True)
    copied = []
    committed = False
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for source, target, _, convert in entries:
            copied.append(target)
            if convert:
                with Image.open(source) as image:
                    image.convert('RGB').save(target)
            else:
                shutil.copyfile(source, target)
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT metadata FROM resources WHERE id=?', (key,)).fetchone()
            if row:
                return {'revision': json.loads(row['metadata'])['revision']}
            for image, (_, _, asset, _) in zip(result['images'], entries):
                image.update({key: asset[key] for key in ('url', 'width', 'height')})
                db.execute('INSERT INTO resources VALUES(?,?,?)',
                           (asset_key(owner, asset['id']), 'annotation_asset', json.dumps(asset)))
            result.update(revision=1, updated_at=store.now())
            db.execute('INSERT OR REPLACE INTO resources VALUES(?,?,?)',
                       (key, 'annotation_workspace', json.dumps(result, ensure_ascii=False, allow_nan=False)))
        committed = True
    except OSError as error:
        raise HTTPException(409, '复制数据集图片失败，请确认原数据集仍可用后重试') from error
    finally:
        if not committed:
            for target in copied:
                target.unlink(missing_ok=True)
    return {'revision': result['revision']}


@router.post('/images', status_code=201)
def upload_workspace_image(request: Request, file: UploadFile = File(...)):
    """原图只上传一次；后续自动保存只提交坐标及资源编号，不反复传输图片。"""
    maximum = min(upload_limit(), 25 * 1024**2)
    contents = file.file.read(maximum + 1)
    if len(contents) > maximum:
        raise HTTPException(413, '标注原图超过大小限制')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(contents)) as image:
                width, height = image.size
                suffix = {'PNG': '.png', 'JPEG': '.jpg', 'WEBP': '.webp', 'BMP': '.bmp'}.get(image.format)
                if suffix is None:
                    raise HTTPException(422, '标注原图支持 PNG、JPEG、WEBP、BMP')
                image.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, '无法读取标注原图')
    owner = owner_key(request)
    asset_id = str(uuid.uuid4())
    folder = image_root(owner)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (asset_id + suffix)
    metadata = {'id': asset_id, 'suffix': suffix, 'width': width, 'height': height,
                'url': f'/api/annotation/workspace/images/{asset_id}'}
    try:
        target.write_bytes(contents)
        store.save_resource(asset_key(owner, asset_id), 'annotation_asset', metadata)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return metadata


@router.get('/images/{asset_id}')
def get_workspace_image(asset_id: str, request: Request, thumbnail: bool = False):
    owner = owner_key(request)
    asset = store.get_resource(asset_key(owner, asset_id))
    if asset is None:
        raise HTTPException(404, '标注原图不存在')
    path = image_root(owner) / (asset_id + asset['suffix'])
    if not path.is_file():
        raise HTTPException(404, '标注原图文件不存在')
    if thumbnail:
        # 原图不可变，缩略图按资源编号缓存。限制并发解码，避免多张高分辨率图片挤满内存。
        cached = image_root(owner) / (asset_id + '.thumbnail.jpg')
        with thumbnail_slots:
            if not cached.is_file():
                temporary = cached.with_name(cached.name + '.' + uuid.uuid4().hex + '.tmp')
                try:
                    with Image.open(path) as image:
                        image.draft('RGB', (240, 180))
                        image.thumbnail((240, 180))
                        image.convert('RGB').save(temporary, format='JPEG', quality=80)
                    temporary.replace(cached)
                except (OSError, ValueError) as error:
                    raise HTTPException(422, '无法生成标注缩略图') from error
                finally:
                    temporary.unlink(missing_ok=True)
        return FileResponse(cached, media_type='image/jpeg', headers={'Cache-Control': 'private, no-store'})
    return FileResponse(path, headers={'Cache-Control': 'private, no-store'})


@router.put('')
def save_workspace(data: WorkspaceSave, request: Request, summary: bool = False, dataset_id: str = ''):
    """按修订号原子保存整个草稿，其他标签页修改过后返回冲突，禁止静默覆盖。"""
    owner = owner_key(request)
    resource_id = workspace_key(owner, dataset_id)
    result = data.model_dump(by_alias=True, mode='json', exclude_none=True)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT metadata FROM resources WHERE id=?', (resource_id,)).fetchone()
        current = json.loads(row['metadata']) if row else empty_workspace()
        if current['revision'] != data.revision:
            raise HTTPException(409, '标注工作区已在其他页面更新，请重新加载后继续，当前修改尚未覆盖平台数据。')
        for image in result['images']:
            row = db.execute('SELECT metadata FROM resources WHERE id=?', (asset_key(owner, image['asset_id']),)).fetchone()
            if not row:
                raise HTTPException(422, '工作区引用了不属于当前账号或尚未上传的图片')
            asset = json.loads(row['metadata'])
            if not (image_root(owner) / (image['asset_id'] + asset['suffix'])).is_file():
                raise HTTPException(422, '标注原图文件不存在，未保存草稿')
            image.update({key: asset[key] for key in ('url', 'width', 'height')})
        result.update(revision=data.revision + 1, updated_at=store.now())
        # 空选中项需要显式返回 null，保证前端恢复逻辑一致。
        result.setdefault('current_image_id', None)
        db.execute('INSERT OR REPLACE INTO resources VALUES(?,?,?)',
                   (resource_id, 'annotation_workspace', json.dumps(result, ensure_ascii=False, allow_nan=False)))
    # 自动保存只需要确认修订号；避免把整份多边形草稿再次传回浏览器解析。
    if summary:
        return {key: result[key] for key in ('revision', 'updated_at')}
    return result
