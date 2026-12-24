"""Behavioral regressions: queue ownership, cancellation, data integrity and API access."""
import concurrent.futures
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from fastapi import HTTPException
from fastapi.testclient import TestClient
from core import store, paths
from core.security import password_hash


class IsolatedTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.previous = Path.cwd()
        os.chdir(self.root)
        self.environment = patch.dict(os.environ, {
            'DATABASE_PATH': str(self.root/'state/platform.db'),
            'ADMIN_PASSWORD': 'test-only-password-123',
        })
        self.environment.start()
        self.path_patch = patch.object(paths, 'BASE', self.root)
        self.path_patch.start()
        for directory in ('datasets', 'models', 'temp', 'static/results', 'runs'):
            (self.root/directory).mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.path_patch.stop()
        self.environment.stop()
        os.chdir(self.previous)
        self.directory.cleanup()


class QueueTests(IsolatedTest):
    def test_legacy_import_is_idempotent_and_does_not_resume_unknown_processes(self):
        directory=self.root/'temp/training_status'
        directory.mkdir()
        (directory/'old.json').write_text('{"status":"running","progress":30}')
        store.import_legacy_statuses()
        store.import_legacy_statuses()
        self.assertEqual(len(store.list_tasks()),1)
        self.assertEqual(store.get_task('old')['status'],'failed')

    def test_concurrent_claims_never_duplicate(self):
        for number in range(12):
            store.create_task(str(number), 'export', {'number': number})
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            tasks = list(pool.map(store.claim, [f'worker-{i}' for i in range(16)]))
        claimed = [task['task_id'] for task in tasks if task]
        self.assertEqual(len(claimed), 12)
        self.assertEqual(len(set(claimed)), 12)

    def test_status_is_fresh_and_survives_new_connection(self):
        store.create_task('task', 'training', {})
        store.update_task('task', 'running', 30, 'epoch 3')
        self.assertEqual(store.get_task('task')['progress'], 30)
        store.update_task('task', 'completed', 100, 'done', {'model': 'weights'})
        task = store.get_task('task')
        self.assertEqual(task['results'], {'model': 'weights'})
        self.assertTrue(task['created_at'])

    def test_cancellation_wins_over_concurrent_success(self):
        store.create_task('task', 'training', {})
        store.claim('worker')
        store.cancel('task')
        store.update_task('task', 'completed', 100)
        self.assertEqual(store.get_task('task')['status'], 'cancelling')
        store.update_task('task', 'cancelled')
        store.update_task('task', 'running')
        self.assertEqual(store.get_task('task')['status'], 'cancelled')

    def test_cancelled_pending_task_is_never_claimed(self):
        store.create_task('task', 'frames', {})
        store.cancel('task')
        self.assertIsNone(store.claim('worker'))

    def test_stale_worker_is_failed_but_live_worker_is_preserved(self):
        store.create_task('stale', 'training', {})
        store.claim('gone')
        store.create_task('live', 'training', {})
        store.claim('alive')
        store.heartbeat('alive')
        store.recover_stale()
        self.assertEqual(store.get_task('stale')['status'], 'failed')
        self.assertEqual(store.get_task('live')['status'], 'running')


class StorageTests(IsolatedTest):
    def test_root_and_traversal_are_rejected(self):
        for path in ('datasets', 'datasets/../../outside', str(self.root/'outside')):
            with self.subTest(path=path), self.assertRaises(HTTPException):
                paths.within(path, ('datasets',), must_exist=False)

    def test_model_alias_and_upload_path_resolution(self):
        (self.root/'models/custom.pt').write_bytes(b'model')
        self.assertEqual(paths.model_path('custom.pt'), str(self.root/'models/custom.pt'))
        self.assertEqual(paths.model_path('yolo11n.pt'), 'yolo11n.pt')
        (self.root/'yolov8n.pt').write_bytes(b'base-model')
        canonical = paths.model_path('yolov8n.pt')
        self.assertEqual(paths.model_path(canonical), canonical)
        outside = self.root/'outside/yolov8n.pt'
        outside.parent.mkdir(); outside.write_bytes(b'outside')
        with self.assertRaises(HTTPException):
            paths.model_path(str(outside))
        with self.assertRaises(HTTPException):
            paths.model_path('../secret.pt')

    def test_zip_traversal_and_decompression_limit(self):
        archive = self.root/'bad.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            stream.writestr('../outside.txt', 'bad')
        with self.assertRaises(HTTPException):
            paths.extract_zip(archive, self.root/'datasets/test')
        self.assertFalse((self.root/'outside.txt').exists())
        with zipfile.ZipFile(archive, 'w') as stream:
            stream.writestr('large.txt', '12345')
        with patch.dict(os.environ, {'MAX_EXTRACT_BYTES': '4'}), self.assertRaises(HTTPException):
            paths.extract_zip(archive, self.root/'datasets/test')

    def test_training_snapshot_preserves_source(self):
        import yaml
        from core.jobs import dataset_snapshot
        root = self.root/'datasets/example'
        (root/'train/labels').mkdir(parents=True)
        label = root/'train/labels/one.txt'
        label.write_text('0 0.5 0.5 0.2 0.2\n1 0.1 0.1 0.1 0.1\n')
        (root/'dataset.yaml').write_text(yaml.safe_dump({'path': str(root), 'train': 'train', 'val': 'val', 'names': ['a','b']}))
        before = label.read_bytes()
        destination, version = dataset_snapshot(str(root), 'test')
        (Path(destination)/'train/labels/one.txt').write_text('filtered')
        self.assertEqual(label.read_bytes(), before)
        self.assertEqual(len(version['sha256']), 64)
        config = yaml.safe_load((Path(destination)/'dataset.yaml').read_text())
        self.assertEqual(Path(config['path']), Path(destination).resolve())

    def test_snapshot_rejects_external_yaml_reference(self):
        from core.jobs import dataset_snapshot
        root = self.root/'datasets/example'
        root.mkdir()
        (root/'dataset.yaml').write_text('train: ../outside\n')
        with self.assertRaises(ValueError):
            dataset_snapshot(str(root), 'test')

    def test_stream_upload_limit(self):
        from utils.file_utils import FileManager
        with patch.dict(os.environ, {'MAX_UPLOAD_BYTES': '4'}), self.assertRaises(HTTPException):
            FileManager.copy_upload(io.BytesIO(b'12345'), io.BytesIO())


class DefaultPasswordTests(IsolatedTest):
    def test_generated_admin_password_and_existing_account_preserved(self):
        from fastapi import FastAPI
        from core.security import bootstrap, router, AccessMiddleware
        app = FastAPI(); app.include_router(router); app.add_middleware(AccessMiddleware)
        with patch.dict(os.environ, {'ADMIN_PASSWORD': ''}):
            bootstrap()
            password = (self.root/'state/admin-initial-password.txt').read_text(encoding='utf-8').splitlines()[1].split('：', 1)[1]
            with TestClient(app) as client:
                self.assertEqual(client.post('/auth/login', json={'username':'admin','password':password}).status_code, 200)
                with patch.dict(os.environ, {'ADMIN_PASSWORD': 'another-password'}):
                    bootstrap()
                self.assertEqual(client.post('/auth/login', json={'username':'admin','password':password}).status_code, 200)


class ApiTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        from yolo_api import app
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        super().tearDown()

    def login(self):
        response = self.client.post('/auth/login', json={'username':'admin','password':'test-only-password-123'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('HttpOnly', response.headers['set-cookie'])

    def test_anonymous_denied_and_health_public(self):
        self.assertEqual(self.client.get('/health').status_code, 200)
        self.assertEqual(self.client.get('/tasks').status_code, 401)
        self.assertEqual(self.client.get('/static/results/example.jpg').status_code, 401)

    def test_swagger_public_with_relative_schema_and_protected_business_routes(self):
        docs = self.client.get('/docs')
        self.assertEqual(docs.status_code, 200)
        self.assertIn("url: 'openapi.json'", docs.text)
        schema = self.client.get('/openapi.json')
        self.assertEqual(schema.status_code, 200)
        self.assertEqual(schema.json()['servers'][0]['url'], '.')
        self.assertEqual(self.client.get('/models').status_code, 401)

    def test_dataset_inventory_empty_and_names_survive_reload(self):
        self.login()
        self.assertEqual(self.client.get('/datasets').json()['datasets'],[])
        (self.root/'datasets/existing').mkdir()
        store.save_resource('dataset:existing','dataset',{'id':'existing','name':'Original name','path':'datasets/existing','created_at':store.now()})
        self.assertEqual(self.client.get('/datasets').json()['datasets'][0]['name'],'Original name')

    def test_video_upload_registers_source_and_cleans_failed_file(self):
        import cv2
        import numpy as np

        self.login()
        source = self.root / 'test.avi'
        writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*'MJPG'), 10, (64, 64))
        self.assertTrue(writer.isOpened())
        try:
            writer.write(np.zeros((64, 64, 3), dtype=np.uint8))
        finally:
            writer.release()
        content = source.read_bytes()
        upload = {'file': ('待检测.avi', content, 'video/x-msvideo')}
        response = self.client.post('/upload/video', files=upload)
        self.assertEqual(response.status_code, 200, response.text)
        video = response.json()['video_info']
        self.assertEqual(video['frame_count'], 1)
        self.assertEqual(store.get_resource(f"video:{video['id']}"), video)
        sources = self.client.get('/video/sources').json()['sources']
        self.assertIn(video['id'], {item['id'] for item in sources})

        with patch.object(store, 'save_resource', side_effect=OSError('test write failure')):
            failed = self.client.post('/upload/video', files=upload)
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(list((self.root/'static/videos').iterdir()), [self.root / video['path']])

    def test_annotation_catalog_persists_order_and_rejects_stale_edits(self):
        endpoint = '/annotation/classes'
        self.assertEqual(self.client.get(endpoint).status_code, 401)
        self.login()
        self.assertEqual(self.client.get(endpoint).json(), {'classes': None, 'revision': 0})
        names = ['board', 'barcode', '扎带']
        saved = self.client.put(endpoint, json={'classes': names, 'revision': 0})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()['revision'], 1)
        self.assertEqual(self.client.put(endpoint, json={'classes': ['stale'], 'revision': 0}).status_code, 409)
        duplicate = self.client.put(endpoint, json={'classes': ['band', ' band '], 'revision': 1})
        self.assertEqual(duplicate.status_code, 422, duplicate.text)
        self.assertEqual(self.client.post('/auth/users', json={
            'username': 'catalog-reader', 'password': 'reader-password-123', 'role': 'reader'}).status_code, 200)
        from yolo_api import app
        with TestClient(app) as other:
            self.assertEqual(other.post('/auth/login', json={
                'username': 'catalog-reader', 'password': 'reader-password-123'}).status_code, 200)
            self.assertEqual(other.get(endpoint).json()['classes'], names)
            self.assertEqual(other.put(endpoint, json={'classes': ['band'], 'revision': 1}).status_code, 403)

    def test_dataset_import_has_its_own_upload_limit(self):
        self.login()
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as stream:
            stream.writestr('dataset.yaml', 'names: [board]\ntrain: train/images\nval: val/images\n')
            for split in ('train', 'val'):
                stream.writestr(f'{split}/images/example.jpg', b'image')
                stream.writestr(f'{split}/labels/example.txt', '0 0.5 0.5 0.2 0.2\n')
        content = archive.getvalue()
        upload = {'file': ('labeled.ZIP', content, 'application/zip')}
        with patch.dict(os.environ, {'MAX_UPLOAD_BYTES': '4', 'MAX_DATASET_UPLOAD_BYTES': str(len(content))}):
            response = self.client.post('/upload/dataset', files=upload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['dataset_info']['name'], 'labeled')
        self.assertEqual(response.json()['dataset_info']['label_count'], 2)
        with patch.dict(os.environ, {'MAX_DATASET_UPLOAD_BYTES': str(len(content) - 1)}):
            denied = self.client.post('/upload/dataset', files=upload)
        self.assertEqual(denied.status_code, 413, denied.text)
        self.assertEqual(len(self.client.get('/datasets').json()['datasets']), 1)

    def test_dataset_limits_reflect_server_configuration(self):
        self.assertEqual(self.client.get('/datasets/limits').status_code, 401)
        self.login()
        with patch.dict(os.environ, {'MAX_DATASET_UPLOAD_BYTES':'8589934592', 'MAX_EXTRACT_BYTES':'32212254720', 'MAX_EXTRACT_ENTRIES':'300000'}):
            limits = self.client.get('/datasets/limits').json()
            self.assertEqual(limits['max_upload_bytes'], 8 * 1024**3)
            self.assertEqual(limits['max_extract_bytes'], 30 * 1024**3)
            self.assertEqual(limits['max_extract_entries'], 300000)

    def test_segmentation_dataset_import_retains_vertices_and_task(self):
        import yaml
        self.login()
        archive = io.BytesIO()
        labels = '0 0.100000 0.200000 0.800000 0.200000 0.500000 0.900000'
        with zipfile.ZipFile(archive, 'w') as stream:
            stream.writestr('dataset.yaml', 'task: segment\npath: .\nnames: [aircon]\ntrain: train/images\nval: val/images\n')
            stream.writestr('classes.txt', '0: aircon\n')
            for split in ('train', 'val'):
                stream.writestr(f'{split}/images/part.png', b'image')
                stream.writestr(f'{split}/labels/part.txt', labels)
        response = self.client.post('/upload/dataset', files={'file': ('segmentation.zip', archive.getvalue(), 'application/zip')})
        self.assertEqual(response.status_code, 200, response.text)
        folder = Path(response.json()['dataset_path'])
        config = yaml.safe_load((folder/'dataset.yaml').read_text(encoding='utf-8'))
        self.assertEqual(config['task'], 'segment')
        self.assertEqual(config['train'], 'train/images')
        self.assertEqual((folder/'train/labels/part.txt').read_text(), labels)

    def test_active_task_protects_dataset_and_model(self):
        self.login()
        dataset=self.root/'datasets/example'
        dataset.mkdir()
        model=self.root/'models/custom.pt'
        model.write_bytes(b'model')
        store.create_task('uses-resources','training',{'dataset_path':str(dataset),'training':{'model_name':str(model)}})
        self.assertEqual(self.client.delete('/datasets/example').status_code,409)
        self.assertEqual(self.client.delete('/models/custom.pt').status_code,409)
        self.assertTrue(model.exists())

    def test_websocket_auth_and_disconnect_cleanup(self):
        from starlette.websockets import WebSocketDisconnect
        from core import runtime
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect('/ws/realtime/anonymous'):
                pass
        self.login()
        with self.client.websocket_connect('/ws/realtime/test-session') as socket:
            socket.send_json({'type':'get_stats'})
            self.assertEqual(socket.receive_json()['type'],'stats')
        self.assertNotIn('test-session',runtime.realtime_connections)

    def test_video_disconnect_completes_resource_cleanup(self):
        import time
        import numpy as np
        from core import runtime

        self.login()
        frame = np.zeros((16, 16, 3), dtype=np.uint8)
        def infer(image, model_path, config, session_id):
            runtime.inference_manager.sessions[session_id] = MagicMock()
            return {'detections': [], 'detections_count': 0, 'annotated_image': image,
                    'inference_time': 1, 'timestamp': time.time()}
        with patch('core.runtime.process_realtime_frame', side_effect=infer):
            for index in range(2):
                sid = f'cleanup-video-{index}'
                capture = MagicMock()
                capture.read.return_value = (True, frame)
                capture.release.side_effect = lambda: time.sleep(.03)
                with patch.object(runtime.video_processor, 'create_capture', return_value=capture):
                    with self.client.websocket_connect('/ws/realtime/' + sid) as socket:
                        socket.send_json({'type': 'start_server_stream', 'config': {
                            'source_type': 'file', 'source_url': 'static/videos/test.mp4'}})
                        for _ in range(3):
                            if socket.receive_json()['type'] == 'inference_result':
                                break
                        else:
                            self.fail('No video frame returned')
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline and (
                        sid in runtime.video_processor.captures or sid in runtime.inference_manager.sessions
                    ):
                        time.sleep(.01)
                    self.assertNotIn(sid, runtime.video_processor.captures)
                    self.assertNotIn(sid, runtime.inference_manager.sessions)
                    self.assertNotIn(sid, runtime.stream_tasks)
                    capture.release.assert_called_once()

    def test_login_logout_and_cross_origin_denial(self):
        self.login()
        self.assertEqual(self.client.get('/auth/me').json()['role'], 'admin')
        self.assertEqual(self.client.post('/stop/test', headers={'origin':'https://outside.example'}).status_code,403)
        self.assertEqual(self.client.post('/auth/logout').status_code,200)
        self.assertEqual(self.client.get('/tasks').status_code,401)

    def test_reader_cannot_submit_tasks_and_can_logout(self):
        self.login()
        result = self.client.post('/auth/users', json={'username':'viewer','password':'viewer-password-123','role':'reader'})
        self.assertEqual(result.status_code,200)
        self.client.post('/auth/logout')
        self.client.post('/auth/login',json={'username':'viewer','password':'viewer-password-123'})
        self.assertEqual(self.client.get('/tasks').status_code,200)
        self.assertEqual(self.client.post('/stop/none').status_code,403)
        self.assertEqual(self.client.post('/auth/logout').status_code,200)

    def test_automatic_export_requires_export_permission(self):
        self.login()
        role = self.client.post('/system/roles', json={'name': '仅训练', 'permissions': ['VisionTrain'], 'menu_ids': []}).json()['id']
        self.assertEqual(self.client.post('/system/users', json={
            'username': 'train-only', 'display_name': '仅训练', 'password': 'training-only-password', 'roles': [role]}).status_code, 201)
        from yolo_api import app
        with TestClient(app) as other:
            self.assertEqual(other.post('/auth/login', json={'username': 'train-only', 'password': 'training-only-password'}).status_code, 200)
            self.assertEqual(other.post('/train', json={'auto_export_onnx': True}).status_code, 403)
            # 不导出时通过身份授权，继续由业务接口校验实际数据集。
            self.assertEqual(other.post('/train', json={'auto_export_onnx': False}).status_code, 400)

    def test_queue_training_and_cancel_real_state(self):
        self.login()
        dataset=self.root/'datasets/example'
        (dataset/'train/images').mkdir(parents=True)
        (dataset/'train/labels').mkdir()
        params={'dataset_path':str(dataset)}
        missing_labels=self.client.post('/train',params=params,json={'class_names':['band']})
        self.assertEqual(missing_labels.status_code,422,missing_labels.text)
        self.assertIn('没有目标标注',missing_labels.json()['detail'])
        (dataset/'train/labels/sample.txt').write_text('0 0.5 0.5 0.3 0.3\n')
        missing_classes=self.client.post('/train',params=params,json={'class_names':['band']})
        self.assertEqual(missing_classes.status_code,422,missing_classes.text)
        self.assertIn('缺少类别映射',missing_classes.json()['detail'])
        self.assertEqual(self.client.get('/tasks').json()['tasks'],[])
        (dataset/'classes.txt').write_text('0: band\n')
        response=self.client.post('/train',params={'dataset_path':str(dataset)},json={'project_name':'same'})
        self.assertEqual(response.status_code,200,response.text)
        task_id=response.json()['task_id']
        self.assertEqual(self.client.get('/status/'+task_id).json()['status'],'pending')
        self.assertEqual(self.client.post('/stop/'+task_id).json()['status'],'cancelled')
        self.assertEqual(self.client.get('/tasks').json()['tasks'][0]['status'],'cancelled')

    def test_background_images_need_explicit_confirmation_and_options_are_queued(self):
        from PIL import Image
        self.login()
        root=self.root/'datasets/review'
        for kind in ('images','labels'): (root/'train'/kind).mkdir(parents=True)
        (root/'classes.txt').write_text('part')
        for name in ('positive','unknown'):
            Image.new('RGB',(32,32)).save(root/f'train/images/{name}.jpg')
        (root/'train/labels/positive.txt').write_text('0 .5 .5 .2 .2')
        (root/'train/labels/unknown.txt').write_text('')
        params={'dataset_id':'review'}
        config={'auto_export_onnx':False,'patience':30,'horizontal_flip':0,'mosaic':.2}
        denied=self.client.post('/train',params=params,json=config)
        self.assertEqual(denied.status_code,422,denied.text)
        self.assertIn('空标签',denied.json()['detail'])
        allowed=self.client.post('/train',params=params,json={**config,'backgrounds_confirmed':True})
        self.assertEqual(allowed.status_code,200,allowed.text)
        task=store.get_task(allowed.json()['task_id'])
        self.assertEqual(task['config']['training']['patience'],30)
        self.assertEqual(task['config']['training']['horizontal_flip'],0)
        audit=self.client.get('/datasets/review/audit')
        self.assertEqual(audit.json()['empty_images'],1)
        (root/'review_manifest.json').write_text('{"review_required":true}')
        candidate=self.client.post('/train',params=params,json={**config,'backgrounds_confirmed':True})
        self.assertEqual(candidate.status_code,422)
        self.assertIn('派生候选',candidate.json()['detail'])

    def test_unsafe_and_invalid_inputs_are_4xx(self):
        self.login()
        self.assertEqual(self.client.post('/train',params={'dataset_path':'../outside'},json={}).status_code,400)
        self.assertEqual(self.client.post('/train',params={'dataset_path':'datasets/example'},json={'epochs':0}).status_code,422)
        response=self.client.post('/models/upload',files={'file':('../bad.pt',b'bad','application/octet-stream')})
        self.assertEqual(response.status_code,400,response.text)
        self.assertEqual(self.client.get('/download/model/package.json').status_code,400)

    def test_export_submits_without_loading_model(self):
        self.login()
        (self.root/'models/custom.pt').write_bytes(b'placeholder')
        result=self.client.post('/export',params={'model_path':'custom.pt'},json={'format':'onnx'})
        self.assertEqual(result.status_code,202,result.text)
        self.assertEqual(store.get_task(result.json()['task_id'])['kind'],'export')

    def test_prediction_parameters_reach_model(self):
        self.login()
        from core import runtime
        trainer=MagicMock()
        trainer.predict.return_value=[]
        with patch.object(runtime.inference_manager,'get_or_load_model',return_value=trainer):
            result=self.client.post('/predict',params={'confidence':0.67,'iou_threshold':0.42,'max_detections':23,'save_results':'false'},files={'file':('a.jpg',b'image','image/jpeg')})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(trainer.predict.call_args.kwargs['conf'],0.67)
        self.assertEqual(trainer.predict.call_args.kwargs['max_det'],23)
        self.assertFalse(trainer.predict.call_args.kwargs['save_results'])

    def test_audit_and_readiness(self):
        self.login()
        self.client.post('/stop/missing')
        self.assertTrue(any(row['resource']=='/stop/missing' for row in self.client.get('/auth/audit').json()))
        self.assertEqual(self.client.get('/ready').status_code,503)
        store.heartbeat('test-worker')
        self.assertEqual(self.client.get('/ready').status_code,200)


class InferenceTests(IsolatedTest):
    def test_concurrent_capture_cleanup_releases_once(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from utils.video_utils import VideoProcessor

        processor = VideoProcessor()
        entered, finish = threading.Event(), threading.Event()
        capture = MagicMock()
        def release():
            entered.set()
            self.assertTrue(finish.wait(3))
        capture.release.side_effect = release
        processor.register_capture('cleanup', capture)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(processor.cleanup_capture, 'cleanup')
            try:
                self.assertTrue(entered.wait(3))
                pool.submit(processor.cleanup_capture, 'cleanup').result(timeout=2)
            finally:
                finish.set()
            first.result(timeout=3)
        capture.release.assert_called_once()
        self.assertIsNone(processor.get_capture('cleanup'))

    def test_failed_capture_open_releases_handle(self):
        from utils.video_utils import VideoProcessor
        with patch('utils.video_utils.cv2.VideoCapture') as factory:
            factory.return_value.isOpened.return_value = False
            self.assertIsNone(VideoProcessor().create_capture('webcam'))
            factory.return_value.release.assert_called_once()

    def test_realtime_detection_is_default_and_tracking_is_optional(self):
        import numpy as np
        from core.runtime import process_realtime_frame
        from core.schemas import RealtimeConfig

        frame = np.zeros((8, 8, 3), dtype=np.uint8)
        with patch('core.runtime.inference_manager.get_or_load_model') as load:
            trainer = load.return_value
            trainer.predict.return_value = []
            trainer.track.return_value = []
            for config in (RealtimeConfig(), RealtimeConfig(inference_mode='track')):
                result = process_realtime_frame(frame, config.model_path, config, 'video')
                self.assertNotIn('error', result)
            trainer.predict.assert_called_once()
            self.assertFalse(trainer.predict.call_args.kwargs['save_results'])
            trainer.track.assert_called_once()

    def test_video_rewind_resets_only_tracking_session(self):
        import numpy as np
        from core.runtime import get_frame_from_source
        from core.schemas import RealtimeConfig

        frame = np.zeros((8, 8, 3), dtype=np.uint8)
        on_loop = MagicMock()
        with (
            patch('core.runtime.video_processor') as processor,
            patch('core.runtime.inference_manager.reset_tracking') as reset,
        ):
            for mode in ('detect', 'track'):
                processor.read_frame.side_effect = [None, frame]
                self.assertIs(get_frame_from_source(
                    'video', RealtimeConfig(source_type='file', inference_mode=mode), on_loop), frame)
            self.assertEqual(processor.reset_to_start.call_count, 2)
            reset.assert_called_once_with('video')
            on_loop.assert_called_once_with()

    def test_sessions_have_independent_trackers(self):
        from utils.inference_utils import InferenceManager
        manager=InferenceManager()
        with patch('utils.inference_utils.YOLOTrainer') as trainer:
            trainer.side_effect=lambda model_name: MagicMock(model_name=model_name)
            one=manager.get_or_load_model('yolo11n.pt','one')
            two=manager.get_or_load_model('yolo11n.pt','two')
            self.assertIsNot(one,two)
            self.assertIs(one,manager.get_or_load_model('yolo11n.pt','one'))
            with self.assertRaises(HTTPException):
                manager.invalidate('yolo11n.pt')
            manager.release_session('one')
            self.assertNotIn('one',manager.sessions)

    def test_model_lru_has_a_limit(self):
        from utils.inference_utils import InferenceManager
        manager=InferenceManager()
        manager.max_models=1
        with patch('utils.inference_utils.YOLOTrainer') as trainer:
            trainer.side_effect=lambda model_name: MagicMock(model_name=model_name)
            manager.get_or_load_model('yolo11n.pt')
            manager.get_or_load_model('yolov8n.pt')
        self.assertEqual(len(manager.models_cache),1)
        self.assertIn('yolov8n.pt',manager.models_cache)


if __name__ == '__main__':
    unittest.main()
