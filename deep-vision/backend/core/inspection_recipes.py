"""网页检测配方复用 edge_plans 存储，采用独立合同，避免旧上位机误执行裁剪配方。"""
import json
import shutil
import uuid
from typing import Literal
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import Field
from core import store
from core.paths import within
from core.visual_contracts import Contract, DebugSettings, InferenceCrop, DebugRegion
from core.visual_workspace import frame_asset, owner_key, preview_asset
from core.visual_engine import model_descriptor, loaded_model, validate_crops, validate_inspection_rules
from routers.edge import admin
from core.board_profiles import BoardProfile, confirm_board
from core.relative_geometry import normalized, recipe_settings
from core.workbench_review import ReviewTarget

router = APIRouter(prefix='/visual-debug/recipes', tags=['inspection-recipes'])
CONTRACT = 'web-inspection-recipe-v2'


class RecipeSave(Contract):
    name: str = Field(min_length=1, max_length=100)
    product: str = Field(default='', max_length=100)
    station: str = Field(default='', max_length=100)
    version: str = Field(min_length=1, max_length=50, pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
    note: str = Field(default='', max_length=1000)
    settings: DebugSettings
    reference_frame_id: str = Field(default='', max_length=100)
    revision: int = Field(default=0, ge=0)
    base_id: str = Field(default='', max_length=100)
    board: BoardProfile = Field(default_factory=BoardProfile)
    copy_for_board: bool = False


class RecipeRun(Contract):
    recipe_id: str = Field(min_length=1, max_length=100)
    inspection_mode: Literal['whole_board', 'local_group'] = 'whole_board'
    local_group_name: str = Field(default='', max_length=80)
    local_group_preset: str = Field(default='', max_length=80)
    expected_revision: int | None = Field(default=None, ge=1)
    ai_review: ReviewTarget | None = None
    label_size: str = 'large'
    # 手机用户明确确认后，单次覆盖坐标；不修改已发布配方。
    crops: list[InferenceCrop] | None = Field(default=None, max_length=16)
    regions: list[DebugRegion] | None = Field(default=None, max_length=128)
    image_width: int = Field(default=0, ge=0, le=20000)
    image_height: int = Field(default=0, ge=0, le=20000)
    manual_alignment: bool = False
    board_confirmation: BoardProfile | None = None


def recipe_row(db, identity):
    row = db.execute('SELECT * FROM edge_plans WHERE id=?', (identity,)).fetchone()
    if not row or json.loads(row['spec']).get('contract') != CONTRACT:
        raise HTTPException(404, '检测配方不存在')
    return row


def public_recipe(row):
    spec = json.loads(row['spec'])
    return {k: row[k] for k in ('id', 'name', 'product', 'station', 'version', 'state', 'note', 'created_at')} | {
        'settings': recipe_settings(spec).model_dump(), 'revision': spec['revision'], 'model': spec['model'],
        'has_reference': bool(spec.get('reference_path')), 'contract': CONTRACT,
        'board': spec.get('board', BoardProfile().model_dump())}


@router.get('')
def list_recipes():
    with store.connection() as db:
        return [public_recipe(row) for row in db.execute('SELECT * FROM edge_plans ORDER BY created_at DESC')
                if json.loads(row['spec']).get('contract') == CONTRACT]


@router.get('/{identity}/reference')
def reference_image(identity: str):
    with store.connection() as db:
        spec = json.loads(recipe_row(db, identity)['spec'])
    if not spec.get('reference_path'):
        raise HTTPException(404, '配方尚未上传参考图片')
    return FileResponse(preview_asset(within(spec['reference_path'], ('edge/recipes',))), media_type='image/jpeg',
                        headers={'Cache-Control': 'private, no-store'})


def reference_path(identity):
    if not identity:
        raise HTTPException(422,'请先保存含定位基准的配方，再试跑自动对齐')
    with store.connection() as db:
        row = recipe_row(db,identity)
    if row['state']=='stopped':
        raise HTTPException(409,'定位配方已停用')
    return within(json.loads(row['spec'])['reference_path'],('edge/recipes',))


def validate_recipe(data, settings, descriptor):
    if not data.name.strip() or settings.use_location:
        raise HTTPException(422, '请填写配方名称；网页配方暂不支持自动定位对齐')
    if settings.image_width < 1 or settings.image_height < 1:
        raise HTTPException(422, '请上传参考图片并设置配方图像尺寸')
    labels = loaded_model(descriptor).labels
    validate_inspection_rules(settings, labels)
    from core.label_ocr import status as ocr_status
    ocr = ocr_status() if settings.text_verification.enabled else None
    if ocr and not ocr['ready']:
        raise HTTPException(422,'本地 OCR 模型未准备好，请先安装并运行准备脚本')
    if any(r.x+r.width > settings.image_width or r.y+r.height > settings.image_height for r in settings.regions):
        raise HTTPException(422, '判定区域超出参考图')
    validate_crops(settings, settings.image_width, settings.image_height)
    return ocr


def save_recipe(data, request, identity=None):
    admin(request, 'VisionAdmin')
    settings = data.settings
    if 'geometry_mode' not in settings.model_fields_set:
        settings = settings.model_copy(update={'geometry_mode':'relative'})
    descriptor = model_descriptor(settings.model_ref)
    ocr = validate_recipe(data, settings, descriptor)
    source = frame_asset(owner_key(request), data.reference_frame_id) if data.reference_frame_id else None
    if data.copy_for_board and (identity or not data.base_id or not data.board.code or not source):
        raise HTTPException(422, '复制其他板型须填写新板型信息并上传其参考图片')
    if source and (source['width'], source['height']) != (settings.image_width, settings.image_height):
        raise HTTPException(422, '参考图片尺寸与配方尺寸不一致')
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        old = recipe_row(db, identity) if identity else None
        base = old or (recipe_row(db, data.base_id) if data.base_id else None)
        previous = json.loads(base['spec']) if base else {}
        if previous and data.board.model_dump() != previous.get('board', BoardProfile().model_dump()) and not source:
            raise HTTPException(422, '更换板型、装配版本或工序时，请上传对应实物的参考图片并重新核对区域')
        if old and (old['state'] != 'draft' or previous['revision'] != data.revision):
            raise HTTPException(409, '配方已发布或被其他人修改，请刷新后另存为新版本')
        identity = identity or uuid.uuid4().hex
        if db.execute('SELECT 1 FROM edge_plans WHERE name=? AND product=? AND station=? AND version=? AND id<>?',
                      (data.name.strip(), data.product, data.station, data.version, identity)).fetchone():
            raise HTTPException(409, '相同产品、工位和配方的版本已存在，请修改版本号')
        reference = previous.get('reference_path', '')
        if source:
            directory = Path('edge/recipes') / identity
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / (uuid.uuid4().hex + '.png')
            shutil.copyfile(source['path'], target)
            shutil.copyfile(preview_asset(source['path']), target.with_suffix('.preview.jpg'))
            reference = str(target.resolve())
        if not reference:
            raise HTTPException(422, '请先上传参考图片')
        if not source and previous and (previous['settings']['image_width'], previous['settings']['image_height']) != (settings.image_width, settings.image_height):
            raise HTTPException(422, '更改基准尺寸时必须重新上传参考图片')
        spec = {'contract': CONTRACT, 'settings': settings.model_copy(update={'plan_id':identity}).model_dump(), 'model': {
            k: descriptor[k] for k in ('ref', 'name', 'sha256', 'format')}, 'reference_path': reference,
            'revision': previous.get('revision', 0) + 1, 'base_id': data.base_id,'ocr':ocr,
            'board': data.board.model_dump()}
        if settings.geometry_mode == 'relative':
            spec['relative_geometry'] = normalized(settings)
        if old:
            db.execute('UPDATE edge_plans SET name=?,product=?,station=?,version=?,spec=?,note=? WHERE id=?',
                       (data.name.strip(), data.product, data.station, data.version, json.dumps(spec), data.note, identity))
        else:
            db.execute('INSERT INTO edge_plans(id,name,product,station,spec,state,version,draft_by,created_at,note) VALUES(?,?,?,?,?,\'draft\',?,?,?,?)',
                       (identity, data.name.strip(), data.product, data.station, json.dumps(spec), data.version,
                        request.state.user['username'], store.now(), data.note))
        return public_recipe(recipe_row(db, identity))


@router.post('', status_code=201)
def create_recipe(data: RecipeSave, request: Request):
    return save_recipe(data, request)


@router.put('/{identity}')
def update_recipe(identity: str, data: RecipeSave, request: Request):
    return save_recipe(data, request, identity)


@router.post('/{identity}/publish')
def publish_recipe(identity: str, request: Request):
    admin(request, 'VisionPublish')
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = recipe_row(db, identity)
        spec = json.loads(row['spec'])
        descriptor = model_descriptor(spec['settings']['model_ref'])
        if row['state'] != 'draft' or descriptor['format'] != 'onnx':
            raise HTTPException(409, '仅可发布绑定 ONNX 的草稿配方')
        if descriptor['sha256'] != spec['model']['sha256']:
            raise HTTPException(409, '模型文件已变化，请重新确认模型并保存草稿')
        if spec['settings'].get('text_verification',{}).get('enabled'):
            from core.label_ocr import status as ocr_status, engine as ocr_engine
            if ocr_status().get('sha256') != (spec.get('ocr') or {}).get('sha256'):
                raise HTTPException(409,'OCR 模型版本已变化，请重新保存并审核')
            try: ocr_engine()
            except Exception as error: raise HTTPException(409,'本地 OCR 模型校验失败，不能发布') from error
        db.execute("UPDATE edge_plans SET state='published',published_at=?,published_by=? WHERE id=?",
                   (store.now(), request.state.user['username'], identity))
        return public_recipe(recipe_row(db, identity))


@router.post('/{identity}/stop')
def stop_recipe(identity: str, request: Request):
    admin(request, 'VisionPublish')
    with store.connection() as db:
        recipe_row(db, identity)
        db.execute("UPDATE edge_plans SET state='stopped' WHERE id=?", (identity,))
        return public_recipe(recipe_row(db, identity))


def resolve_run(data: RecipeRun, request):
    with store.connection() as db:
        row = recipe_row(db, data.recipe_id)
    if row['state'] == 'stopped':
        raise HTTPException(409, '配方已停用，请重新选择')
    if row['state'] != 'published':
        admin(request, 'VisionAdmin')
    spec = json.loads(row['spec'])
    if data.expected_revision is not None and data.expected_revision != spec.get('revision'):
        raise HTTPException(409, '配方已更新，请重新选择配方后启动连续识别')
    board_verification = confirm_board(spec.get('board'), data.board_confirmation)
    settings = recipe_settings(spec)
    if settings.text_verification.enabled:
        from core.label_ocr import status as ocr_status
        current = ocr_status()
        if not current['ready'] or current.get('sha256') != (spec.get('ocr') or {}).get('sha256'):
            raise HTTPException(409,'配方绑定的 OCR 模型版本已变化或不可用，请重新审核配方')
    descriptor = model_descriptor(settings.model_ref)
    if descriptor['sha256'] != spec['model']['sha256']:
        raise HTTPException(409, '配方绑定的模型文件已变化，请重新审核配方')
    if data.inspection_mode == 'local_group':
        if data.local_group_name and data.local_group_preset:
            raise HTTPException(422, '请选择自动匹配候选或固定检测组中的一种')
        if data.crops is not None or data.regions is not None or data.manual_alignment:
            raise HTTPException(422, '局部组检测直接识别当前照片，不能同时提交整板裁剪或手动定位参数')
        return settings.model_copy(update={'label_size':data.label_size,'plan_id':data.recipe_id}), descriptor, {
            **{k:row[k] for k in ('id','name','version')}, 'board':spec.get('board',{}), 'revision':spec['revision'],
            'board_verification':board_verification}, None
    if data.local_group_name or data.local_group_preset:
        raise HTTPException(422, '整板检测不接受局部组选择')
    changes = {'label_size': data.label_size,'plan_id':data.recipe_id}
    if data.manual_alignment and (not settings.alignment.enabled or data.crops is None):
        raise HTTPException(422,'手动定位需要已启用自动对齐的配方及完整确认区域')
    if settings.alignment.enabled and data.crops is not None and not data.manual_alignment:
        raise HTTPException(422,'自动对齐不得直接覆盖参考坐标；手动确认时须明确选择人工定位')
    if data.crops is not None:
        # 本次人工确认已是当前照片像素，禁止在尺寸填错时再次比例换算以掩盖错误。
        changes.update(crops=data.crops, image_width=data.image_width, image_height=data.image_height, geometry_mode='pixel')
        if settings.regions and data.regions is None:
            raise HTTPException(422, '调整裁剪坐标时须同时确认判定区域')
        original_rules = sorted((r.name,r.label,r.expected_count,r.crop_name,r.expected_text) for r in settings.regions)
        current_rules = sorted((r.name,r.label,r.expected_count,r.crop_name,r.expected_text) for r in (data.regions or []))
        if original_rules != current_rules:
            raise HTTPException(422, '本次照片只能调整判定区域坐标，不能改变已绑定的类别、数量或删除规则')
        changes['regions'] = data.regions or []
        original_sequences = {c.name: c.sequence.model_dump() for c in settings.crops if c.sequence}
        current_sequences = {c.name: c.sequence.model_dump() for c in data.crops if c.sequence}
        if original_sequences != current_sequences:
            raise HTTPException(422, '本次照片只能调整坐标，不能修改必需目标、顺序或排序方向')
        original_groups = {(c.name,c.expected_total) for c in settings.crops if c.expected_total is not None}
        current_groups = {(c.name,c.expected_total) for c in data.crops if c.expected_total is not None}
        if original_groups != current_groups:
            raise HTTPException(422,'本次照片不能修改端子组名称或整组预期数量')
    if data.manual_alignment:
        changes['alignment'] = settings.alignment.model_copy(update={'enabled':False}).model_dump()
    settings = DebugSettings.model_validate(settings.model_dump() | changes)
    review_reference = spec.get('reference_path') if data.ai_review else None
    return settings, descriptor, {**{k: row[k] for k in ('id', 'name', 'version')},
                                  'board': spec.get('board', {}), 'revision': spec['revision'],
                                  'board_verification': board_verification}, review_reference
