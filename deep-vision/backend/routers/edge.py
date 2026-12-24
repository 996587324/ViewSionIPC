"""Versioned workcell delivery and reviewed field-data ingestion.

Device routes require a scoped bearer credential. Browser routes retain Cookie RBAC.
Original predictions are immutable; annotation revisions and reviews are separate.
"""
import ast
import hashlib
import io
import json
import secrets
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel, Field, ValidationError, field_validator
from core import store
from core.paths import within
from utils.file_utils import FileManager

router = APIRouter(prefix='/edge', tags=['workcells'])


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def admin(request, permission='VisionAdmin'):
    user = request.state.user
    allowed = permission in user['permissions'] if 'permissions' in user else user['role'] == 'admin'
    if not allowed:
        raise HTTPException(403, '此操作需要管理员权限')


def row_or_404(row):
    if row is None:
        raise HTTPException(404, '资源不存在')
    return row


def release_row(db, release_id, *, require_available=False):
    row = row_or_404(db.execute('''SELECT r.*,w.withdrawn_at FROM edge_releases r
        LEFT JOIN edge_release_withdrawals w ON w.release_id=r.id WHERE r.id=?''', (release_id,)).fetchone())
    if require_available and row['withdrawn_at']:
        raise HTTPException(409, '该模型版本已撤回')
    return row


def device_id(request):
    if request.state.user.get('role') != 'device':
        raise HTTPException(403, '需要工位凭证')
    return request.state.user['device_id']


def device_row(db, identity):
    """管理操作仅能作用于未删除工位；归档行保留给样本与下发记录追溯。"""
    return row_or_404(db.execute('''SELECT * FROM edge_devices WHERE id=? AND NOT EXISTS
        (SELECT 1 FROM edge_device_deletions WHERE device_id=edge_devices.id)''', (identity,)).fetchone())


def valid_connection_id(value: str):
    """工位连接名可含中文和空格，但不能包含路径分隔符、控制字符或 URL 保留字符。"""
    return (0 < len(value) <= 100 and value not in ('.', '..')
            and not any(char in '/\\?#%' or ord(char) < 32 or 127 <= ord(char) <= 159 for char in value))


def connection_id(device, all_devices):
    """旧 GUID 不改主键；仅将无歧义的名称公开为连接别名，历史关联保持不变。"""
    name = device['name'].strip()
    matches = {row['id'] for row in all_devices
               if name.casefold() in (row['name'].strip().casefold(), row['id'].casefold())}
    return name if valid_connection_id(name) and matches == {device['id']} else device['id']


class DeviceInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    product: str = Field(min_length=1, max_length=100)
    station: str = Field(min_length=1, max_length=100)

    @field_validator('name')
    @classmethod
    def validate_name(cls, value):
        value = value.strip()
        if not valid_connection_id(value):
            raise ValueError('工位名须为 1–100 个字符，不能包含 /、\\、?、#、%、控制字符或仅为点号')
        return value


@router.post('/devices', status_code=201)
def create_device(data: DeviceInput, request: Request):
    admin(request)
    identity, token = data.name, secrets.token_urlsafe(40)
    with store.connection() as db:
        # 名称和历史主键共享命名空间；写锁保证并发创建同名工位时返回冲突而非串绑。
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT id,name FROM edge_devices').fetchall()
        if any(identity.casefold() in (row['id'].casefold(), row['name'].strip().casefold()) for row in existing):
            raise HTTPException(409, '工位名已存在或已删除并保留追溯，请使用其他唯一名称（不区分大小写）')
        db.execute('INSERT INTO edge_devices(id,name,product,station,token_hash) VALUES(?,?,?,?,?)',
                   (identity, data.name, data.product, data.station, hashlib.sha256(token.encode()).hexdigest()))
    return {'id': identity, 'connection_id': identity, **data.model_dump(), 'token': token}


@router.get('/devices')
def devices():
    with store.connection() as db:
        rows = db.execute('SELECT id,name,product,station,enabled,desired_release,active_release,last_seen,report FROM edge_devices ORDER BY name').fetchall()
        deleted = {row['device_id'] for row in db.execute('SELECT device_id FROM edge_device_deletions')}
        requests = dict(db.execute('SELECT device_id,request_id FROM edge_model_delivery_requests').fetchall())
        return [{**dict(row), 'connection_id': connection_id(row, rows), 'delivery_request_id': requests.get(row['id'])}
                for row in rows if row['id'] not in deleted]


@router.delete('/devices/{identity}')
def delete_device(identity: str, request: Request):
    """逻辑删除工位并撤销云端关联，不删除样本、模型文件和下发历史，不控制本地运行。"""
    admin(request)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row_or_404(db.execute('SELECT id FROM edge_devices WHERE id=?', (identity,)).fetchone())
        # 保留原主键且禁止复用；同名新设备不能继承旧上位机的离线上传队列。
        db.execute('INSERT OR IGNORE INTO edge_device_deletions(device_id,deleted_at,deleted_by) VALUES(?,?,?)',
                   (identity, store.now(), request.state.user['username']))
        db.execute('UPDATE edge_devices SET enabled=0,desired_release=NULL,active_release=NULL WHERE id=?', (identity,))
        db.execute('UPDATE edge_plan_device_state SET desired_id=NULL,active_id=NULL WHERE device_id=?', (identity,))
        db.execute('DELETE FROM edge_model_delivery_requests WHERE device_id=?', (identity,))
    return {'ok': True}


@router.post('/devices/{identity}/credential')
def rotate_credential(identity: str, request: Request):
    admin(request)
    token = secrets.token_urlsafe(40)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        device_row(db, identity)
        db.execute('UPDATE edge_devices SET token_hash=? WHERE id=?', (hashlib.sha256(token.encode()).hexdigest(), identity))
    return {'token': token}


class DeviceEnabled(BaseModel):
    enabled: bool


@router.post('/devices/{identity}/enabled')
def enable_device(identity: str, data: DeviceEnabled, request: Request):
    admin(request)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        device_row(db, identity)
        db.execute('UPDATE edge_devices SET enabled=? WHERE id=?', (data.enabled, identity))
    return {'ok': True}


class ReleaseInput(BaseModel):
    export_task_id: str
    name: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=50)
    product: str = Field(min_length=1, max_length=100)
    station: str = Field(min_length=1, max_length=100)
    evaluation_note: str = Field(min_length=10, max_length=4000)


class ModelSourceInput(BaseModel):
    """为现有工位指定已训练权重；适用产品和工位由后台绑定，无需重新训练。"""
    model_path: str = Field(min_length=1, max_length=2000)
    name: str = Field(min_length=1, max_length=100)
    img_size: int = Field(default=640, ge=32, le=4096)


@router.post('/devices/{identity}/model-source', status_code=202)
def assign_model_source(identity: str, data: ModelSourceInput, request: Request):
    admin(request, 'VisionPublish')
    admin(request, 'VisionExport')
    from core.paths import model_path
    source = Path(model_path(data.model_path))
    if not source.is_file() or source.suffix.lower() != '.pt':
        raise HTTPException(422, '请选择存在的 PT 训练权重，平台将自动生成 ONNX')
    task_id = uuid.uuid4().hex
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        device = device_row(db, identity)
        if not device['enabled']:
            raise HTTPException(409, '请先启用目标工位')
        payload = {'model_path': str(source), 'device_export': True,
                   'config': {'format': 'onnx', 'img_size': data.img_size, 'optimize': False, 'half_precision': False},
                   'delivery': {'device_id': identity, 'product': device['product'], 'station': device['station'],
                                'name': data.name.strip() or '训练模型', 'request_id': task_id}}
        task = store.create_task(task_id, 'export', payload, request.state.user['username'], db=db)
        db.execute('''INSERT INTO edge_model_delivery_requests VALUES(?,?,?) ON CONFLICT(device_id)
            DO UPDATE SET request_id=excluded.request_id,requested_at=excluded.requested_at''',
                   (identity, task_id, task['created_at']))
    return {'task_id': task_id, 'status': 'pending', 'message': 'ONNX 导出完成后自动下发，上位机后台获取'}


def inspect_onnx(path):
    """Contract v1: static batch-1 FP32 YOLO detection, external NMS."""
    import onnx
    model = onnx.load(str(path), load_external_data=False)
    if any(t.data_location == onnx.TensorProto.EXTERNAL for t in model.graph.initializer):
        raise HTTPException(422, '第一版不支持外部权重文件')
    onnx.checker.check_model(model)
    metadata = {item.key: item.value for item in model.metadata_props}
    if metadata.get('task') != 'detect':
        raise HTTPException(422, '仅支持带 detect 元数据的 YOLO 目标检测模型')
    names = ast.literal_eval(metadata.get('names', '{}'))
    if isinstance(names, dict):
        names = [names[i] for i in range(len(names))]
    if not names or not all(isinstance(n, str) and n for n in names) or len(set(names)) != len(names):
        raise HTTPException(422, '模型标签为空、重复或无效')
    inputs, outputs = model.graph.input, model.graph.output
    shape = lambda node: [dim.dim_value for dim in node.type.tensor_type.shape.dim]
    if len(inputs) != 1 or inputs[0].type.tensor_type.elem_type != onnx.TensorProto.FLOAT:
        raise HTTPException(422, '需要单输入 FP32 模型')
    dimensions = shape(inputs[0])
    if len(dimensions) != 4 or dimensions[:2] != [1, 3] or min(dimensions[2:]) < 32:
        raise HTTPException(422, '需要静态输入 [1,3,H,W]')
    if len(outputs) != 1 or len(shape(outputs[0])) != 3 or shape(outputs[0])[:2] != [1, 4 + len(names)]:
        raise HTTPException(422, '需要无内置 NMS 的输出 [1,4+类别数,N]')
    return {'labels': names, 'input_width': dimensions[3], 'input_height': dimensions[2],
            'opset': max(item.version for item in model.opset_import), 'task': 'detect',
            'contract': 'yolo-detect-v1', 'dtype': 'float32', 'preprocess': 'letterbox-rgb-0to1',
            'postprocess': 'client-nms', 'minimum_client_version': '1.0.0'}


@router.post('/releases', status_code=201)
def publish_release(data: ReleaseInput, request: Request):
    admin(request, 'VisionPublish')
    task = store.get_task(data.export_task_id)
    artifact = store.get_resource(f'export:{data.export_task_id}')
    if not task or task['status'] != 'completed' or not artifact:
        raise HTTPException(409, '请选择已完成的 ONNX 导出任务')
    source = within(artifact['path'], ('exports',))
    return publish_onnx(data, source, request.state.user['username'])


def publish_onnx(data, source, owner, *, delivery=None):
    """网页发布与训练自动发布共用文件合同校验；下发意图在同一事务内复核并更新。"""
    if source.suffix.lower() != '.onnx' or not source.is_file():
        raise HTTPException(422, '导出产物必须是单文件 ONNX')
    identity = uuid.uuid4().hex
    directory = Path('edge/releases') / identity
    directory.mkdir(parents=True)
    target = directory / 'model.onnx'
    try:
        shutil.copyfile(source, target)
        try:
            description = inspect_onnx(target)
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(422, f'模型兼容性检查失败：{error}') from error
        with target.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        manifest = {'id': identity, **data.model_dump(), **description, 'sha256': digest,
                    'size_bytes': target.stat().st_size, 'created_at': store.now()}
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if delivery:
                device = device_row(db, delivery['device_id'])
                if not device['enabled'] or (device['product'], device['station']) != (data.product, data.station):
                    raise HTTPException(409, '工位已停用或适用范围变化，未自动下发')
            db.execute('INSERT INTO edge_releases VALUES(?,?,?,?,?,?,?)',
                       (identity, data.name, data.version, encode(manifest), str(target.resolve()), store.now(), owner))
            if delivery:
                pending = db.execute('SELECT request_id FROM edge_model_delivery_requests WHERE device_id=?', (device['id'],)).fetchone()
                # 仅最新一次明确指定给该工位的训练可以更新候选版本；旧导出晚完成也不会覆盖新意图。
                if pending and pending['request_id'] == delivery.get('request_id', delivery.get('training_task_id')):
                    db.execute('UPDATE edge_devices SET desired_release=? WHERE id=?', (identity, device['id']))
                    db.execute('UPDATE edge_plan_device_state SET desired_id=NULL WHERE device_id=?', (device['id'],))
    except sqlite3.IntegrityError as error:
        shutil.rmtree(directory)
        raise HTTPException(409, '该模型名称和版本已发布，不允许覆盖') from error
    except BaseException:
        shutil.rmtree(directory)
        raise
    return manifest


@router.get('/releases')
def releases():
    with store.connection() as db:
        return [{**json.loads(row['manifest']), 'withdrawn_at': row['withdrawn_at']}
                for row in db.execute('''SELECT r.manifest,w.withdrawn_at FROM edge_releases r
                    LEFT JOIN edge_release_withdrawals w ON w.release_id=r.id ORDER BY r.created_at DESC''')]


@router.post('/releases/{release_id}/withdraw')
def withdraw_release(release_id: str, request: Request):
    admin(request, 'VisionPublish')
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        release = release_row(db, release_id)
        if release['withdrawn_at']:
            return {'withdrawn_at': release['withdrawn_at']}
        direct = db.execute('SELECT 1 FROM edge_devices WHERE desired_release=? OR active_release=? LIMIT 1',
                            (release_id, release_id)).fetchone()
        planned = db.execute('''SELECT 1 FROM edge_plan_device_state s
            JOIN edge_plan_deployments d ON d.id IN (s.desired_id,s.active_id)
            JOIN edge_plans p ON p.id=d.plan_id WHERE p.release_id=? LIMIT 1''', (release_id,)).fetchone()
        if direct or planned:
            raise HTTPException(409, '该模型仍有工位分配或正在启用，请先取消分配或切换工位方案，再撤回。')
        stamp = store.now()
        db.execute('INSERT INTO edge_release_withdrawals VALUES(?,?,?)',
                   (release_id, stamp, request.state.user['username']))
    return {'withdrawn_at': stamp}


@router.delete('/releases/{release_id}')
def delete_release(release_id: str, request: Request):
    admin(request, 'VisionPublish')
    if len(release_id) != 32 or any(char not in '0123456789abcdef' for char in release_id):
        raise HTTPException(400, '模型版本编号无效')
    staged = within(Path('edge/releases') / release_id / 'model.onnx.deleting',
                    ('edge/releases',), must_exist=False)
    original = None
    committed = False
    try:
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            release = db.execute('SELECT * FROM edge_releases WHERE id=?', (release_id,)).fetchone()
            if release:
                device = db.execute('SELECT 1 FROM edge_devices WHERE desired_release=? OR active_release=? LIMIT 1',
                                    (release_id, release_id)).fetchone()
                if device:
                    raise HTTPException(409, '该模型仍有工位分配或正在启用，请先取消分配或切换工位模型。')
                if db.execute('SELECT 1 FROM edge_plans WHERE release_id=? LIMIT 1', (release_id,)).fetchone():
                    raise HTTPException(409, '该模型已关联视觉方案，请使用撤回保留方案历史。')
                if db.execute("""SELECT 1 FROM edge_samples
                    WHERE json_extract(metadata,'$.release_id')=? LIMIT 1""", (release_id,)).fetchone():
                    raise HTTPException(409, '该模型已关联现场样本，请使用撤回保留检测记录。')
                original = within(release['path'], ('edge/releases',), must_exist=False)
                if original.exists():
                    if staged.exists():
                        raise HTTPException(409, '存在未完成的模型文件清理，请稍后重试。')
                    original.rename(staged)
                db.execute('DELETE FROM edge_release_withdrawals WHERE release_id=?', (release_id,))
                db.execute('DELETE FROM edge_releases WHERE id=?', (release_id,))
        committed = True
    except OSError as error:
        raise HTTPException(409, '发布文件仍被占用，请停止下载或相关程序后重试。') from error
    finally:
        if not committed and original is not None and staged.exists() and not original.exists():
            staged.rename(original)
    try:
        staged.unlink(missing_ok=True)
    except OSError as error:
        raise HTTPException(409, '发布记录已删除，发布文件清理失败，请重试删除。') from error
    return {'deleted': True, 'id': release_id}


class Assignment(BaseModel):
    release_id: str | None = None


@router.post('/devices/{identity}/assignment')
def assign(identity: str, data: Assignment, request: Request):
    admin(request, 'VisionPublish')
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        device = device_row(db, identity)
        if data.release_id:
            manifest = json.loads(release_row(db, data.release_id, require_available=True)['manifest'])
            if (manifest['product'], manifest['station']) != (device['product'], device['station']):
                raise HTTPException(409, '模型的产品、工位与目标设备不一致')
        db.execute('UPDATE edge_devices SET desired_release=? WHERE id=?', (data.release_id, identity))
        # 人工分配/清空优先于此前尚未完成的训练下发。
        db.execute('DELETE FROM edge_model_delivery_requests WHERE device_id=?', (identity,))
    return {'ok': True}


@router.get('/device/sync')
def sync(request: Request):
    from routers.edge_plans import current_deployment
    identity = device_id(request)
    with store.connection() as db:
        device = db.execute('SELECT * FROM edge_devices WHERE id=?', (identity,)).fetchone()
        db.execute('UPDATE edge_devices SET last_seen=? WHERE id=?', (store.now(), identity))
        manifest = json.loads(release_row(db, device['desired_release'])['manifest']) if device['desired_release'] else None
        plan_deployment = current_deployment(db, identity)
        name = connection_id(device, db.execute('SELECT id,name FROM edge_devices').fetchall())
    return {'device_id': identity, 'connection_id': name, 'product': device['product'], 'station': device['station'],
            'release': manifest, 'plan_deployment': plan_deployment}


@router.get('/device/releases/{release_id}/model')
def download_release(release_id: str, request: Request):
    identity = device_id(request)
    with store.connection() as db:
        device = db.execute('SELECT * FROM edge_devices WHERE id=?', (identity,)).fetchone()
        if release_id not in (device['desired_release'], device['active_release']):
            raise HTTPException(403, '该模型未分配给此工位')
        row = release_row(db, release_id, require_available=True)
    return FileResponse(within(row['path'], ('edge/releases',)), filename='model.onnx')


class DeviceReport(BaseModel):
    release_id: str | None = None
    state: Literal['downloaded', 'validated', 'active', 'failed', 'inactive']
    message: str = Field(default='', max_length=1000)


class SessionState(BaseModel):
    active_release: str | None = None
    active_plan_deployment: str | None = None


@router.post('/device/session')
def session_state(data: SessionState, request: Request):
    from routers.edge_plans import confirm_active
    identity = device_id(request)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        device = db.execute('SELECT * FROM edge_devices WHERE id=?', (identity,)).fetchone()
        if data.active_release:
            manifest = json.loads(release_row(db, data.active_release)['manifest'])
            if (manifest['product'], manifest['station']) != (device['product'], device['station']):
                raise HTTPException(409, '实际激活版本不适用于此设备')
        db.execute('UPDATE edge_devices SET active_release=?,last_seen=? WHERE id=?', (data.active_release, store.now(), identity))
        if 'active_plan_deployment' in data.model_fields_set:
            confirm_active(db, identity, data.active_plan_deployment, data.active_release)
    return {'ok': True}


@router.post('/device/report')
def report(data: DeviceReport, request: Request):
    identity = device_id(request)
    with store.connection() as db:
        device = db.execute('SELECT * FROM edge_devices WHERE id=?', (identity,)).fetchone()
        if data.release_id and data.release_id not in (device['desired_release'], device['active_release']):
            raise HTTPException(409, '分配版本已变化，请重新同步')
        if data.state == 'active' and not data.release_id:
            raise HTTPException(422, '启用状态必须携带模型版本')
        db.execute('UPDATE edge_devices SET report=?,last_seen=? WHERE id=?', (encode(data.model_dump()), store.now(), identity))
        if data.state in ('active', 'inactive'):
            db.execute('UPDATE edge_devices SET active_release=? WHERE id=?', (data.release_id if data.state == 'active' else None, identity))
    return {'ok': True}


class Prediction(BaseModel):
    class_id: int = Field(ge=0)
    label: str = Field(min_length=1, max_length=100)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    x: float = Field(ge=0, allow_inf_nan=False)
    y: float = Field(ge=0, allow_inf_nan=False)
    width: float = Field(gt=0, allow_inf_nan=False)
    height: float = Field(gt=0, allow_inf_nan=False)


class SampleMetadata(BaseModel):
    record_id: str = Field(pattern=r'^[a-fA-F0-9]{32}$')
    product: str = Field(min_length=1, max_length=100)
    station: str = Field(min_length=1, max_length=100)
    product_code: str = Field(default='', max_length=200)
    captured_at: str = Field(max_length=100)
    verdict: Literal['OK', 'NG', 'ERROR', 'VALID']
    message: str = Field(default='', max_length=2000)
    reason: str = Field(default='policy', max_length=100)
    model_hash: str = Field(default='', max_length=64)
    release_id: str = Field(default='', max_length=64)
    plan_id: str | None = Field(default=None, max_length=64)
    plan_version: str | None = Field(default=None, max_length=50)
    plan_deployment_id: str | None = Field(default=None, max_length=64)
    recipe_id: str = Field(max_length=64)
    recipe_version: int = Field(ge=0)
    recipe_hash: str = Field(max_length=64)
    calibration_version: str = Field(default='', max_length=100)
    width: int = Field(ge=1, le=20000)
    height: int = Field(ge=1, le=20000)
    coordinate_space: Literal['original-pixels']
    predictions: list[Prediction] = Field(default_factory=list, max_length=5000)
    model_labels: list[str] = Field(default_factory=list, max_length=1000)
    recipe: dict


@router.post('/device/samples')
def ingest(request: Request, metadata: str = Form(...), image: UploadFile = File(...)):
    identity = device_id(request)
    try:
        data = SampleMetadata.model_validate_json(metadata)
    except ValidationError as error:
        raise HTTPException(422, str(error)) from error
    with store.connection() as db:
        device = db.execute('SELECT product,station FROM edge_devices WHERE id=?', (identity,)).fetchone()
        if (data.product, data.station) != (device['product'], device['station']):
            raise HTTPException(409, '样本产品或工位与设备绑定不一致')
    # Bounded by middleware and stream limit; decode independently of supplied extension.
    buffer = io.BytesIO()
    FileManager.copy_upload(image.file, buffer)
    contents = buffer.getvalue()
    digest = hashlib.sha256(contents).hexdigest()
    try:
        with Image.open(io.BytesIO(contents)) as decoded:
            if decoded.format not in ('PNG', 'JPEG') or decoded.size != (data.width, data.height):
                raise ValueError('格式或图像尺寸不一致')
            decoded.verify()
    except Exception as error:
        raise HTTPException(422, '图片无效或与记录尺寸不一致') from error
    for box in data.predictions:
        if box.x + box.width > data.width + .01 or box.y + box.height > data.height + .01:
            raise HTTPException(422, '预测框超出原图范围')
        if data.model_labels and (box.class_id >= len(data.model_labels) or data.model_labels[box.class_id] != box.label):
            raise HTTPException(422, '预测类别与模型标签顺序不一致')
    payload = encode(data.model_dump(exclude_none=True))
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM edge_samples WHERE device_id=? AND record_id=?', (identity, data.record_id)).fetchone()
        if previous:
            if previous['sha256'] != digest or previous['metadata'] != payload:
                raise HTTPException(409, '相同检测编号对应了不同图片或记录')
            return {'id': previous['id'], 'sha256': digest, 'accepted': True, 'duplicate': True}
        sample_id = uuid.uuid4().hex
        directory = Path('edge/samples') / sample_id
        directory.mkdir(parents=True)
        target = directory / 'original'
        target.write_bytes(contents)
        try:
            db.execute('INSERT INTO edge_samples(id,device_id,record_id,sha256,path,metadata,created_at) VALUES(?,?,?,?,?,?,?)',
                       (sample_id, identity, data.record_id, digest, str(target.resolve()), payload, store.now()))
        except BaseException:
            shutil.rmtree(directory)
            raise
    return {'id': sample_id, 'sha256': digest, 'accepted': True, 'duplicate': False}


def sample_dict(row):
    result = dict(row)
    result.pop('path', None)
    for key in ('metadata', 'labels', 'classes'):
        result[key] = json.loads(result[key])
    return result


@router.get('/samples')
def samples(status: str = '', limit: int = 100):
    with store.connection() as db:
        return [sample_dict(row) for row in db.execute('SELECT * FROM edge_samples WHERE (?="" OR status=?) ORDER BY created_at DESC LIMIT ?', (status, status, min(max(limit, 1), 500)))]


@router.get('/samples/{sample_id}/image')
def sample_image(sample_id: str):
    with store.connection() as db:
        row = row_or_404(db.execute('SELECT path FROM edge_samples WHERE id=?', (sample_id,)).fetchone())
    path = within(row['path'], ('edge/samples',))
    with path.open('rb') as stream:
        media_type = 'image/png' if stream.read(8) == b'\x89PNG\r\n\x1a\n' else 'image/jpeg'
    return FileResponse(path, media_type=media_type, headers={'Cache-Control': 'private, no-store'})


@router.get('/samples/{sample_id}')
def sample_detail(sample_id: str):
    with store.connection() as db:
        return sample_dict(row_or_404(db.execute('SELECT * FROM edge_samples WHERE id=?', (sample_id,)).fetchone()))


class AnnotationBox(BaseModel):
    class_id: int = Field(ge=0)
    x: float = Field(ge=0, allow_inf_nan=False)
    y: float = Field(ge=0, allow_inf_nan=False)
    width: float = Field(gt=0, allow_inf_nan=False)
    height: float = Field(gt=0, allow_inf_nan=False)


class AnnotationInput(BaseModel):
    revision: int = Field(ge=0)
    classes: list[str] = Field(min_length=1, max_length=1000)
    boxes: list[AnnotationBox] = Field(max_length=5000)
    reason: Literal['correct', 'missed', 'false-positive', 'wrong-class', 'wrong-box', 'image-quality', 'recipe', 'uncertain']
    submit: bool = True


@router.put('/samples/{sample_id}/annotation')
def save_annotation(sample_id: str, data: AnnotationInput, request: Request):
    if any(not name.strip() or len(name) > 100 for name in data.classes) or len(set(data.classes)) != len(data.classes):
        raise HTTPException(422, '类别名称不能为空或重复')
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = row_or_404(db.execute('SELECT * FROM edge_samples WHERE id=?', (sample_id,)).fetchone())
        if row['revision'] != data.revision:
            raise HTTPException(409, '标注已被其他人修改，请刷新')
        meta = json.loads(row['metadata'])
        for box in data.boxes:
            if box.class_id >= len(data.classes) or box.x + box.width > meta['width'] + .01 or box.y + box.height > meta['height'] + .01:
                raise HTTPException(422, '标注类别或边框超出范围')
        revision = data.revision + 1
        state = 'submitted' if data.submit else 'draft'
        editor = request.state.user['username']
        snapshot = {**data.model_dump(), 'revision': revision, 'editor': editor, 'status': state}
        if request.state.user.get('user_id') is not None:
            snapshot['editor_id'] = request.state.user['user_id']
        db.execute('INSERT INTO edge_annotations VALUES(?,?,?,?)', (sample_id, revision, encode(snapshot), store.now()))
        db.execute('UPDATE edge_samples SET labels=?,classes=?,reason=?,editor=?,revision=?,status=?,reviewer=NULL,review_note="" WHERE id=?',
                   (encode([box.model_dump() for box in data.boxes]), encode(data.classes), data.reason, editor, revision, state, sample_id))
    return {'revision': revision, 'status': state}


class ReviewInput(BaseModel):
    revision: int
    approve: bool
    note: str = Field(default='', max_length=2000)


@router.post('/samples/{sample_id}/review')
def review(sample_id: str, data: ReviewInput, request: Request):
    admin(request, 'VisionReview')
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = row_or_404(db.execute('SELECT * FROM edge_samples WHERE id=?', (sample_id,)).fetchone())
        if row['revision'] != data.revision or row['status'] != 'submitted':
            raise HTTPException(409, '标注版本或状态已变化')
        snapshot = json.loads(db.execute('SELECT snapshot FROM edge_annotations WHERE sample_id=? AND revision=?', (sample_id, data.revision)).fetchone()[0])
        user = request.state.user
        same_id = snapshot.get('editor_id') is not None and str(snapshot['editor_id']) in {str(user.get('user_id')), str(user.get('legacy_user_id'))}
        same_name = (row['editor'] or '').casefold() == user['username'].casefold()
        if same_id or same_name:
            raise HTTPException(409, '请由另一位管理员复核，不能审核自己的标注')
        if data.approve and row['reason'] in ('image-quality', 'recipe', 'uncertain'):
            raise HTTPException(409, '该问题应先现场排查，暂不能作为训练标签通过')
        state = 'approved' if data.approve else 'rejected'
        db.execute('UPDATE edge_samples SET status=?,reviewer=?,review_note=? WHERE id=?', (state, request.state.user['username'], data.note, sample_id))
        snapshot.update(status=state, reviewer=request.state.user['username'], review_note=data.note)
        db.execute('UPDATE edge_annotations SET snapshot=? WHERE sample_id=? AND revision=?', (encode(snapshot), sample_id, data.revision))
    return {'status': state}


@router.get('/samples/{sample_id}/revisions')
def annotation_history(sample_id: str):
    with store.connection() as db:
        return [json.loads(row[0]) for row in db.execute('SELECT snapshot FROM edge_annotations WHERE sample_id=? ORDER BY revision', (sample_id,))]


class DatasetInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    sample_ids: list[str] = Field(min_length=2, max_length=10000)


@router.post('/datasets', status_code=201)
def freeze_dataset(data: DatasetInput, request: Request):
    """Freeze approved revisions; deterministic workpiece/duplicate-safe train/val split."""
    admin(request, 'VisionReview')
    import yaml
    identity = uuid.uuid4().hex
    destination = Path('datasets') / identity
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        rows = [row_or_404(db.execute('SELECT * FROM edge_samples WHERE id=?', (key,)).fetchone()) for key in dict.fromkeys(data.sample_ids)]
        if any(row['status'] != 'approved' for row in rows):
            raise HTTPException(409, '只允许使用审核通过的样本')
        classes = json.loads(rows[0]['classes'])
        if any(json.loads(row['classes']) != classes for row in rows):
            raise HTTPException(409, '样本标签及顺序不一致，请统一标签版本')
        # Union by workpiece OR exact image content, so neither can leak across splits.
        groups, keys = [], {}
        for index, row in enumerate(rows):
            meta = json.loads(row['metadata'])
            group_keys = [('image', row['sha256'])]
            group_keys.append(('piece', meta['product'], meta['product_code']) if meta['product_code'] else ('session', row['device_id'], meta['captured_at'][:10]))
            linked = {keys[key] for key in group_keys if key in keys}
            group = min(linked) if linked else index
            for old in linked:
                if old != group:
                    for key, value in list(keys.items()):
                        if value == old:
                            keys[key] = group
                    for entry in groups:
                        if entry[1] == old:
                            entry[1] = group
            groups.append([row, group])
            for key in group_keys:
                keys[key] = group
        unique = sorted({group for _, group in groups}, key=lambda n: hashlib.sha256(rows[n]['id'].encode()).hexdigest())
        if len(unique) < 2:
            raise HTTPException(409, '至少需要两个独立产品/拍摄日分组，不能拆分同件产品或相同图片')
        validation = set(unique[:max(1, len(unique) // 5)])
        provenance = []
        try:
            for row, group in groups:
                split = 'val' if group in validation else 'train'
                for kind in ('images', 'labels'):
                    (destination / split / kind).mkdir(parents=True, exist_ok=True)
                with Image.open(row['path']) as original:
                    original.convert('RGB').save(destination / split / 'images' / f"{row['id']}.png")
                meta = json.loads(row['metadata'])
                lines = []
                for box in json.loads(row['labels']):
                    lines.append(f"{box['class_id']} {(box['x']+box['width']/2)/meta['width']:.8f} {(box['y']+box['height']/2)/meta['height']:.8f} {box['width']/meta['width']:.8f} {box['height']/meta['height']:.8f}")
                (destination / split / 'labels' / f"{row['id']}.txt").write_text('\n'.join(lines), encoding='utf-8')
                provenance.append({'sample_id': row['id'], 'revision': row['revision'], 'sha256': row['sha256'], 'split': split})
            config = {'path': str(destination.resolve()), 'train': 'train/images', 'val': 'val/images', 'names': classes, 'nc': len(classes)}
            (destination / 'dataset.yaml').write_text(yaml.safe_dump(config, allow_unicode=True), encoding='utf-8')
            manifest = {'id': identity, 'name': data.name, 'created_at': store.now(), 'classes': classes, 'samples': provenance, 'source': 'reviewed-field-samples'}
            (destination / 'field-manifest.json').write_text(encode(manifest), encoding='utf-8')
            db.execute('INSERT INTO resources VALUES(?,?,?)', (f'field-dataset:{identity}', 'field_dataset', encode(manifest)))
            db.execute('INSERT INTO resources VALUES(?,?,?)', (f'dataset:{identity}', 'dataset', encode({
                'id': identity, 'name': data.name, 'created_at': manifest['created_at'], 'path': str(destination),
                'status': 'ready', 'image_count': len(rows), 'label_count': len(rows),
                'size': sum(p.stat().st_size for p in destination.rglob('*') if p.is_file())})))
        except BaseException:
            shutil.rmtree(destination, ignore_errors=True)
            raise
    return {'dataset_id': identity, 'dataset_path': str(destination), 'manifest': manifest}
