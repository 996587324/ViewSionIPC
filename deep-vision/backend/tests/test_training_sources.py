"""真实 PT 起点与 API 入队回归；不运行现场训练，不使用生产数据库。"""
import json
import unittest
from pathlib import Path
from PIL import Image
from fastapi import HTTPException
from core import store
from core.training_sources import describe, snapshot, digest
from tests.test_visual_debug import VisualTests


class TrainingSourceTests(unittest.TestCase):
    setUp = VisualTests.setUp
    tearDown = VisualTests.tearDown

    def prepare(self):
        from routers.training import router
        self.client.app.include_router(router)
        from ultralytics import YOLO
        self.weight = Path('runs/train/parent/weights/board.pt')
        self.weight.parent.mkdir(parents=True)
        model = YOLO('yolov8n.yaml')
        model.model.names = {0: 'U', 1: 'V', 2: 'W'}
        model.save(self.weight)
        parent = store.create_task('parent', 'training', {'training': {'project_name': '电路板V2'}})
        store.update_task('parent', 'completed')
        store.save_resource('model:parent', 'model_version', {'model_path': str(self.weight.resolve()),
                            'training_config': parent['config']['training']})
        root = Path('datasets/board')
        for split in ('train','val'):
            (root/split/'images').mkdir(parents=True)
            (root/split/'labels').mkdir()
            Image.new('RGB',(64,64)).save(root/split/'images/a.png')
            (root/split/'labels/a.txt').write_text('0 .5 .5 .3 .3\n')
        (root/'dataset.yaml').write_text('names: [U, V, W]\ntrain: train/images\nval: val/images\n')
        self.payload = {'model_name': str(self.weight.resolve()), 'project_name': 'V3', 'auto_export_onnx':False}

    def test_registered_history_and_hash_are_frozen_in_new_task(self):
        self.prepare()
        items = self.client.get('/training/sources').json()['models']
        history = next(m for m in items if m['type']=='trained')
        self.assertEqual(history['source_training_id'], 'parent')
        self.assertEqual(history['display_name'], '电路板V2')
        check = self.client.get('/training/source-check', params={'model_name': history['value'], 'dataset_id':'board'})
        self.assertEqual(check.status_code,200,check.text)
        self.assertFalse(check.json()['classes_changed'])
        response=self.client.post('/train?dataset_id=board',json=self.payload)
        self.assertEqual(response.status_code,200,response.text)
        task=store.get_task(response.json()['task_id'])
        pinned=task['config']['training']['source_model']
        self.assertEqual(pinned['sha256'],digest(self.weight))
        self.assertEqual(pinned['parent_training_id'],'parent')
        copied,_=snapshot(pinned,task['task_id'])
        self.assertNotEqual(copied.resolve(),self.weight.resolve())
        self.assertEqual(digest(copied),digest(self.weight))
        self.assertEqual(store.get_task('parent')['status'],'completed')

    def test_class_number_change_requires_explicit_acknowledgement(self):
        self.prepare()
        Path('datasets/board/dataset.yaml').write_text('names: [V, U, W]\n')
        result=self.client.get('/training/source-check',params={'model_name':self.payload['model_name'],'dataset_id':'board'}).json()
        self.assertTrue(result['order_changed'])
        self.assertEqual(self.client.post('/train?dataset_id=board',json=self.payload).status_code,422)
        self.payload['allow_class_changes']=True
        response=self.client.post('/train?dataset_id=board',json=self.payload)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(store.get_task(response.json()['task_id'])['config']['training']['source_model']['dataset_labels'],['V','U','W'])

    def test_changed_deleted_onnx_and_unregistered_weights_are_rejected(self):
        self.prepare()
        source=describe(self.payload['model_name'])
        self.weight.write_bytes(self.weight.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError,'发生变化'): snapshot(source,'changed')
        self.weight.unlink()
        with self.assertRaises((HTTPException,ValueError)): snapshot(source,'deleted')
        with self.assertRaises(HTTPException): describe('exports/test.onnx')
        target=Path('runs/train/unregistered/weights/best.pt'); target.parent.mkdir(parents=True); target.write_bytes(b'pt')
        # A conventional best.pt is a listed legacy artifact, but invalid PT is rejected at load.
        with self.assertRaises(HTTPException): describe(str(target.resolve()))

    def test_training_permission_cannot_be_bypassed(self):
        self.prepare()
        self.assertEqual(self.reader.post('/train?dataset_id=board',json=self.payload).status_code,403)
