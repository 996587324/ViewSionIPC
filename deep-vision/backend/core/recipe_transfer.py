"""Transfer one web inspection recipe and its pinned assets between workstations."""
import hashlib
import json
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from core import store
from core.image_policy import MAX_BYTES
from core.inspection_recipes import (CONTRACT, RecipeSave, public_recipe, recipe_row,
                                     validate_recipe)
from core.limits import upload_limit
from core.paths import within
from core.relative_geometry import normalized
from core.training_artifacts import model_stem
from core.visual_engine import model_descriptor
from core.visual_workspace import read_frame, write_preview
from routers.edge import admin

router = APIRouter(prefix='/visual-debug/recipes')
FORMAT = 'vision-recipe-package-v1'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


@router.get('/{identity}/package')
def export_package(identity: str, request: Request):
    admin(request)
    with store.connection() as db:
        row = recipe_row(db, identity)
        recipe = public_recipe(row)
        spec = json.loads(row['spec'])
    model = model_descriptor(spec['model']['ref'])
    if model['sha256'] != spec['model']['sha256']:
        raise HTTPException(409, '模型与配方记录不一致，请重新保存配方')
    reference = within(spec['reference_path'], ('edge/recipes',))
    weights = Path(model['path'])
    if weights.stat().st_size > upload_limit() or reference.stat().st_size > MAX_BYTES:
        raise HTTPException(413, '模型或参考图超出当前导入大小限制')
    data = {k: recipe[k] for k in ('name', 'version', 'product', 'station', 'note', 'board', 'settings')}
    data['note'] = data['note'] or ''
    data['settings'].update(model_ref='package', plan_id='')
    manifest = dict(format=FORMAT, recipe=data, model_name=spec['model']['name'],
                    model_format=model['format'], model_sha256=model['sha256'],
                    reference_sha256=digest(reference), ocr_sha256=(spec.get('ocr') or {}).get('sha256'))
    with tempfile.NamedTemporaryFile(suffix='.zip', delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with zipfile.ZipFile(path, 'w') as package:
            package.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
            package.write(reference, 'reference.png')
            package.write(weights, 'model.' + model['format'])
        return FileResponse(path, filename='recipe-' + identity + '.zip', media_type='application/zip',
                            background=BackgroundTask(path.unlink))
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def unpack(file, directory, version):
    with zipfile.ZipFile(file) as package:
        if len(package.infolist()) != 3 or package.getinfo('manifest.json').file_size > 1024**2:
            raise ValueError
        manifest = json.loads(package.read('manifest.json'))
        fmt = manifest['model_format']
        if manifest['format'] != FORMAT or fmt not in ('pt', 'onnx'):
            raise ValueError
        data = manifest['recipe']
        if version:
            data['version'] = version
        recipe = RecipeSave.model_validate(data)
        if recipe.base_id or recipe.reference_frame_id or recipe.copy_for_board:
            raise ValueError
        for name, limit, checksum in [('model.' + fmt, upload_limit(), 'model_sha256'),
                                      ('reference.png', MAX_BYTES, 'reference_sha256')]:
            info = package.getinfo(name)
            if not 0 < info.file_size <= limit or info.compress_type not in (0, 8):
                raise ValueError
            path = directory / name
            with package.open(info) as source, path.open('wb') as target:
                shutil.copyfileobj(source, target)
            if digest(path) != manifest[checksum]:
                raise HTTPException(422, '配方包校验失败，请重新导出并传输')
    return recipe, manifest


@router.post('/import-package', status_code=201)
def import_package(request: Request, file: UploadFile = File(...), version: str = Form(''),
                   trusted: bool = Form(False)):
    admin(request)
    if not trusted:
        raise HTTPException(422, '请确认配方包来自可信的训练电脑')
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        try:
            recipe, manifest = unpack(file.file, directory, version.strip())
            name = model_stem(manifest['model_name'])
        except (ValueError, TypeError, KeyError, AttributeError, RuntimeError, zipfile.BadZipFile) as error:
            raise HTTPException(422, '配方包损坏、版本不兼容或配方字段无效') from error
        reference = directory / 'reference.png'
        frame = read_frame(reference)
        settings = recipe.settings
        if frame.shape[:2] != (settings.image_height, settings.image_width):
            raise HTTPException(422, '参考图尺寸与配方不一致')
        fmt = manifest['model_format']
        model = directory / ('model.' + fmt)
        descriptor = dict(format=fmt, path=str(model), sha256=manifest['model_sha256'], name=name)
        ocr = validate_recipe(recipe, settings, descriptor)
        if ocr and ocr['sha256'] != manifest.get('ocr_sha256'):
            raise HTTPException(409, '现场 OCR 模型版本与源配方不一致')
        preview = write_preview(frame, reference)
        return install(recipe, descriptor, model, reference, preview, ocr, request.state.user['username'])


def install(recipe, descriptor, model, reference, preview, ocr, username):
    identity = uuid.uuid4().hex
    folder = Path('edge/recipes') / identity
    is_pt = descriptor['format'] == 'pt'
    model_dir = Path('runs/train' if is_pt else 'exports') / identity
    weights = model_dir / 'weights' / (descriptor['name'] + '.pt') if is_pt else model_dir / 'model.onnx'
    ref = 'model:' + str(weights.resolve()) if is_pt else 'export:' + identity
    settings = recipe.settings.model_copy(update={'model_ref': ref, 'plan_id': identity})
    pinned = dict(ref=ref, name=descriptor['name'], format=descriptor['format'], sha256=descriptor['sha256'])
    spec = dict(contract=CONTRACT, settings=settings.model_dump(), model=pinned, revision=1,
                reference_path=str(folder/'reference.png'), base_id='', board=recipe.board.model_dump(), ocr=ocr)
    if settings.geometry_mode == 'relative':
        spec['relative_geometry'] = normalized(settings)
    created = []
    try:
        with store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            key = (recipe.name.strip(), recipe.product, recipe.station, recipe.version)
            if db.execute('SELECT 1 FROM edge_plans WHERE name=? AND product=? AND station=? AND version=?', key).fetchone():
                raise HTTPException(409, '同名同版本配方已存在，请填写新的导入版本号')
            for dest in (folder, model_dir):
                dest.mkdir(parents=True)
                created.append(dest)
            weights.parent.mkdir(exist_ok=True)
            shutil.copyfile(model, weights)
            shutil.copyfile(reference, folder/'reference.png')
            shutil.copyfile(preview, folder/'reference.preview.jpg')
            if is_pt:
                metadata = dict(model_path=str(weights), training_config=dict(project_name=descriptor['name']))
                db.execute("INSERT INTO resources VALUES(?, 'model_version', ?)",
                           ('model:' + identity, json.dumps(metadata)))
            else:
                metadata = dict(path=str(weights), model_name=descriptor['name'])
                db.execute("INSERT INTO resources VALUES(?, 'export', ?)", (ref, json.dumps(metadata)))
                db.execute("""INSERT INTO tasks(id,kind,status,progress,created_at,updated_at,payload)
                           VALUES(?, 'export','completed',100,?,?, '{}')""", (identity, store.now(), store.now()))
            db.execute("""INSERT INTO edge_plans(id,name,product,station,version,spec,draft_by,created_at,note)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                       (identity, *key, json.dumps(spec), username, store.now(), recipe.note))
            return public_recipe(recipe_row(db, identity))
    except BaseException:
        for dest in created:
            shutil.rmtree(dest, ignore_errors=True)
        raise
