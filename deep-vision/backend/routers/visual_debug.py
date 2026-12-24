"""独立网页调试、用户配置和平台监控。结果不写 edge_samples 或生产记录。"""
import asyncio
import base64
import json
import os
import time
import anyio
from pathlib import Path
import cv2
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import FileResponse
from pydantic import ValidationError
from core import store
from core.inference_pool import limit_sync, run as bounded_run
from core.visual_contracts import DebugWorkspace, DebugRun, MonitorCell, MonitorWorkspace, WorkspaceSave
from core.visual_workspace import owner_key, workspace, save_workspace, decode_image, save_frame, frame_asset
from core.visual_engine import available_models, model_descriptor, infer_frame, encode_image
from core import monitor_sources
from core.image_policy import MAX_BYTES, public_policy, image_operation
from core.visual_workspace import preview_asset, read_frame
from core import workbench_review
from core import inspection_upload

router = APIRouter(tags=['visual-debug'])
from core.inspection_recipes import router as recipes_router, RecipeRun, resolve_run
router.include_router(recipes_router)
from core.recipe_transfer import router as transfer_router
router.include_router(transfer_router)
router.include_router(inspection_upload.router)
_sessions = {}


@router.get('/visual-debug/image-policy')
def image_policy():
    return public_policy()


@router.get('/visual-debug/ocr-status')
def ocr_status():
    from core.label_ocr import status
    return status()


@router.get('/visual-debug/models')
def debug_models():
    return available_models()


@router.get('/visual-debug/model-labels')
def debug_model_labels(model_ref: str = Query(min_length=1, max_length=2200)):
    from core.visual_engine import loaded_model
    return {'labels': loaded_model(model_descriptor(model_ref)).labels}


@router.get('/visual-debug/workspace')
def debug_workspace(request: Request):
    return workspace(owner_key(request), 'debug', DebugWorkspace().model_dump())


@router.put('/visual-debug/workspace')
def put_debug_workspace(data: WorkspaceSave, request: Request):
    settings = validate_workspace(DebugWorkspace, data.data)
    if settings.current_frame_id:
        frame_asset(owner_key(request), settings.current_frame_id)
    return save_workspace(owner_key(request), 'debug', data.revision, settings.model_dump())


@router.get('/monitor/workspace')
def monitor_workspace(request: Request):
    return workspace(owner_key(request), 'monitor', MonitorWorkspace().model_dump())


@router.put('/monitor/workspace')
def put_monitor_workspace(data: WorkspaceSave, request: Request):
    config = validate_workspace(MonitorWorkspace, data.data)
    return save_workspace(owner_key(request), 'monitor', data.revision, config.model_dump())


def validate_workspace(contract, data):
    try:
        return contract.model_validate(data)
    except ValidationError as error:
        raise HTTPException(422, str(error)) from error


@router.get('/visual-debug/frames')
def list_frames(request: Request):
    owner = owner_key(request)
    with store.connection() as db:
        rows = db.execute("SELECT metadata FROM resources WHERE kind='visual_frame' ORDER BY rowid DESC").fetchall()
    items = [json.loads(row['metadata']) for row in rows]
    available = []
    for item in items:
        if item.get('owner') != owner:
            continue
        try:
            from core.paths import within
            within(item['path'], ('temp/visual-debug',))
        except HTTPException:
            # 文件已被清理时不将失效记录呈现在当前用户的图片列表中。
            continue
        available.append({k: v for k, v in item.items() if k not in ('owner', 'path')})
    return available


@router.post('/visual-debug/frames', status_code=201)
@image_operation
def upload_frame(request: Request, file: UploadFile = File(...)):
    frame = decode_image(file.file.read(MAX_BYTES + 1))
    item = save_frame(owner_key(request), frame, file.filename or '调试图片')
    return {k: value for k, value in item.items() if k not in ('owner', 'path')}


@router.get('/visual-debug/frames/{identity}')
def get_frame(identity: str, request: Request):
    item = frame_asset(owner_key(request), identity)
    return {k: value for k, value in item.items() if k not in ('owner', 'path')}


@router.get('/visual-debug/frames/{identity}/image')
def image_frame(identity: str, request: Request):
    item = frame_asset(owner_key(request), identity)
    return FileResponse(item['path'], media_type='image/png', headers={'Cache-Control': 'private, no-store'})


@router.get('/visual-debug/frames/{identity}/preview')
def preview_frame(identity: str, request: Request):
    item = frame_asset(owner_key(request), identity)
    return FileResponse(preview_asset(item['path']), media_type='image/jpeg', headers={'Cache-Control': 'private, no-store'})


@router.post('/visual-debug/run')
@limit_sync
@image_operation
def run_debug(data: DebugRun, request: Request):
    item = frame_asset(owner_key(request), data.frame_id)
    frame = read_frame(item['path'])
    if frame is None:
        raise HTTPException(404, '调试图像已失效，请重新上传')
    descriptor = model_descriptor(data.settings.model_ref)
    captured_model = item.get('context', {}).get('model')
    if captured_model and captured_model['ref'] == descriptor['ref'] and captured_model['sha256'] != descriptor['sha256']:
        raise HTTPException(409, '快照使用的模型文件已经变化，无法复现当时结果，请选择其他明确版本')
    return infer_frame(frame, data.settings, descriptor)


@router.post('/visual-debug/compare-enhancement')
@limit_sync
@image_operation
def compare_enhancement(data: DebugRun, request: Request):
    """同一原图分别测试原图和增强图，不修改已保存配方或调试工作区。"""
    from core.image_enhancement import enhance_image
    item = frame_asset(owner_key(request), data.frame_id)
    frame = read_frame(item['path'])
    descriptor = model_descriptor(data.settings.model_ref)
    captured_model = item.get('context', {}).get('model')
    if captured_model and captured_model['ref'] == descriptor['ref'] and captured_model['sha256'] != descriptor['sha256']:
        raise HTTPException(409, '快照使用的模型文件已经变化，无法复现当时结果')
    original_settings = data.settings.model_copy(deep=True)
    original_settings.image_enhancement.enabled = False
    return {'original': infer_frame(frame, original_settings, descriptor),
            'enhanced': infer_frame(frame, data.settings, descriptor),
            'processed_preview': encode_image(enhance_image(frame, data.settings.image_enhancement), max_width=1280)}


@router.post('/visual-debug/photo')
@limit_sync
@image_operation
def inspect_photo(request: Request, file: UploadFile | None = File(default=None), model_ref: str = Query(default='', max_length=2200),
                  confidence: float = Query(default=.35, gt=0, le=1), iou: float = Query(default=.45, gt=0, le=1),
                  label_size: str = Query(default='large', pattern='^(small|medium|large)$'),
                  recipe_run: str = Form(default='', max_length=100000), prepared_frame_id: str = Form(default='', max_length=100),
                  continuous_frame: bool = Form(default=False)):
    """工作台拍照检测：仅处理当前图片，不把每次手机取景自动落盘为调试样本。"""
    if prepared_frame_id:
        if file is not None:
            raise HTTPException(422, '请选择上传图片或已准备图片中的一种')
        frame = read_frame(frame_asset(owner_key(request), prepared_frame_id)['path'])
    elif file is not None:
        frame = decode_image(file.file.read(MAX_BYTES + 1))
    else:
        raise HTTPException(422, '请先上传检测图片')
    if recipe_run:
        try:
            run = RecipeRun.model_validate_json(recipe_run)
        except ValueError as error:
            raise HTTPException(422, '配方请求格式不正确') from error
        if continuous_frame and (run.ai_review or run.crops is not None or run.regions is not None or
                                 run.manual_alignment or (run.inspection_mode == 'local_group' and not run.local_group_preset)):
            raise HTTPException(422, '连续识别需要固定检测范围，AI 复核和手动区域请使用拍照检测')
        settings, descriptor, recipe, review_reference = resolve_run(run, request)
        if run.inspection_mode == 'local_group':
            from core.local_group_inspection import infer_local_group
            output = infer_local_group(frame, settings, descriptor, run.local_group_name,
                                       preset=run.local_group_preset, include_label_checks=True)
            if run.ai_review is not None:
                output.update(workbench_review.prepare(owner_key(request), frame, settings, output, run.ai_review))
            output.update(recipe=recipe, coordinates_adjusted=False)
            if not continuous_frame:
                inspection_upload.prepare(owner_key(request), output)
            return output
        output = infer_frame(frame, settings, descriptor, include_label_checks=True,
                             include_previews=not continuous_frame)
        if run.ai_review is not None:
            output.update(workbench_review.prepare(owner_key(request), frame, settings, output, run.ai_review,
                                                   whole=True, standard_path=review_reference))
        output = {**output, 'recipe': recipe,
                'coordinates_adjusted': run.crops is not None,
                **({'alignment':{'status':'manual','reason':'本次区域由人工确认，未执行自动对齐'}} if run.manual_alignment else {})}
        if not continuous_frame:
            inspection_upload.prepare(owner_key(request), output)
        return output
    descriptor = model_descriptor(model_ref)
    return infer_frame(frame, DebugWorkspace().settings.model_copy(update={
        'model_ref': model_ref, 'confidence': confidence, 'iou': iou, 'label_size': label_size}), descriptor)


@router.get('/visual-debug/photo/review-target')
def photo_review_target():
    from core.vision_agents import provider_config
    try:
        return {'target': workbench_review.review_target(provider_config())}
    except ValueError:
        return {'target': None}


@router.post('/visual-debug/photo/review')
def photo_review(data: workbench_review.ReviewTicket, request: Request):
    result = workbench_review.review(owner_key(request), data.ticket)
    if result is None:
        raise HTTPException(404, '复核请求已失效，请重新检测这张照片')
    inspection_upload.finalize_review(owner_key(request), data.ticket, result)
    return result


async def current_identity(websocket, owner):
    """长连接定期重新核对会话，退出登录或撤销推理权限后关闭订阅。"""
    from core.identity import session_user, workspace_key
    user = await asyncio.to_thread(session_user, websocket.cookies.get('vision_session', ''))
    if not user:
        raise HTTPException(401, '监控会话已失效')
    if 'VisionInfer' not in user['permissions']:
        raise HTTPException(403, '推理权限已撤销')
    if workspace_key(user) != owner:
        raise HTTPException(401, '登录会话已变化')


@router.websocket('/ws/monitor/{session_id}')
async def monitor(websocket: WebSocket, session_id: str):
    owner = owner_key(websocket)
    key = owner, session_id
    if key in _sessions or len(_sessions) >= int(os.getenv('MAX_VIDEO_SESSIONS', '9')):
        await websocket.close(code=4429)
        return
    _sessions[key] = True
    worker = None
    hub_key, hub = None, None
    send_gate = asyncio.Lock()
    config = None
    last = None
    descriptor = None
    frames, last_sequence = 0, 0
    started = time.monotonic()
    last_authorized = started

    async def send(value):
        async with send_gate:
            await websocket.send_json(value)

    async def process(frame, sequence, timestamp, shared=None):
        nonlocal last, frames
        begin = time.monotonic()
        if config.inference:
            if shared is not None:
                cache_key = sequence, descriptor['sha256'], config.settings.model_dump_json()
                task = shared.results.get(cache_key)
                if task is None:
                    task = asyncio.create_task(bounded_run(infer_frame, frame, config.settings, descriptor))
                    task.add_done_callback(lambda completed: None if completed.cancelled() else completed.exception())
                    shared.results[cache_key] = task
                    while len(shared.results) > 8:
                        shared.results.popitem(last=False)
                result = await asyncio.shield(task)
            else:
                result = await bounded_run(infer_frame, frame, config.settings, descriptor)
        else:
            result = {'verdict': 'PREVIEW', 'detections': [], 'rules': [], 'duration_ms': 0,
                      'image_width': frame.shape[1], 'image_height': frame.shape[0], 'model': None}
        frames += 1
        # 将元组整体替换，快照请求获取的原图与该条结果严格属于同一帧。
        last = frame, config.settings.model_dump(), sequence, timestamp
        await send({'type': 'frame', **result, 'annotated_image': None,
                    'image': await asyncio.to_thread(encode_image, frame, 960, 75),
                    'frame_id': sequence, 'source_timestamp': timestamp, 'received_at': store.now(),
                    'frames_processed': frames, 'current_targets': len(result['detections']),
                    'fps': round(frames / max(.001, time.monotonic() - started), 1),
                    'pipeline_ms': round((time.monotonic() - begin) * 1000, 1), 'result_source': 'platform'})

    async def server_loop():
        nonlocal last_sequence, last_authorized
        try:
            while True:
                begin = time.monotonic()
                if begin - last_authorized >= 30:
                    await current_identity(websocket, owner); last_authorized = begin
                packet = hub.latest(last_sequence)
                if packet is None:
                    if hub.error:
                        await send({'type': 'error', 'message': hub.error}); return
                    if hub.ended:
                        await send({'type': 'ended', 'message': '视频已播放结束'}); return
                    await asyncio.sleep(.03); continue
                sequence, timestamp, captured, frame = packet
                last_sequence = sequence
                try:
                    await process(frame, sequence, timestamp, hub)
                except HTTPException as error:
                    if error.status_code != 503:
                        raise
                    await send({'type': 'busy', 'message': '推理资源繁忙，已跳过当前帧'})
                await asyncio.sleep(max(0, 1 / config.max_fps - (time.monotonic() - begin)))
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await send({'type': 'error', 'message': str(getattr(error, 'detail', error))[:500]})
            if isinstance(error, HTTPException) and error.status_code in (401, 403):
                await websocket.close(code=4401)

    try:
        await websocket.accept()
        initial = await asyncio.wait_for(websocket.receive_json(), 15)
        if initial.get('type') != 'start':
            raise HTTPException(422, '请先启动监控会话')
        config = MonitorCell.model_validate(initial.get('config', {}))
        if config.inference:
            descriptor = await bounded_run(model_descriptor, config.settings.model_ref)
        if config.workcell_id:
            from routers.edge import device_row
            with store.connection() as db:
                device_row(db, config.workcell_id)
        if config.source_id != 'webcam':
            opening = asyncio.create_task(asyncio.to_thread(monitor_sources.acquire, owner, config.source_id, config.loop_video))
            try:
                hub_key, hub = await asyncio.shield(opening)
            except asyncio.CancelledError:
                # 拉流引用可能刚在工作线程里创建，等待返回后交给 finally 释放。
                with anyio.CancelScope(shield=True):
                    hub_key, hub = await opening
                raise
        await send({'type': 'started', 'model': {k: descriptor[k] for k in ('ref', 'name', 'sha256', 'format')} if descriptor else None})
        if hub is not None:
            worker = asyncio.create_task(server_loop())
        while True:
            message = await websocket.receive_json()
            if time.monotonic() - last_authorized >= 30:
                await current_identity(websocket, owner); last_authorized = time.monotonic()
            if message.get('type') == 'stop':
                break
            if message.get('type') == 'frame' and config.source_id == 'webcam':
                encoded = message.get('data', '')
                if len(encoded) > 12 * 1024**2:
                    raise HTTPException(413, '摄像头帧过大')
                try:
                    frame = await asyncio.to_thread(decode_image, base64.b64decode(encoded.split(',')[-1], validate=True))
                    last_sequence += 1
                    await process(frame, last_sequence, store.now())
                except HTTPException as error:
                    if error.status_code != 503:
                        raise
                    await send({'type': 'busy', 'message': '推理资源繁忙，请降低帧率'})
            if message.get('type') == 'capture':
                if last is None:
                    await send({'type': 'capture_error', 'message': '尚未收到可调试的帧'}); continue
                frame, settings, sequence, timestamp = last
                item = await asyncio.to_thread(save_frame, owner, frame, config.name or '监控快照',
                                               {'settings': settings, 'frame_id': sequence, 'timestamp': timestamp,
                                                'model': {k: descriptor[k] for k in ('ref', 'name', 'sha256', 'format')} if descriptor else None})
                await send({'type': 'captured', 'frame_id': item['id']})
    except WebSocketDisconnect:
        pass
    except (Exception, ValidationError) as error:
        try:
            await send({'type': 'error', 'message': str(getattr(error, 'detail', error))[:500]})
        except Exception:
            pass
    finally:
        _sessions.pop(key, None)
        # ASGI 断开可能取消整个 handler，清理不能被同一取消域再次打断。
        with anyio.CancelScope(shield=True):
            if worker:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
            if hub:
                await asyncio.to_thread(monitor_sources.release, hub_key, hub)
