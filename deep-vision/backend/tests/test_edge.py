"""Workcell contract tests use isolated SQLite/files and a real ASGI API."""
import hashlib
import io
import json
import logging
import os
import tempfile
import unittest
import uuid
import socket
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import patch

import onnx
from onnx import TensorProto, helper
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from core import paths, store
from core import identity
from core.security import AccessMiddleware, bootstrap, router as auth_router, password_hash
from routers.edge import router
from routers.edge_plans import router as plan_router


class EdgeTests(unittest.TestCase):
    PLAN_SPEC = {"name": "螺丝工位", "image_width": 64, "image_height": 48, "confidence": .5,
                 "iou_threshold": .45, "reference_x": 0, "reference_y": 0,
                 "match_threshold": .85, "angle_range": 10,
                 "regions": [{"name": "S01", "label": "screw", "x": 0, "y": 0,
                              "width": 24, "height": 24, "expected_count": 1}]}

    def setUp(self):
        logging.getLogger('httpx').setLevel(logging.WARNING)
        logging.getLogger('requests').setLevel(logging.WARNING)
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.previous = Path.cwd()
        os.chdir(self.root)
        self.env = patch.dict(os.environ, {'DATABASE_PATH': str(self.root/'state/test.db'), 'ADMIN_PASSWORD': 'edge-test-password'})
        self.env.start()
        self.base = patch.object(paths, 'BASE', self.root)
        self.base.start()
        bootstrap()
        with store.connection() as db:
            identity.insert_user(db, 'labeler', 'labeler', password_hash('labeler-password'), ['operator'])
            identity.insert_user(db, 'reader', 'reader', password_hash('reader-password'), ['reader'])
        self.app = FastAPI()
        self.app.add_middleware(AccessMiddleware)
        self.app.include_router(auth_router)
        self.app.include_router(router)
        self.app.include_router(plan_router)
        self.admin = TestClient(self.app)
        self.assertEqual(self.admin.post('/auth/login', json={'username': 'admin', 'password': 'edge-test-password'}).status_code, 200)
        self.labeler = TestClient(self.app)
        self.assertEqual(self.labeler.post('/auth/login', json={'username': 'labeler', 'password': 'labeler-password'}).status_code, 200)
        self.device = self.admin.post('/edge/devices', json={'name': '空调 一线-外观01', 'product': 'AC-A', 'station': 'S01'}).json()
        self.machine = TestClient(self.app, headers={'Authorization': 'Bearer ' + self.device['token']})

    def tearDown(self):
        self.admin.close(); self.labeler.close(); self.machine.close()
        self.base.stop(); self.env.stop()
        os.chdir(self.previous)
        self.temp.cleanup()

    def make_release(self, version='1', output_shape=None):
        directory = self.root/'exports'/uuid.uuid4().hex
        directory.mkdir(parents=True)
        target = directory/'model.onnx'
        output_shape = output_shape or [1, 5, 1]
        tensor = helper.make_tensor('constant', TensorProto.FLOAT, output_shape, [0.] * (output_shape[1]*output_shape[2]))
        graph = helper.make_graph([helper.make_node('Constant', [], ['output0'], value=tensor)], 'test',
                                  [helper.make_tensor_value_info('images', TensorProto.FLOAT, [1, 3, 640, 640])],
                                  [helper.make_tensor_value_info('output0', TensorProto.FLOAT, output_shape)])
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 17)], ir_version=9)
        helper.set_model_props(model, {'task': 'detect', 'names': "{0: 'screw'}", 'version': '8.4.0',
                                       'description': 'Ultralytics YOLOv8n model'})
        onnx.save(model, target)
        task_id = uuid.uuid4().hex
        store.create_task(task_id, 'export', {'config': {'format': 'onnx'}})
        store.update_task(task_id, 'completed')
        store.save_resource('export:' + task_id, 'export', {'path': str(target)})
        return self.admin.post('/edge/releases', json={'export_task_id': task_id, 'name': 'screws', 'version': version,
            'product': 'AC-A', 'station': 'S01', 'evaluation_note': 'Validated on held-out examples before workcell trial.'})

    def sample(self, record_id=None, product_code='AC001', color='white', verdict='NG'):
        image = io.BytesIO()
        Image.new('RGB', (64, 48), color).save(image, format='PNG')
        meta = {'record_id': record_id or uuid.uuid4().hex, 'product': 'AC-A', 'station': 'S01', 'product_code': product_code,
                'captured_at': '2026-11-06T08:00:00Z', 'verdict': verdict, 'recipe_id': uuid.uuid4().hex,
                'recipe_version': 1, 'recipe_hash': 'a'*64, 'width': 64, 'height': 48,
                'coordinate_space': 'original-pixels', 'model_labels': ['screw'],
                'predictions': [{'class_id': 0, 'label': 'screw', 'confidence': .8, 'x': 10, 'y': 10, 'width': 20, 'height': 20}],
                'recipe': {'model_labels': ['screw']}}
        return meta, image.getvalue()

    def ingest(self, meta, image):
        return self.machine.post('/edge/device/samples', data={'metadata': json.dumps(meta)}, files={'image': ('raw.png', image, 'image/png')})

    def annotate(self, sample_id, revision=0, boxes=None, user=None):
        return (user or self.labeler).put(f'/edge/samples/{sample_id}/annotation', json={
            'revision': revision, 'classes': ['screw'], 'boxes': boxes or [], 'reason': 'correct', 'submit': True})

    def test_custom_device_name_is_identity_and_credentials_remain_required(self):
        self.assertEqual(self.device['id'], '空调 一线-外观01')
        self.assertEqual(self.device['connection_id'], self.device['id'])
        self.assertEqual(self.machine.get('/edge/device/sync').json()['connection_id'], self.device['id'])
        self.assertEqual(self.admin.get('/edge/devices').json()[0]['connection_id'], self.device['id'])
        anonymous = TestClient(self.app)
        with anonymous:
            self.assertEqual(anonymous.get('/edge/device/sync', params={'device_id': self.device['id']}).status_code, 401)
        response = self.admin.post('/edge/devices', json={'name': '  AC-Line_02  ', 'product': 'AC-A', 'station': 'S01'})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['id'], 'AC-Line_02')
        self.assertEqual(self.admin.post('/edge/devices', json={'name': 'ac-line_02', 'product': 'AC-A', 'station': 'S01'}).status_code, 409)
        for name in ('', '   ', '..', 'A/B', 'A\\B', 'A?B', 'A#B', 'A%B', 'A\nB', 'A'*101):
            with self.subTest(name=name):
                self.assertEqual(self.admin.post('/edge/devices', json={'name': name, 'product': 'AC-A', 'station': 'S01'}).status_code, 422)

    def test_legacy_guid_supports_unique_name_without_changing_references(self):
        old_id = uuid.uuid4().hex
        with store.connection() as db:
            db.execute('UPDATE edge_devices SET id=? WHERE id=?', (old_id, self.device['id']))
        result = self.machine.get('/edge/device/sync').json()
        self.assertEqual(result['device_id'], old_id)
        self.assertEqual(result['connection_id'], self.device['name'])
        for name in (self.device['name'], old_id):
            self.assertEqual(self.admin.post('/edge/devices', json={'name': name, 'product': 'AC-A', 'station': 'S01'}).status_code, 409)
        # 模拟升级前允许重复名称的数据；不向任一工位提供有歧义的连接别名。
        with store.connection() as db:
            db.execute('INSERT INTO edge_devices(id,name,product,station,token_hash) VALUES(?,?,?,?,?)',
                       (uuid.uuid4().hex, self.device['name'], 'AC-A', 'S01', 'legacy-other-token'))
        self.assertEqual(self.machine.get('/edge/device/sync').json()['connection_id'], old_id)
        self.assertTrue(all(row['connection_id'] == row['id'] for row in self.admin.get('/edge/devices').json()))

    def test_custom_name_credential_rotation_and_disable(self):
        path = '/edge/devices/' + self.device['id']
        self.assertEqual(self.admin.post(path + '/enabled', json={'enabled': False}).status_code, 200)
        self.assertEqual(self.machine.get('/edge/device/sync').status_code, 401)
        self.assertEqual(self.admin.post(path + '/enabled', json={'enabled': True}).status_code, 200)
        rotated = self.admin.post(path + '/credential')
        self.assertEqual(rotated.status_code, 200)
        self.assertEqual(self.machine.get('/edge/device/sync').status_code, 401)
        with TestClient(self.app, headers={'Authorization': 'Bearer ' + rotated.json()['token']}) as machine:
            self.assertEqual(machine.get('/edge/device/sync').json()['device_id'], self.device['id'])

    def test_device_identity_scope_revocation_and_cookie_isolation(self):
        self.assertEqual(self.machine.get('/edge/device/sync').json()['device_id'], self.device['id'])
        self.assertEqual(self.machine.get('/edge/samples').status_code, 401)
        self.assertEqual(self.machine.post('/edge/devices', json={}).status_code, 401)
        self.assertEqual(self.admin.get('/edge/device/sync').status_code, 401)
        self.admin.post(f"/edge/devices/{self.device['id']}/credential")
        self.assertEqual(self.machine.get('/edge/device/sync').status_code, 401)

    def test_delete_device_requires_admin_and_rejects_future_operations(self):
        path = '/edge/devices/' + self.device['id']
        self.assertEqual(self.labeler.delete(path).status_code, 403)
        self.assertEqual(self.machine.delete(path).status_code, 401)
        self.assertEqual(self.machine.get('/edge/device/sync').status_code, 200)
        self.assertEqual(self.admin.delete(path).status_code, 200)
        self.assertEqual(self.admin.get('/edge/devices').json(), [])
        self.assertEqual(self.machine.get('/edge/device/sync').status_code, 401)
        self.assertEqual(self.admin.post(path + '/enabled', json={'enabled': True}).status_code, 404)
        self.assertEqual(self.admin.post(path + '/credential').status_code, 404)
        self.assertEqual(self.admin.post(path + '/assignment', json={'release_id': None}).status_code, 404)
        self.assertEqual(self.admin.post(path + '/plan-assignment', json={'plan_id': uuid.uuid4().hex}).status_code, 404)
        self.assertEqual(self.admin.delete(path).status_code, 200)
        self.assertEqual(self.admin.delete('/edge/devices/missing-workcell').status_code, 404)
        # 删除后保留连接身份，禁止新设备误继承旧记录及离线队列。
        recreated = self.admin.post('/edge/devices', json={'name': self.device['name'], 'product': 'AC-A', 'station': 'S01'})
        self.assertEqual(recreated.status_code, 409)
        with store.connection() as db:
            deletion = db.execute('SELECT * FROM edge_device_deletions WHERE device_id=?', (self.device['id'],)).fetchone()
            self.assertEqual(deletion['deleted_by'], 'admin')
            stamp = deletion['deleted_at']
            # 即使异常数据把 enabled 改回 1，归档状态仍不能被凭证绕过。
            db.execute('UPDATE edge_devices SET enabled=1 WHERE id=?', (self.device['id'],))
        self.assertEqual(self.machine.get('/edge/device/sync').status_code, 401)
        self.assertEqual(self.admin.delete(path).status_code, 200)
        with store.connection() as db:
            self.assertEqual(db.execute('SELECT deleted_at FROM edge_device_deletions').fetchone()[0], stamp)

    def test_delete_device_retains_samples_plan_history_and_other_workcells(self):
        published = self.make_release().json()
        path = '/edge/devices/' + self.device['id']
        self.assertEqual(self.admin.post(path + '/assignment', json={'release_id': published['id']}).status_code, 200)
        draft = self.machine.post('/edge/device/plans/drafts', json=self.PLAN_SPEC).json()
        self.assertEqual(self.admin.post(f"/edge/plans/{draft['id']}/publish", json={
            'release_id': published['id'], 'version': '1', 'note': 'Delete workcell history fixture'}).status_code, 200)
        assignment = self.admin.post(path + '/plan-assignment', json={'plan_id': draft['id']}).json()
        meta, image = self.sample()
        sample = self.ingest(meta, image)
        self.assertEqual(sample.status_code, 200, sample.text)
        before_samples = self.admin.get('/edge/samples').json()
        before_events = self.admin.get(f"/edge/plan-deployments/{assignment['id']}/events").json()
        other = self.admin.post('/edge/devices', json={'name': '另一个工位', 'product': 'AC-A', 'station': 'S01'}).json()
        self.assertEqual(self.admin.delete(path).status_code, 200)
        self.assertEqual([row['id'] for row in self.admin.get('/edge/devices').json()], [other['id']])
        with TestClient(self.app, headers={'Authorization': 'Bearer ' + other['token']}) as machine:
            self.assertEqual(machine.get('/edge/device/sync').status_code, 200)
        self.assertEqual(self.admin.get('/edge/samples').json(), before_samples)
        sample_id = before_samples[0]['id']
        self.assertEqual(self.admin.get(f'/edge/samples/{sample_id}/image').content, image)
        self.assertEqual(self.admin.get(f"/edge/plan-deployments/{assignment['id']}/events").json(), before_events)
        task = self.admin.get('/edge/plan-deployments').json()[0]
        self.assertEqual(task['id'], assignment['id'])
        self.assertTrue(task['device_deleted'])
        self.assertFalse(task['is_desired'])
        self.assertFalse(task['is_active'])
        self.assertEqual(task['device_name'], self.device['name'])
        self.assertEqual(len(self.admin.get('/edge/releases').json()), 1)
        with store.connection() as db:
            device = db.execute('SELECT * FROM edge_devices WHERE id=?', (self.device['id'],)).fetchone()
            self.assertEqual(device['enabled'], 0)
            self.assertIsNone(device['desired_release'])
            self.assertIsNone(device['active_release'])

    def test_existing_trained_model_can_be_exported_and_assigned_without_retraining(self):
        from core.training_delivery import publish_training_onnx
        fixture = self.make_release().json()
        artifact = store.get_resource('export:' + fixture['export_task_id'])['path']
        weight = self.root/'runs/train/existing/weights/best.pt'
        weight.parent.mkdir(parents=True)
        weight.write_bytes(b'existing-weights-fixture')
        url = f"/edge/devices/{self.device['id']}/model-source"
        data = {'model_path': str(weight), 'name': '现有外观模型'}
        self.assertEqual(self.labeler.post(url, json=data).status_code, 403)
        response = self.admin.post(url, json=data)
        self.assertEqual(response.status_code, 202, response.text)
        task = store.get_task(response.json()['task_id'])
        self.assertEqual(task['kind'], 'export')
        self.assertEqual(task['config']['delivery']['product'], 'AC-A')
        self.assertEqual(self.admin.get('/edge/devices').json()[0]['delivery_request_id'], task['task_id'])
        release = publish_training_onnx(task['config'], task['task_id'], artifact)
        self.assertEqual(self.machine.get('/edge/device/sync').json()['release']['id'], release['id'])
        self.assertEqual(self.machine.get(f"/edge/device/releases/{release['id']}/model").status_code, 200)
        self.assertEqual(sum(t['kind'] == 'training' for t in store.list_tasks()), 0)

    def test_training_route_freezes_delivery_scope_and_requires_publish_permission(self):
        from routers.training import router as training_router
        self.app.include_router(training_router)
        with patch('routers.training.training_dataset_issue', return_value=None), \
             patch('routers.training.within', return_value=self.root/'datasets/example'), \
             patch('routers.training.resolve_model', return_value='yolov8n.pt'):
            payload = {'model_name': 'yolov8n.pt', 'project_name': '空调检测', 'delivery_device_id': self.device['id']}
            result = self.admin.post('/train', json=payload, params={'dataset_id': 'example'})
            self.assertEqual(result.status_code, 200, result.text)
            task = store.get_task(result.json()['task_id'])
            self.assertEqual(task['config']['delivery'], {'device_id': self.device['id'],
                             'product': 'AC-A', 'station': 'S01', 'name': '空调检测'})
            with store.connection() as db:
                self.assertEqual(db.execute('SELECT request_id FROM edge_model_delivery_requests').fetchone()[0], task['task_id'])
            self.assertEqual(self.labeler.post('/train', json=payload, params={'dataset_id': 'example'}).status_code, 403)
            self.assertEqual(self.admin.post('/train', json={**payload, 'auto_export_onnx': False}, params={'dataset_id': 'example'}).status_code, 422)

    def test_training_onnx_queue_and_automatic_delivery(self):
        from core.training_delivery import enqueue_onnx, publish_training_onnx
        fixture = self.make_release().json()
        artifact = store.get_resource('export:' + fixture['export_task_id'])['path']
        training_id = uuid.uuid4().hex
        delivery = {'device_id': self.device['id'], 'product': 'AC-A', 'station': 'S01', 'name': '空调外观模型'}
        store.create_task(training_id, 'training', {'delivery': delivery}, 'admin')
        store.update_task(training_id, 'completed', 100, 'PT ready')
        with store.connection() as db:
            db.execute('INSERT INTO edge_model_delivery_requests VALUES(?,?,?)', (self.device['id'], training_id, store.now()))
        export_id = enqueue_onnx(training_id, 'runs/train/example/weights/best.pt', 640)
        payload = store.get_task(export_id)['config']
        self.assertEqual(payload['training_task_id'], training_id)
        self.assertEqual(payload['config'], {'format': 'onnx', 'img_size': 640, 'optimize': False, 'half_precision': False})
        release = publish_training_onnx(payload, export_id, artifact)
        result = self.machine.get('/edge/device/sync').json()
        self.assertEqual(result['release']['id'], release['id'])
        self.assertEqual(result['release']['product'], 'AC-A')
        self.assertEqual(result['release']['station'], 'S01')
        self.assertEqual(store.get_task(training_id)['status'], 'completed')
        self.assertEqual(self.machine.get(f"/edge/device/releases/{release['id']}/model").status_code, 200)
        self.assertIsNone(self.admin.get('/edge/devices').json()[0]['active_release'])
        # 新训练已经指定给同一工位：旧导出晚完成只能保留版本，不得覆盖新指定意图。
        with store.connection() as db:
            db.execute('UPDATE edge_model_delivery_requests SET request_id=?', ('newer-training',))
        old_id = uuid.uuid4().hex
        # 独立的旧训练使用自己的版本号，避免把同一个版本重复发布当成顺序测试。
        previous_id = uuid.uuid4().hex
        store.create_task(previous_id, 'training', {}, 'admin')
        store.update_task(previous_id, 'completed', 100)
        old_payload = {**payload, 'delivery': {**payload['delivery'], 'training_task_id': previous_id}}
        publish_training_onnx(old_payload, old_id, artifact)
        self.assertEqual(self.machine.get('/edge/device/sync').json()['release']['id'], release['id'])
        # 人工清空分配优先于尚未完成的自动下发任务。
        self.admin.post(f"/edge/devices/{self.device['id']}/assignment", json={'release_id': None})
        previous_id = uuid.uuid4().hex
        store.create_task(previous_id, 'training', {}, 'admin')
        store.update_task(previous_id, 'completed', 100)
        old_payload['delivery']['training_task_id'] = previous_id
        publish_training_onnx(old_payload, uuid.uuid4().hex, artifact)
        self.assertIsNone(self.machine.get('/edge/device/sync').json()['release'])

    def test_automatic_delivery_rejects_cancelled_training_and_deleted_workcell(self):
        from core.training_delivery import enqueue_onnx, publish_training_onnx
        fixture = self.make_release().json()
        artifact = store.get_resource('export:' + fixture['export_task_id'])['path']
        training_id = uuid.uuid4().hex
        delivery = {'device_id': self.device['id'], 'product': 'AC-A', 'station': 'S01', 'name': 'test'}
        store.create_task(training_id, 'training', {'delivery': delivery}, 'admin')
        store.cancel(training_id)
        with self.assertRaises(ValueError):
            enqueue_onnx(training_id, 'runs/train/best.pt', 640)
        payload = {'delivery': {**delivery, 'training_task_id': training_id}}
        with self.assertRaises(ValueError):
            publish_training_onnx(payload, uuid.uuid4().hex, artifact)
        training_id = uuid.uuid4().hex
        store.create_task(training_id, 'training', {'delivery': delivery}, 'admin')
        store.update_task(training_id, 'completed', 100)
        payload['delivery']['training_task_id'] = training_id
        self.admin.delete(f"/edge/devices/{self.device['id']}")
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as error:
            publish_training_onnx(payload, uuid.uuid4().hex, artifact)
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(len(self.admin.get('/edge/releases').json()), 1)

    def test_immutable_release_assignment_download_and_session(self):
        published = self.make_release()
        self.assertEqual(published.status_code, 201, published.text)
        release = published.json()
        self.assertEqual(self.make_release().status_code, 409)
        self.assertEqual(self.machine.get(f"/edge/device/releases/{release['id']}/model").status_code, 403)
        assigned = self.admin.post(f"/edge/devices/{self.device['id']}/assignment", json={'release_id': release['id']})
        self.assertEqual(assigned.status_code, 200)
        self.assertEqual(self.machine.get('/edge/device/sync').json()['release']['sha256'], release['sha256'])
        model = self.machine.get(f"/edge/device/releases/{release['id']}/model")
        self.assertEqual(hashlib.sha256(model.content).hexdigest(), release['sha256'])
        self.machine.post('/edge/device/report', json={'release_id': release['id'], 'state': 'validated'})
        self.machine.post('/edge/device/session', json={'active_release': release['id']})
        self.assertEqual(self.admin.get('/edge/devices').json()[0]['active_release'], release['id'])
        self.machine.post('/edge/device/session', json={'active_release': None})
        device = self.admin.get('/edge/devices').json()[0]
        self.assertIsNone(device['active_release'])
        self.assertEqual(json.loads(device['report'])['state'], 'validated')

    def test_plan_assignment_trial_activation_and_rollback(self):
        release = self.make_release().json()
        spec = self.PLAN_SPEC
        self.assertEqual(self.admin.post('/edge/device/plans/drafts', json=spec).status_code, 401)
        self.assertEqual(self.machine.post('/edge/device/plans/drafts', json={**spec, 'camera_ip': 'example'}).status_code, 422)
        incompatible = self.machine.post('/edge/device/plans/drafts', json={**spec, 'defect_labels': ['scratch']})
        self.assertEqual(incompatible.status_code, 201)
        self.assertEqual(self.admin.post(f"/edge/plans/{incompatible.json()['id']}/publish",
            json={'release_id': release['id'], 'version': '1', 'note': 'Incompatible'}).status_code, 422)

        def publish(version):
            draft = self.machine.post('/edge/device/plans/drafts', json=spec)
            self.assertEqual(draft.status_code, 201, draft.text)
            plan_id = draft.json()['id']
            body = {'release_id': release['id'], 'version': version, 'note': 'Reviewed'}
            self.assertEqual(self.labeler.post(f'/edge/plans/{plan_id}/publish', json=body).status_code, 403)
            self.assertEqual(self.admin.post(f'/edge/plans/{plan_id}/publish', json=body).status_code, 200)
            self.assertEqual(self.admin.post(f'/edge/plans/{plan_id}/publish', json=body).status_code, 409)
            return plan_id

        def assign(plan_id):
            result = self.admin.post(f"/edge/devices/{self.device['id']}/plan-assignment", json={'plan_id': plan_id})
            self.assertEqual(result.status_code, 201, result.text)
            return result.json()['id']

        def session(deployment_id, active_model=None):
            return self.machine.post('/edge/device/session',
                                     json={'active_release': active_model, 'active_plan_deployment': deployment_id})

        def stage(deployment_id, state):
            return self.machine.post(f'/edge/device/plan-deployments/{deployment_id}/stage', json={'state': state})

        first_plan = publish('1')
        first = assign(first_plan)
        self.assertEqual(self.machine.get('/edge/device/sync').json()['plan_deployment']['id'], first)
        self.assertEqual(stage(first, 'validated').status_code, 409)
        self.assertEqual(session(first, release['id']).status_code, 409)
        envelope = self.machine.get(f'/edge/device/plan-deployments/{first}/package').json()
        self.assertEqual(hashlib.sha256(envelope['package'].encode()).hexdigest(), envelope['sha256'])
        self.assertEqual(json.loads(envelope['package'])['spec']['regions'][0]['name'], 'S01')
        model = self.machine.get(f'/edge/device/plan-deployments/{first}/model')
        self.assertEqual(hashlib.sha256(model.content).hexdigest(), release['sha256'])
        self.assertEqual(stage(first, 'downloaded').status_code, 200)
        self.assertEqual(stage(first, 'validated').status_code, 200)
        self.assertEqual(session(first).status_code, 409)
        self.assertEqual(session(first, release['id']).status_code, 200)
        second = assign(publish('2'))
        self.assertEqual(stage(first, 'downloaded').status_code, 409)
        tasks = {row['id']: row for row in self.admin.get('/edge/plan-deployments').json()}
        self.assertTrue(tasks[first]['is_active'])
        self.assertTrue(tasks[second]['is_desired'])
        self.assertFalse(tasks[second]['is_active'])
        self.assertEqual(stage(second, 'failed').status_code, 200)
        rollback = assign(first_plan)
        self.assertNotEqual(rollback, first)
        self.assertEqual(stage(rollback, 'downloaded').status_code, 200)
        self.assertEqual(stage(rollback, 'validated').status_code, 200)
        self.assertEqual(session(rollback, release['id']).status_code, 200)
        self.assertEqual([event['state'] for event in self.admin.get(f'/edge/plan-deployments/{rollback}/events').json()],
                         ['pending', 'downloaded', 'validated', 'active'])

    def test_withdraw_release_protects_workcells_and_preserves_history(self):
        release = self.make_release().json()
        release_id = release['id']
        endpoint = f'/edge/releases/{release_id}/withdraw'
        assign = f"/edge/devices/{self.device['id']}/assignment"
        plan_assign = f"/edge/devices/{self.device['id']}/plan-assignment"
        self.assertEqual(self.labeler.post(endpoint).status_code, 403)
        self.assertEqual(self.admin.post(assign, json={'release_id': release_id}).status_code, 200)
        self.assertEqual(self.admin.post(endpoint).status_code, 409)
        self.assertEqual(self.machine.post('/edge/device/session', json={'active_release': release_id}).status_code, 200)
        self.assertEqual(self.admin.post(assign, json={'release_id': None}).status_code, 200)
        self.assertEqual(self.admin.post(endpoint).status_code, 409)
        self.assertEqual(self.machine.post('/edge/device/session', json={'active_release': None}).status_code, 200)

        def publish_plan(model, version):
            draft = self.machine.post('/edge/device/plans/drafts', json=self.PLAN_SPEC).json()['id']
            result = self.admin.post(f'/edge/plans/{draft}/publish',
                json={'release_id': model, 'version': version, 'note': 'Reviewed'})
            return draft, result.status_code

        old_plan, status = publish_plan(release_id, '1')
        self.assertEqual(status, 200)
        old_task = self.admin.post(plan_assign, json={'plan_id': old_plan})
        self.assertEqual(old_task.status_code, 201)
        self.assertEqual(self.admin.post(endpoint).status_code, 409)
        deployment_id = old_task.json()['id']
        for state in ('downloaded', 'validated'):
            self.assertEqual(self.machine.post(f'/edge/device/plan-deployments/{deployment_id}/stage',
                json={'state': state}).status_code, 200)
        self.assertEqual(self.machine.post('/edge/device/session', json={
            'active_release': release_id, 'active_plan_deployment': deployment_id}).status_code, 200)
        replacement = self.make_release('2').json()
        new_plan, status = publish_plan(replacement['id'], '2')
        self.assertEqual(status, 200)
        self.assertEqual(self.admin.post(plan_assign, json={'plan_id': new_plan}).status_code, 201)
        self.assertEqual(self.admin.post(endpoint).status_code, 409)
        self.assertEqual(self.machine.post('/edge/device/session', json={
            'active_release': None, 'active_plan_deployment': None}).status_code, 200)

        withdrawn = self.admin.post(endpoint)
        self.assertEqual(withdrawn.status_code, 200, withdrawn.text)
        self.assertEqual(self.admin.post(endpoint).json(), withdrawn.json())
        releases = {row['id']: row for row in self.admin.get('/edge/releases').json()}
        self.assertEqual(releases[release_id]['withdrawn_at'], withdrawn.json()['withdrawn_at'])
        self.assertEqual(releases[release_id]['sha256'], release['sha256'])
        self.assertIsNone(releases[replacement['id']]['withdrawn_at'])
        self.assertEqual(self.admin.post(assign, json={'release_id': release_id}).status_code, 409)
        self.assertEqual(self.admin.post(plan_assign, json={'plan_id': old_plan}).status_code, 409)
        self.assertEqual(publish_plan(release_id, '3')[1], 409)
        self.assertEqual(self.make_release().status_code, 409)
        self.assertEqual(self.admin.get(f'/edge/plans/{old_plan}').json()['release_id'], release_id)

    def test_delete_published_release_and_retry(self):
        release = self.make_release().json()
        endpoint = f"/edge/releases/{release['id']}"
        artifact = self.root / 'edge/releases' / release['id'] / 'model.onnx'
        source = Path(store.get_resource(f"export:{release['export_task_id']}")['path'])
        self.assertEqual(self.labeler.delete(endpoint).status_code, 403)
        self.assertEqual(self.admin.delete('/edge/releases/not-an-id').status_code, 400)
        with patch.object(Path, 'rename', side_effect=PermissionError('in use')):
            self.assertEqual(self.admin.delete(endpoint).status_code, 409)
        self.assertTrue(artifact.exists())
        self.assertEqual(len(self.admin.get('/edge/releases').json()), 1)
        self.assertEqual(self.admin.post(endpoint + '/withdraw').status_code, 200)
        self.assertEqual(self.admin.delete(endpoint).status_code, 200)
        self.assertEqual(self.admin.delete(endpoint).status_code, 200)
        self.assertFalse(artifact.exists())
        self.assertFalse(artifact.with_name('model.onnx.deleting').exists())
        self.assertTrue(source.exists())
        self.assertEqual(self.admin.get('/edge/releases').json(), [])

    def test_delete_release_protects_device_plan_and_samples(self):
        release = self.make_release().json()
        endpoint = f"/edge/releases/{release['id']}"
        assignment = f"/edge/devices/{self.device['id']}/assignment"
        self.assertEqual(self.admin.post(assignment, json={'release_id': release['id']}).status_code, 200)
        self.assertEqual(self.admin.delete(endpoint).status_code, 409)
        self.assertEqual(self.admin.post(assignment, json={'release_id': None}).status_code, 200)
        plan = self.machine.post('/edge/device/plans/drafts', json=self.PLAN_SPEC).json()
        self.assertEqual(self.admin.post(f"/edge/plans/{plan['id']}/publish", json={
            'release_id': release['id'], 'version': '1', 'note': 'Reviewed'}).status_code, 200)
        self.assertEqual(self.admin.delete(endpoint).status_code, 409)
        other = self.make_release('2').json()
        metadata, image = self.sample()
        metadata['release_id'] = other['id']
        self.assertEqual(self.ingest(metadata, image).status_code, 200)
        self.assertEqual(self.admin.delete(f"/edge/releases/{other['id']}").status_code, 409)
        self.assertEqual(len(self.admin.get('/edge/releases').json()), 2)

    def test_incompatible_model_is_not_published(self):
        result = self.make_release(output_shape=[1, 1, 6])
        self.assertEqual(result.status_code, 422)
        self.assertEqual(self.admin.get('/edge/releases').json(), [])

    def test_ingestion_idempotency_and_conflicting_retry(self):
        meta, image = self.sample()
        first = self.ingest(meta, image)
        self.assertEqual(first.status_code, 200, first.text)
        retry = self.ingest(meta, image).json()
        self.assertEqual(retry['id'], first.json()['id'])
        self.assertTrue(retry['duplicate'])
        meta['message'] = 'changed after first upload'
        self.assertEqual(self.ingest(meta, image).status_code, 409)
        self.assertEqual(len(self.admin.get('/edge/samples').json()), 1)

    def test_invalid_image_bounds_labels_and_wrong_workcell_rejected(self):
        meta, image = self.sample()
        self.assertEqual(self.ingest(meta, b'not-image').status_code, 422)
        meta['width'] = 65
        self.assertEqual(self.ingest(meta, image).status_code, 422)
        meta['width'] = 64; meta['predictions'][0]['width'] = 100
        self.assertEqual(self.ingest(meta, image).status_code, 422)
        meta['predictions'][0]['width'] = 20; meta['predictions'][0]['label'] = 'scratch'
        self.assertEqual(self.ingest(meta, image).status_code, 422)
        meta['station'] = 'other'
        self.assertEqual(self.ingest(meta, image).status_code, 409)

    def test_annotation_revision_review_and_truth_remain_separate(self):
        meta, image = self.sample()
        identity = self.ingest(meta, image).json()['id']
        self.assertEqual(self.annotate(identity).status_code, 200)
        self.assertEqual(self.annotate(identity).status_code, 409)
        review = self.admin.post(f'/edge/samples/{identity}/review', json={'revision': 1, 'approve': True})
        self.assertEqual(review.status_code, 200, review.text)
        sample = self.admin.get(f'/edge/samples/{identity}').json()
        self.assertEqual(sample['status'], 'approved')
        self.assertEqual(len(sample['metadata']['predictions']), 1)
        self.assertEqual(sample['labels'], [])  # Explicit reviewed empty-negative sample.
        self.assertEqual(self.annotate(identity, 1).status_code, 200)
        sample = self.admin.get(f'/edge/samples/{identity}').json()
        self.assertEqual(sample['status'], 'submitted')
        self.assertIsNone(sample['reviewer'])
        history = self.admin.get(f'/edge/samples/{identity}/revisions').json()
        self.assertEqual([r['status'] for r in history], ['approved', 'submitted'])

    def test_cannot_review_own_labels_or_train_unreviewed_data(self):
        meta, image = self.sample()
        identity = self.ingest(meta, image).json()['id']
        self.annotate(identity, user=self.admin)
        self.assertEqual(self.admin.post(f'/edge/samples/{identity}/review', json={'revision': 1, 'approve': True}).status_code, 409)
        self.assertEqual(self.admin.post('/edge/datasets', json={'name': 'no', 'sample_ids': [identity, identity]}).status_code, 409)

    def test_dataset_freezes_approved_revisions_and_prevents_split_leakage(self):
        ids = []
        for code, color in [('AC001', 'white'), ('AC001', 'red'), ('AC002', 'blue'), ('AC003', 'green')]:
            meta, image = self.sample(product_code=code, color=color)
            identity = self.ingest(meta, image).json()['id']; ids.append(identity)
            self.annotate(identity)
            self.admin.post(f'/edge/samples/{identity}/review', json={'revision': 1, 'approve': True})
        result = self.admin.post('/edge/datasets', json={'name': 'field-v1', 'sample_ids': ids})
        self.assertEqual(result.status_code, 201, result.text)
        frozen = result.json()
        entries = frozen['manifest']['samples']
        self.assertEqual(entries[0]['split'], entries[1]['split'])
        self.assertEqual({entry['split'] for entry in entries}, {'train', 'val'})
        root = self.root/frozen['dataset_path']
        self.assertEqual(len(list(root.rglob('*.txt'))), 4)
        self.assertTrue(all(not p.read_text() for p in root.rglob('*.txt')))
        self.annotate(ids[0], 1)
        self.assertEqual(json.loads((root/'field-manifest.json').read_text(encoding='utf-8'))['samples'][0]['revision'], 1)

    @unittest.skipUnless(os.getenv('EDGE_DOTNET_RUNNER'), 'optional real .NET wire-contract check')
    def test_real_dotnet_client_contract(self):
        import uvicorn
        published = self.make_release().json()
        self.admin.post(f"/edge/devices/{self.device['id']}/assignment", json={'release_id': published['id']})
        plan = self.machine.post('/edge/device/plans/drafts', json=self.PLAN_SPEC).json()
        published_plan = self.admin.post(f"/edge/plans/{plan['id']}/publish",
            json={'release_id': published['id'], 'version': '1', 'note': 'Wire contract fixture'})
        self.assertEqual(published_plan.status_code, 200, published_plan.text)
        assignment = self.admin.post(f"/edge/devices/{self.device['id']}/plan-assignment", json={'plan_id': plan['id']})
        self.assertEqual(assignment.status_code, 201, assignment.text)
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0)); listener.listen()
        address = f'http://127.0.0.1:{listener.getsockname()[1]}/'
        server = uvicorn.Server(uvicorn.Config(self.app, log_level='error'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertTrue(server.started)
            result = subprocess.run(['dotnet', os.environ['EDGE_DOTNET_RUNNER']], env={**os.environ,
                'EDGE_TEST_BASE_URL': address, 'EDGE_TEST_DEVICE_ID': self.device['id'], 'EDGE_TEST_TOKEN': self.device['token']},
                capture_output=True, text=True, encoding='utf-8', timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            samples = self.admin.get('/edge/samples').json()
            self.assertEqual(len(samples), 1)
            self.assertEqual(samples[0]['metadata']['predictions'][0]['x'], 10)
            self.assertEqual(samples[0]['metadata']['plan_id'], plan['id'])
            self.assertEqual(self.admin.get('/edge/devices').json()[0]['active_release'], published['id'])
            self.assertTrue(self.admin.get('/edge/plan-deployments').json()[0]['is_active'])
            self.assertEqual(len(self.admin.get('/edge/plans').json()), 2)
        finally:
            server.should_exit = True; thread.join(timeout=10); listener.close()


if __name__ == '__main__':
    unittest.main()
