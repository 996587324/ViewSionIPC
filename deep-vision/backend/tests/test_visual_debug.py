"""网页调试：真实 ONNX、ROI、账号隔离、配置并发以及视频会话释放回归。"""
import base64
import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import cv2
import numpy as np
import onnx
from onnx import helper, TensorProto
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from core import paths, store, monitor_sources, visual_engine
from core.visual_workspace import save_frame, owner_key
from core import identity
from core.security import AccessMiddleware, bootstrap, router as auth_router, password_hash
from core.visual_contracts import DebugSettings
from core.platform_auth import required_permission
from routers.visual_debug import router, _sessions


class VisualTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.previous = Path.cwd(); os.chdir(self.root)
        self.env = patch.dict(os.environ, {'DATABASE_PATH': str(self.root / 'test.db'), 'ADMIN_PASSWORD': 'visual-test-password'})
        self.env.start(); self.base = patch.object(paths, 'BASE', self.root); self.base.start()
        bootstrap()
        with store.connection() as db:
            identity.insert_user(db, 'bob', 'bob', password_hash('visual-bob-password'), ['operator'])
            identity.insert_user(db, 'reader', 'reader', password_hash('visual-reader-password'), ['reader'])
        app = FastAPI(); app.add_middleware(AccessMiddleware); app.include_router(auth_router); app.include_router(router)
        self.client = TestClient(app); self.bob = TestClient(app); self.reader = TestClient(app)
        for client, name, password in ((self.client, 'admin', 'visual-test-password'), (self.bob, 'bob', 'visual-bob-password'), (self.reader, 'reader', 'visual-reader-password')):
            self.assertEqual(client.post('/auth/login', json={'username': name, 'password': password}).status_code, 200)
        image = io.BytesIO(); Image.new('RGB', (128, 64), 'white').save(image, format='PNG'); self.png = image.getvalue()
        # 输入64×64中，原图128×64经letterbox缩为64×32，顶部补16；还原框应为(40,16,48,32)。
        output = [32., 32., 24., 16., .9]
        tensor = helper.make_tensor('data', TensorProto.FLOAT, [1, 5, 1], output)
        graph = helper.make_graph([helper.make_node('Constant', [], ['output'], value=tensor)], 'fixture',
            [helper.make_tensor_value_info('images', TensorProto.FLOAT, [1, 3, 64, 64])],
            [helper.make_tensor_value_info('output', TensorProto.FLOAT, [1, 5, 1])])
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 17)], ir_version=9)
        helper.set_model_props(model, {'task': 'detect', 'names': "{0: 'kongtiao'}"})
        target = self.root / 'exports/test.onnx'; target.parent.mkdir(); onnx.save(model, target)
        store.create_task('fixture', 'export', {}); store.update_task('fixture', 'completed')
        store.save_resource('export:fixture', 'export', {'path': str(target)})
        self.reference = 'export:fixture'

    def tearDown(self):
        self.client.close(); self.bob.close(); self.reader.close()
        visual_engine._cache.clear(); self.base.stop(); self.env.stop(); os.chdir(self.previous); self.temp.cleanup()

    def test_mobile_photo_uses_real_onnx_without_persisting_frames(self):
        data = io.BytesIO(); Image.new('RGB', (128,64), 'white').save(data, 'JPEG')
        response = self.client.post('/visual-debug/photo', params={'model_ref':self.reference, 'confidence':.35},
                                    files={'file':('phone.jpg',data.getvalue(),'image/jpeg')})
        self.assertEqual(response.status_code,200,response.text)
        result = response.json()
        self.assertEqual((result['image_width'],result['image_height']),(128,64))
        self.assertEqual(result['detections'][0]['label'],'kongtiao')
        self.assertTrue(result['annotated_image'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(self.client.get('/visual-debug/frames').json(),[])
        self.assertFalse((self.root/'temp/visual-debug').exists())
        self.assertEqual(self.reader.post('/visual-debug/photo',params={'model_ref':self.reference},
                          files={'file':('phone.jpg',data.getvalue(),'image/jpeg')}).status_code,403)

    def test_mobile_photo_rejects_invalid_input_and_parameters(self):
        self.assertEqual(self.client.post('/visual-debug/photo',params={'model_ref':self.reference},
            files={'file':('phone.jpg',b'bad','image/jpeg')}).status_code,422)
        self.assertEqual(self.client.post('/visual-debug/photo',params={'model_ref':self.reference,'confidence':0},
            files={'file':('phone.jpg',b'bad','image/jpeg')}).status_code,422)
        self.assertEqual(self.client.post('/visual-debug/photo',
            files={'file':('phone.jpg',b'bad','image/jpeg')}).status_code,422)

    def upload(self):
        response = self.client.post('/visual-debug/frames', files={'file': ('test.png', self.png, 'image/png')})
        self.assertEqual(response.status_code, 201, response.text); return response.json()

    def settings(self, **changes):
        return DebugSettings(model_ref=self.reference, **changes).model_dump()

    def test_real_onnx_original_coordinates_and_recipe_reasons(self):
        asset = self.upload()
        response = self.client.post('/visual-debug/run', json={'frame_id': asset['id'], 'settings': self.settings()})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json(); self.assertEqual(result['verdict'], 'TEST')
        self.assertEqual([result['detections'][0][key] for key in ('x', 'y', 'width', 'height')], [40, 16, 48, 32])
        self.assertEqual(result['model']['format'], 'onnx')
        settings = self.settings(mode='recipe', image_width=128, image_height=64, regions=[dict(name='空调区域', label='kongtiao', x=0,y=0,width=128,height=64,expected_count=1)])
        self.assertEqual(self.client.post('/visual-debug/run', json={'frame_id': asset['id'], 'settings': settings}).json()['verdict'], 'OK')
        settings['regions'][0]['width'] = 20
        result = self.client.post('/visual-debug/run', json={'frame_id': asset['id'], 'settings': settings}).json()
        self.assertEqual(result['verdict'], 'NG'); self.assertIn('区域外', result['rules'][0]['reason'])
        settings['image_width'] = 640
        self.assertEqual(self.client.post('/visual-debug/run', json={'frame_id': asset['id'], 'settings': settings}).status_code, 422)

    def test_private_assets_persisted_settings_and_stale_revision(self):
        asset = self.upload()
        self.assertEqual(self.bob.get('/visual-debug/frames').json(), [])
        self.assertEqual(self.bob.get('/visual-debug/frames/' + asset['id'] + '/image').status_code, 404)
        self.assertEqual(self.bob.post('/visual-debug/run', json={'frame_id': asset['id'], 'settings': self.settings()}).status_code, 404)
        payload = {'revision': 0, 'data': {'settings': self.settings(), 'current_frame_id': asset['id']}}
        self.assertEqual(self.client.put('/visual-debug/workspace', json=payload).status_code, 200)
        self.assertEqual(self.client.get('/visual-debug/workspace').json()['data'], payload['data'])
        self.assertEqual(self.client.put('/visual-debug/workspace', json=payload).status_code, 409)
        self.assertEqual(self.reader.put('/visual-debug/workspace', json=payload).status_code, 403)
        self.assertEqual(self.client.put('/visual-debug/workspace', json={'revision': 1, 'data': {'unknown': 1}}).status_code, 422)
        self.assertEqual(self.client.post('/visual-debug/frames', files={'file': ('invalid.jpg', b'bad', 'image/jpeg')}).status_code, 422)

    def test_newest_large_debug_image_remains_accessible_and_list_skips_missing_files(self):
        # 压低配额复现单张图超过配额；上传成功后仍应可以获取并推理。
        with patch('core.visual_workspace.MAX_DEBUG_TOTAL_BYTES', 1):
            first = self.upload()
            self.assertEqual(self.client.get('/visual-debug/frames/' + first['id']).status_code, 200)
            result = self.client.post('/visual-debug/run', json={'frame_id': first['id'], 'settings': self.settings()})
            self.assertEqual(result.status_code, 200, result.text)
            second = self.upload()
            self.assertEqual(self.client.get('/visual-debug/frames/' + first['id']).status_code, 404)
            self.assertEqual(self.client.get('/visual-debug/frames/' + second['id']).status_code, 200)
        self.assertEqual(self.bob.get('/visual-debug/frames/' + second['id']).status_code, 404)
        item = store.get_resource('visual-frame:' + second['id'])
        Path(item['path']).unlink()
        self.assertEqual(self.client.get('/visual-debug/frames').json(), [])
        self.assertEqual(self.client.get('/visual-debug/frames/' + second['id']).status_code, 404)

    def test_fixed_grid_positions_and_input_validation(self):
        workspace = self.client.get('/monitor/workspace').json()
        workspace['data']['cells'][8]['name'] = '第九格'
        workspace['data']['cells'][8]['settings']['confidence'] = .8
        workspace['data']['layout'] = '1x1'
        response = self.client.put('/monitor/workspace', json={'revision': workspace['revision'], 'data': workspace['data']})
        self.assertEqual(response.status_code, 200, response.text)
        saved = self.client.get('/monitor/workspace').json()
        self.assertEqual(saved['data']['cells'][8]['name'], '第九格')
        self.assertEqual(saved['data']['cells'][0]['settings']['confidence'], .5)
        invalid = {'revision': saved['revision'], 'data': saved['data']}; invalid['data']['cells'].pop()
        self.assertEqual(self.client.put('/monitor/workspace', json=invalid).status_code, 422)

    def test_overlap_assignment_unknown_class_and_alignment_guard(self):
        region = dict(name='one', label='kongtiao', x=0,y=0,width=128,height=64,expected_count=1)
        config = DebugSettings(**self.settings(mode='recipe', image_width=128,image_height=64,regions=[region, {**region, 'name': 'two'}]))
        detection = dict(label='kongtiao',x=40,y=16,width=48,height=32)
        verdict, rules = visual_engine.evaluate(config, [detection], ['kongtiao'], 128, 64)
        self.assertEqual(verdict, 'NG'); self.assertEqual(sum(rule['actual'] for rule in rules), 1)
        config.use_location = True
        with self.assertRaises(HTTPException): visual_engine.evaluate(config, [detection], ['kongtiao'],128,64)
        config.use_location = False; config.regions[0].label = 'unknown'
        with self.assertRaises(HTTPException): visual_engine.evaluate(config,[detection],['kongtiao'],128,64)

    def test_webcam_capture_is_original_frame_and_session_closes(self):
        with self.client.websocket_connect('/ws/monitor/fixture') as ws:
            ws.send_json({'type': 'start', 'config': {'source_id': 'webcam', 'settings': self.settings()}})
            self.assertEqual(ws.receive_json()['type'], 'started')
            ws.send_json({'type': 'frame', 'data': 'data:image/png;base64,' + base64.b64encode(self.png).decode()})
            frame = ws.receive_json(); self.assertEqual(frame['current_targets'], 1)
            ws.send_json({'type': 'capture'}); captured = ws.receive_json()
            asset = self.client.get('/visual-debug/frames/' + captured['frame_id']).json()
            self.assertEqual(asset['width'], 128); self.assertEqual(asset['context']['frame_id'], frame['frame_id'])
            self.assertEqual(asset['context']['settings']['model_ref'], self.reference)
            raw = self.client.get('/visual-debug/frames/' + asset['id'] + '/image').content
            self.assertEqual(Image.open(io.BytesIO(raw)).tobytes(), Image.open(io.BytesIO(self.png)).tobytes())
            ws.send_json({'type': 'stop'})
        self.assertFalse(_sessions)

    def make_video(self):
        target = self.root / 'static/videos/fixture.avi'; target.parent.mkdir(parents=True)
        writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*'MJPG'), 10, (128,64))
        self.assertTrue(writer.isOpened())
        for _ in range(5): writer.write(np.full((64,128,3), 255,np.uint8))
        writer.release(); store.save_resource('video:fixture', 'video', {'id':'fixture', 'type':'file', 'path':str(target)})

    def test_local_video_source_sharing_and_native_release(self):
        self.make_video()
        key, first = monitor_sources.acquire('account', 'fixture')
        _, second = monitor_sources.acquire('account', 'fixture')
        try:
            self.assertIs(first, second)
            limit = time.monotonic() + 3
            while first.latest() is None and time.monotonic() < limit: time.sleep(.02)
            self.assertIsNotNone(first.latest())
            monitor_sources.release(key, first)
            self.assertTrue(second.thread.is_alive())
        finally: monitor_sources.release(key, second)
        self.assertFalse(second.thread.is_alive()); self.assertEqual(monitor_sources.active_sources(),0)
        with self.client.websocket_connect('/ws/monitor/file') as ws:
            ws.send_json({'type':'start','config':{'source_id':'fixture','inference':False,'loop_video':False}})
            self.assertEqual(ws.receive_json()['type'],'started')
            frame = ws.receive_json(); self.assertEqual(frame['type'],'frame'); self.assertEqual(frame['verdict'],'PREVIEW')
            ws.send_json({'type':'stop'})
        self.assertEqual(monitor_sources.active_sources(),0)

    def test_new_route_permission_mapping(self):
        for path, method in [('/ws/monitor/id','WS'),('/visual-debug/run','POST'),('/monitor/workspace','PUT')]:
            self.assertEqual(required_permission(path,method),'VisionInfer')

    def test_confidence_filter_and_no_production_records(self):
        asset = self.upload()
        result = self.client.post('/visual-debug/run', json={'frame_id': asset['id'], 'settings': self.settings(confidence=.95)}).json()
        self.assertEqual(result['detections'], [])
        self.assertEqual(result['verdict'], 'TEST')
        with store.connection() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM edge_samples').fetchone()[0], 0)

    def test_changed_model_cannot_silently_reproduce_old_snapshot(self):
        descriptor = visual_engine.model_descriptor(self.reference)
        class Connection:
            class State:
                user = {}
            state = State()
        request = Connection(); request.state.user = self.client.get('/auth/me').json()
        item = save_frame(owner_key(request), np.zeros((64,128,3), np.uint8),
                          context={'model': {**descriptor, 'sha256': '0'*64}})
        response = self.client.post('/visual-debug/run', json={'frame_id': item['id'], 'settings': self.settings()})
        self.assertEqual(response.status_code, 409)

    def test_invalid_source_does_not_leak_session(self):
        with self.client.websocket_connect('/ws/monitor/missing') as ws:
            ws.send_json({'type': 'start', 'config': {'source_id': 'not-registered', 'inference': False}})
            self.assertEqual(ws.receive_json()['type'], 'error')
        self.assertFalse(_sessions)


if __name__ == '__main__': unittest.main()
