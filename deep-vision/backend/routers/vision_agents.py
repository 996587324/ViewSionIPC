"""两个视觉 Agent 的独立接口：模型配置、标准样本、候选审核和训练报告。"""
import json
import uuid
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request, Body
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator

from core import store
from core.identity import require
from core.vision_agents import provider_config, provider_identity, encode_images, CONFIG_KEY, validate_boxes
from core.agent_protocols import urls, list_models as discover_models, generate
from routers.annotation_workspace import owner_key, empty_workspace, DraftAnnotation

router = APIRouter(prefix='/agents', tags=['vision-agents'])


class Provider(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = False
    protocol: Literal['openai_chat', 'openai_responses', 'anthropic', 'ollama'] = 'openai_chat'
    endpoint: str = Field(default='', max_length=500)
    api_key: str | None = Field(default=None, max_length=1000)
    clear_api_key: bool = False
    annotation_model: str = Field(default='', max_length=150)
    report_model: str = Field(default='', max_length=150)
    review_model: str | None = Field(default=None, max_length=150)

    @field_validator('api_key')
    @classmethod
    def valid_key(cls, value):
        if value and any(c in value for c in ('\r','\n')):
            raise ValueError('密钥不能包含换行符')
        return value

    @field_validator('endpoint')
    @classmethod
    def valid_endpoint(cls, value):
        if value:
            url = urlparse(value)
            if url.scheme not in ('http','https') or not url.hostname or url.username or url.password or url.query or url.fragment:
                raise ValueError('请填写 HTTP(S) 服务地址，不含用户名、密钥、查询参数或片段')
        return value


@router.get('/provider')
def get_provider(request: Request):
    require(request.state.user, 'VisionAdmin')
    return provider_config(public=True)


@router.get('/capabilities')
def capabilities():
    config = provider_config()
    return {key: config.get(key) for key in ('enabled', 'endpoint', 'protocol', 'annotation_model', 'report_model', 'review_model')}


def effective_provider(data):
    """草稿可测试而不覆盖配置；更换发送目标不得默默沿用旧密钥。"""
    old = provider_config()
    value = {**old, **data.model_dump(exclude={'api_key', 'clear_api_key'}, exclude_unset=True)}
    if data.clear_api_key:
        value['api_key'] = ''
    elif data.api_key is not None:
        value['api_key'] = data.api_key
    elif old.get('api_key') and value.get('endpoint'):
        if (urls(value)['models_url'] != urls(old)['models_url'] or value['protocol'] != old['protocol']):
            raise HTTPException(422, '地址或协议已变化，请重新填写此服务的密钥，或明确清除原密钥')
    if value.get('endpoint'):
        urls(value)
    return value


@router.post('/provider/models')
def provider_models(data: Provider, request: Request):
    require(request.state.user, 'VisionAdmin')
    try:
        return discover_models(effective_provider(data))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


class ProviderTest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider: Provider | None = None
    agent: Literal['annotation', 'report', 'review'] | None = None


@router.post('/provider/test')
def test_provider(request: Request, data: ProviderTest = Body(default_factory=ProviderTest)):
    require(request.state.user, 'VisionAdmin')
    try:
        config = effective_provider(data.provider) if data.provider else provider_config()
        agent = data.agent or next((name for name in ('report', 'annotation', 'review')
                                    if config.get(f'{name}_model')), 'annotation')
        model = config.get(f'{agent}_model')
        if not model:
            raise ValueError('请先选择要测试的模型')
        if agent in ('annotation', 'review'):
            import tempfile
            import secrets
            from pathlib import Path
            from PIL import Image, ImageDraw, ImageFont
            token = str(secrets.randbelow(900000) + 100000)
            # 只发送合成数字图片，测试模型确实读取了像素，不使用业务图片。
            with tempfile.TemporaryDirectory() as directory:
                image = Image.new('RGB', (300, 100), 'white')
                ImageDraw.Draw(image).text((28, 20), token, fill='black', font=ImageFont.load_default(size=48))
                path = Path(directory) / 'test.jpg'
                image.save(path)
                result = generate(config, model, '读取图片中的六位数字，只输出数字，不要解释。', encode_images([path]), max_tokens=1024)
            import re
            if re.findall(r'(?<![0-9])[0-9]{6}(?![0-9])', result) != [token]:
                raise ValueError('图片读取测试未通过：模型未正确读出合成图片中的数字。请检查模型是否支持视觉，以及当前协议的图片输入')
            message = '视觉模型测试通过：已正确读取合成图片（未发送业务图片）。实际业务精度需用样本验证。'
        else:
            generate(config, model, '这是连接测试，请只回复：连接正常。', max_tokens=1024)
            message = '文本模型连接正常（未发送业务图片）'
        return {'message': message, 'agent': agent, 'model': model, **urls(config)}
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.put('/provider')
def save_provider(data: Provider, request: Request):
    require(request.state.user, 'VisionAdmin')
    try:
        value = effective_provider(data)
        if value.get('enabled') and (not value.get('endpoint') or not any(
                value.get(f'{agent}_model') for agent in ('annotation', 'report', 'review'))):
            raise ValueError('启用模型服务需要服务地址及至少一个模型')
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    store.save_resource(CONFIG_KEY, 'vision_agent_provider', value)
    return provider_config(public=True)


class Standard(BaseModel):
    asset_id: str
    name: str = Field(min_length=1, max_length=100)
    instructions: str = Field(min_length=1, max_length=3000)


def resources(kind):
    with store.connection() as db:
        return [json.loads(row[0]) for row in db.execute('SELECT metadata FROM resources WHERE kind=? ORDER BY rowid DESC', (kind,))]


@router.get('/standards')
def list_standards(request: Request):
    owner = owner_key(request)
    from core.annotation_detail import standard_diagnostics
    return [{**value, 'diagnostics': standard_diagnostics(value)} for value in resources('annotation_standard') if value['owner_key'] == owner]


@router.post('/standards')
def create_standard(data: Standard, request: Request):
    require(request.state.user, 'VisionAnnotate')
    owner = owner_key(request)
    workspace = store.get_resource('annotation-workspace:' + owner) or empty_workspace()
    image = next((image for image in workspace['images'] if image['asset_id'] == data.asset_id), None)
    if not image or not image['annotations']:
        raise HTTPException(422, '请先保存一张已完成人工标注的工作区图片')
    try:
        annotations = validate_boxes(image['annotations'], workspace['classes'])
    except ValueError as error:
        raise HTTPException(422, str(error))
    value = {'id': str(uuid.uuid4()), 'owner_key': owner, 'name': data.name, 'instructions': data.instructions,
             'asset_id': data.asset_id, 'classes': workspace['classes'],
             'annotations': annotations, 'created_at': store.now()}
    from core.annotation_detail import standard_diagnostics
    value['diagnostics'] = standard_diagnostics(value)
    store.save_resource('annotation-standard:' + value['id'], 'annotation_standard', value)
    return value


class StandardGroup(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r'\S')
    standard_ids: list[str] = Field(min_length=1, max_length=8)


def owned_standard(owner, standard_id):
    standard = store.get_resource('annotation-standard:' + standard_id)
    if not standard or standard['owner_key'] != owner:
        raise HTTPException(404, '标准样本不存在')
    return standard


def owned_group(owner, group_id):
    group = store.get_resource('annotation-standard-group:' + group_id)
    if not group or group['owner_key'] != owner:
        raise HTTPException(404, '样本组不存在')
    return group


@router.get('/standard-groups')
def list_standard_groups(request: Request):
    owner = owner_key(request)
    return [group for group in resources('annotation_standard_group') if group['owner_key'] == owner]


def save_standard_group(data, request, group_id=None):
    from core.annotation_detail import standard_diagnostics

    require(request.state.user, 'VisionAnnotate')
    owner = owner_key(request)
    if group_id:
        owned_group(owner, group_id)
    ids = list(dict.fromkeys(data.standard_ids))
    standards = [owned_standard(owner, identity) for identity in ids]
    classes = standards[0]['classes']
    workspace = store.get_resource('annotation-workspace:' + owner) or empty_workspace()
    if classes != workspace['classes'] or any(sample['classes'] != classes for sample in standards):
        raise HTTPException(409, '样本的类别表与当前工作区不一致，请按当前类别重新保存对应标准')
    value = {
        'id': group_id or str(uuid.uuid4()), 'owner_key': owner, 'name': data.name.strip(),
        'standard_ids': ids, 'diagnostics': standard_diagnostics(*standards), 'updated_at': store.now(),
    }
    store.save_resource('annotation-standard-group:' + value['id'], 'annotation_standard_group', value)
    return value


@router.post('/standard-groups')
def create_standard_group(data: StandardGroup, request: Request):
    return save_standard_group(data, request)


@router.put('/standard-groups/{group_id}')
def update_standard_group(group_id: str, data: StandardGroup, request: Request):
    return save_standard_group(data, request, group_id)


class AnnotationAssignment(BaseModel):
    standard_id: str = ''
    group_id: str = ''
    asset_ids: list[str] = Field(min_length=1, max_length=50)

    @model_validator(mode='after')
    def one_reference(self):
        if bool(self.standard_id) == bool(self.group_id):
            raise ValueError('每批图片须指定一个标准样本或样本组')
        return self


class AnnotationTask(BaseModel):
    standard_id: str = ''
    asset_ids: list[str] = Field(default_factory=list, max_length=50)
    assignments: list[AnnotationAssignment] = Field(default_factory=list, max_length=50)
    engine: Literal['vision', 'yolo'] = 'vision'
    model_path: str = ''
    confidence: float = Field(default=.35, ge=.01, le=1)
    allow_image_transfer: bool = False
    detail_mode: Literal['whole', 'tiles'] = 'whole'
    standard_review_confirmed: bool = False

    @model_validator(mode='after')
    def has_assignments(self):
        if self.assignments:
            if self.standard_id or self.asset_ids:
                raise ValueError('请使用一套目标图片分配参数')
        elif not self.standard_id or not self.asset_ids:
            raise ValueError('请选择标准样本及目标图片')
        return self


def prepare_annotation(data: AnnotationTask, request: Request, *, estimate_only=False):
    from core.annotation_detail import standard_diagnostics, windows, selected_examples
    from core.vision_agents import asset_path
    from PIL import Image

    require(request.state.user, 'VisionAnnotate')
    owner = owner_key(request)
    workspace = store.get_resource('annotation-workspace:' + owner) or empty_workspace()
    images = {image['asset_id']: image for image in workspace['images']}
    assignments = data.assignments or [AnnotationAssignment(standard_id=data.standard_id, asset_ids=data.asset_ids)]
    ids = [asset for assignment in assignments for asset in dict.fromkeys(assignment.asset_ids)]
    if len(ids) > 50 or len(ids) != len(set(ids)):
        raise HTTPException(422, '每批最多 50 张图片，每张图片只能分配给一个参考来源')
    vision = data.engine == 'vision'
    tiled = vision and data.detail_mode == 'tiles'
    batches, estimates, breakdown = [], [], []
    for assignment in assignments:
        group = owned_group(owner, assignment.group_id) if assignment.group_id else None
        reference_ids = group['standard_ids'] if group else [assignment.standard_id]
        standards = [owned_standard(owner, identity) for identity in reference_ids]
        batch_ids = list(dict.fromkeys(assignment.asset_ids))
        if any(asset not in images for asset in batch_ids):
            raise HTTPException(422, '目标图片不在当前工作区')
        if any(workspace['classes'] != standard['classes'] for standard in standards):
            raise HTTPException(409, '类别表已变化，请重新建立对应标准样本')
        diagnostics = standard_diagnostics(*standards)
        if vision and not estimate_only and not data.standard_review_confirmed and (
                diagnostics['missing_classes'] or diagnostics['repeated_classes']):
            raise HTTPException(422, '请先确认各组类别覆盖和单张参考图内的重复标注')
        if tiled:
            try:
                selected_examples(standards)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
        name = group['name'] if group else standards[0]['name']
        batch_estimates = []
        try:
            if vision:
                for standard in standards:
                    asset_path(owner, standard['asset_id'])
            for identity in batch_ids:
                with Image.open(asset_path(owner, identity)) as image:
                    count = len(windows(*image.size)) if tiled else 1
                    batch_estimates.append({'asset_id': identity, 'width': image.width,
                                            'height': image.height, 'requests': count})
        except (ValueError, OSError) as error:
            raise HTTPException(422, str(error)) from None
        breakdown.append({'name': name, 'group_id': assignment.group_id,
                          'standard_ids': reference_ids, 'image_count': len(batch_ids),
                          'request_count': sum(item['requests'] for item in batch_estimates),
                          'standard_diagnostics': diagnostics})
        estimates.extend(batch_estimates)
        batches.append({'group_id': assignment.group_id, 'name': name, 'standards': standards, 'asset_ids': batch_ids})
    estimate = {'images': estimates, 'request_count': sum(e['requests'] for e in estimates), 'image_count': len(ids),
                'detail_mode': data.detail_mode, 'groups': breakdown,
                'standard_diagnostics': breakdown[0]['standard_diagnostics']}
    if estimate_only:
        return estimate
    payload = data.model_dump(exclude={'allow_image_transfer', 'assignments', 'standard_id', 'asset_ids'})
    if vision:
        config = provider_config()
        if not config.get('enabled') or not config.get('annotation_model'):
            raise HTTPException(422, '管理员尚未配置视觉大模型，也可改选本地YOLO预标注')
        if not data.allow_image_transfer:
            raise HTTPException(422, '需明确允许将标准图片及目标图片发送至已配置的模型服务')
        payload['provider'] = provider_identity(config, 'annotation')
    else:
        from core.paths import model_path
        payload['model_path'] = model_path(data.model_path)
    payload.update(owner_key=owner, reference_batches=batches, asset_ids=ids,
                   base_annotations={asset: images[asset]['annotations'] for asset in ids}, estimate=estimate)
    return payload


@router.post('/annotation/estimate')
def estimate_annotation(data: AnnotationTask, request: Request):
    return prepare_annotation(data, request, estimate_only=True)


@router.post('/annotation')
def start_annotation(data: AnnotationTask, request: Request):
    payload = prepare_annotation(data, request)
    return store.create_task(str(uuid.uuid4()), 'annotation_agent', payload, request.state.user['username'])


@router.get('/candidates')
def list_candidates(request: Request):
    owner = owner_key(request)
    return [value for value in resources('annotation_candidate') if value['owner_key'] == owner]


@router.get('/annotation/tasks')
def annotation_tasks(request: Request):
    owner = owner_key(request)
    with store.connection() as db:
        return [store.decode(row) for row in db.execute(
            "SELECT * FROM tasks WHERE kind='annotation_agent' AND json_extract(payload,'$.owner_key')=? ORDER BY created_at DESC LIMIT 50", (owner,))]


class Review(BaseModel):
    decision: Literal['accept','reject']
    annotations: list[DraftAnnotation] = Field(default_factory=list, max_length=1000)
    revision: int = Field(ge=0)
    empty_confirmed: bool = False
    uncertain_confirmed: bool = False


@router.post('/candidates/{candidate_id}/review')
def review_candidate(candidate_id: str, data: Review, request: Request):
    require(request.state.user, 'VisionReview')
    owner = owner_key(request)
    key = 'annotation-candidate:' + candidate_id
    workspace_key = 'annotation-workspace:' + owner
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT metadata FROM resources WHERE id=?', (key,)).fetchone()
        candidate = json.loads(row[0]) if row else None
        if not candidate or candidate['owner_key'] != owner: raise HTTPException(404, '候选不存在')
        if candidate['status'] != 'pending': raise HTTPException(409, '候选已审核，请刷新列表')
        row = db.execute('SELECT metadata FROM resources WHERE id=?', (workspace_key,)).fetchone()
        workspace = json.loads(row[0]) if row else empty_workspace()
        if data.decision == 'accept':
            require(request.state.user, 'VisionAnnotate')
            if (candidate.get('uncertain_targets') or not candidate.get('analysis', {}).get('coverage_complete', True)) and not data.uncertain_confirmed:
                raise HTTPException(422, '请核对全部待确认目标及未完整检查的范围，再明确确认审核')
            if workspace['revision'] != data.revision: raise HTTPException(409, '草稿已变化，请重新加载后审核')
            if workspace['classes'] != candidate['classes']: raise HTTPException(409, '类别表已变化，需重新生成候选')
            image = next((im for im in workspace['images'] if im['asset_id'] == candidate['asset_id']), None)
            if not image: raise HTTPException(409, '图片已移出工作区')
            if image['annotations'] != candidate['base_annotations']:
                raise HTTPException(409, '生成候选后原标注已修改，为避免覆盖，请驳回候选并重新生成')
            try:
                reviewed = validate_boxes([b.model_dump(by_alias=True, exclude_none=True) for b in data.annotations], candidate['classes'])
            except ValueError as error:
                raise HTTPException(422, str(error))
            if not reviewed and not data.empty_confirmed:
                raise HTTPException(422, '空结果需人工确认无目标，不能把未检出直接当作背景')
            # 合并候选而不是替换已有人工框；审核和工作区修订在同一事务提交。
            image['annotations'].extend(box for box in reviewed if box not in image['annotations'])
            workspace.update(revision=workspace['revision']+1, updated_at=store.now())
            db.execute('UPDATE resources SET metadata=? WHERE id=?', (json.dumps(workspace), workspace_key))
            candidate['reviewed_annotations'] = reviewed
            candidate['uncertain_confirmed'] = data.uncertain_confirmed
        candidate.update(status='accepted' if data.decision == 'accept' else 'rejected',
                         reviewed_at=store.now(), reviewed_by=request.state.user['username'])
        db.execute('UPDATE resources SET metadata=? WHERE id=?', (json.dumps(candidate), key))
    return candidate


@router.get('/reports/{training_id}')
def list_reports(training_id: str):
    with store.connection() as db:
        tasks = [store.decode(row) for row in db.execute(
            "SELECT * FROM tasks WHERE kind='training_report' AND json_extract(payload,'$.training_id')=? ORDER BY created_at DESC", (training_id,))]
    return {'tasks': tasks, 'reports': [r for r in resources('training_report') if r['training_id'] == training_id]}


@router.post('/reports/{training_id}')
def generate_report(training_id: str, request: Request):
    require(request.state.user, 'VisionTrain')
    from core.training_reports import enqueue_report
    try:
        return enqueue_report(training_id, request.state.user['username'], regenerate=True)
    except ValueError as error:
        raise HTTPException(422, str(error))


@router.get('/reports/files/{report_id}/{name}')
def report_file(report_id: str, name: str, request: Request):
    from core.training_reports import report_root
    report = store.get_resource('training-report:' + report_id)
    if not report or name not in ['report.pdf','report.json',*report['plots']]:
        raise HTTPException(404, '报告文件不存在')
    if name in ('report.pdf','report.json'): require(request.state.user, 'VisionExport')
    return FileResponse(report_root()/report_id/name, filename=name if name.startswith('report.') else None,
                        headers={'Cache-Control': 'private, no-store'})
