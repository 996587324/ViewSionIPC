"""标注草稿及原图的重载、账号隔离、并发覆盖与输入校验回归。"""
import copy
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from PIL import Image

from core.platform_auth import required_permission
from routers.annotation_workspace import router


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        settings = patch.dict(os.environ, {'DATABASE_PATH': str(Path(self.temp.name) / 'platform.db')})
        settings.start()
        self.addCleanup(settings.stop)
        self.client = self.new_client()
        self.addCleanup(self.client.close)
        image = io.BytesIO()
        Image.new('RGB', (32, 24), 'white').save(image, format='PNG')
        self.png = image.getvalue()

    def new_client(self):
        app = FastAPI()

        @app.middleware('http')
        async def fixture_identity(request, call_next):
            # 仅在测试中替换身份来源；生产接口从既有 AccessMiddleware 获得登录身份。
            identity = request.headers.get('x-test-user')
            if not identity:
                return JSONResponse({'detail': '请先登录'}, status_code=401)
            request.state.user = {'user_id': identity, 'username': request.headers.get('x-test-name', identity)}
            return await call_next(request)

        app.include_router(router)
        return TestClient(app)

    def upload(self, user='alice'):
        response = self.client.post('/annotation/workspace/images', headers={'x-test-user': user},
                                    files={'file': ('sample.png', self.png, 'image/png')})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def payload(self, asset):
        return {
            'revision': 0, 'classes': ['screw', 'scratch'],
            'images': [{'asset_id': asset['id'], 'name': 'sample.png', 'annotations': [
                {'class': 0, 'x': .1, 'y': .2, 'width': .2, 'height': .3},
                {'class': 1, 'type': 'polygon', 'points': [{'x': .2, 'y': .2}, {'x': .5, 'y': .3}, {'x': .3, 'y': .6}]}
            ], 'frame_index': 5, 'timestamp': .5}],
            'current_image_id': asset['id'], 'current_class': 1, 'tool': 'polygon',
            'selected_annotation': 1, 'draft_polygon': [{'x': .1, 'y': .1}, {'x': .4, 'y': .2}]
        }

    def test_import_keeps_existing_draft_and_source_and_persists_dataset_edits(self):
        root = Path(self.temp.name) / 'source'
        original = '0 0.5 0.5 0.25 0.25\n'
        for split, label in [('train', original), ('val', '1 0.1 0.1 0.7 0.1 0.4 0.7\n'), ('test', '')]:
            (root / split / 'images').mkdir(parents=True)
            (root / split / 'labels').mkdir()
            (root / split / 'images/sample.png').write_bytes(self.png)
            (root / split / 'labels/sample.txt').write_text(label, encoding='utf-8')
        (root / 'dataset.yaml').write_text('names: [W, FW]\n', encoding='utf-8')
        headers = {'x-test-user': 'alice'}
        base = '/annotation/workspace'
        self.assertEqual(self.client.put(base, headers=headers, json=self.payload(self.upload())).status_code, 200)
        with patch('routers.annotation_workspace.within', return_value=root):
            self.assertEqual(self.client.post(base + '/datasets/source', headers=headers).json()['revision'], 1)
        scoped = base + '?dataset_id=source'
        imported = self.client.get(scoped, headers=headers).json()
        train, val, test = imported['images']
        self.assertEqual([image['split'] for image in imported['images']], ['train', 'val', 'test'])
        self.assertEqual(train['annotations'][0]['type'], 'rect')
        self.assertEqual(val['annotations'][0]['type'], 'polygon')
        self.assertEqual(test['annotations'], [])
        train['annotations'][0]['class'] = 1
        test['split'] = 'val'
        imported.pop('updated_at')
        for image in imported['images']:
            for key in ('width', 'height', 'url'):
                image.pop(key)
        saved = self.client.put(scoped, headers=headers, json=imported)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.client.post(base + '/datasets/source', headers=headers).json()['revision'], 2)
        self.assertEqual(self.client.get(scoped, headers=headers).json()['images'][0]['annotations'][0]['class'], 1)
        self.assertEqual(self.client.get(base, headers=headers).json()['classes'], ['screw', 'scratch'])
        self.assertEqual(self.client.get(scoped, headers={'x-test-user': 'bob'}).json()['images'], [])
        self.assertEqual((root / 'train/labels/sample.txt').read_text(encoding='utf-8'), original)
        (root / 'train/images/sample.png').unlink()
        self.assertEqual(self.client.get(base + '/images/' + train['asset_id'], headers=headers).content, self.png)

    def test_restore_images_boxes_polygon_and_selection_with_new_client(self):
        asset = self.upload()
        data = self.payload(asset)
        response = self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=data)
        self.assertEqual(response.status_code, 200, response.text)
        with self.new_client() as reopened:
            saved = reopened.get('/annotation/workspace', headers={'x-test-user': 'alice'}).json()
            image = reopened.get('/annotation/workspace/images/' + asset['id'], headers={'x-test-user': 'alice'})
        self.assertEqual(saved['revision'], 1)
        self.assertEqual(saved['classes'], data['classes'])
        self.assertEqual(saved['current_image_id'], asset['id'])
        self.assertEqual(saved['current_class'], 1)
        self.assertEqual(saved['selected_annotation'], 1)
        self.assertEqual(saved['draft_polygon'], data['draft_polygon'])
        self.assertEqual(saved['images'][0]['annotations'][0]['width'], .2)
        self.assertEqual(saved['images'][0]['annotations'][1]['points'], data['images'][0]['annotations'][1]['points'])
        self.assertEqual(saved['images'][0]['width'], 32)
        self.assertEqual(image.content, self.png)

    def test_account_isolation_including_asset_references(self):
        asset = self.upload()
        data = self.payload(asset)
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=data).status_code, 200)
        self.assertEqual(self.client.get('/annotation/workspace', headers={'x-test-user': 'bob'}).json()['images'], [])
        self.assertEqual(self.client.get('/annotation/workspace/images/' + asset['id'], headers={'x-test-user': 'bob'}).status_code, 404)
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'bob'}, json=data).status_code, 422)
        renamed = self.client.get('/annotation/workspace', headers={'x-test-user': 'alice', 'x-test-name': 'new-name'}).json()
        self.assertEqual(renamed['revision'], 1, '后台用户改名后仍通过稳定编号找到原工作区')

    def test_summary_save_does_not_echo_geometry_but_restore_keeps_it(self):
        data = self.payload(self.upload())
        response = self.client.put('/annotation/workspace?summary=true', headers={'x-test-user': 'alice'}, json=data)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(set(response.json()), {'revision', 'updated_at'})
        saved = self.client.get('/annotation/workspace', headers={'x-test-user': 'alice'}).json()
        self.assertEqual(saved['images'][0]['annotations'][1]['points'], data['images'][0]['annotations'][1]['points'])
        self.assertEqual(saved['revision'], response.json()['revision'])

    def test_stale_tab_cannot_overwrite_saved_annotations(self):
        asset = self.upload()
        data = self.payload(asset)
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=data).status_code, 200)
        data['images'][0]['annotations'] = []
        data['selected_annotation'] = -1
        response = self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=data)
        self.assertEqual(response.status_code, 409)
        saved = self.client.get('/annotation/workspace', headers={'x-test-user': 'alice'}).json()
        self.assertEqual(len(saved['images'][0]['annotations']), 2)

    def test_invalid_geometry_never_replaces_a_valid_draft(self):
        data = self.payload(self.upload())
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=data).status_code, 200)
        broken = copy.deepcopy(data)
        broken['revision'] = 1
        broken['images'][0]['annotations'][0]['x'] = 'NaN'
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=broken).status_code, 422)
        broken['images'][0]['annotations'][0]['x'] = .2
        broken['images'][0]['annotations'][0]['class'] = 99
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=broken).status_code, 422)
        self.assertEqual(self.client.get('/annotation/workspace', headers={'x-test-user': 'alice'}).json()['revision'], 1)

    def test_empty_workspace_is_persisted_instead_of_restoring_deleted_images(self):
        data = self.payload(self.upload())
        saved = self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=data).json()
        for key, value in {'images': [], 'current_image_id': None, 'selected_annotation': -1, 'draft_polygon': []}.items():
            saved[key] = value
        saved.pop('updated_at')
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=saved).status_code, 200)
        self.assertEqual(self.client.get('/annotation/workspace', headers={'x-test-user': 'alice'}).json()['images'], [])

    def test_images_are_validated_and_missing_assets_rejected(self):
        self.assertEqual(self.client.post('/annotation/workspace/images', headers={'x-test-user': 'alice'},
            files={'file': ('fake.png', b'not an image', 'image/png')}).status_code, 422)
        data = self.payload(self.upload())
        data['images'][0]['asset_id'] = data['current_image_id'] = '00000000-0000-0000-0000-000000000000'
        self.assertEqual(self.client.put('/annotation/workspace', headers={'x-test-user': 'alice'}, json=data).status_code, 422)
        self.assertEqual(self.client.get('/annotation/workspace').status_code, 401)

    def test_large_image_thumbnail_keeps_original_and_account_isolation(self):
        image = io.BytesIO()
        Image.new('RGB', (2048, 1536), 'white').save(image, format='PNG')
        asset = self.client.post('/annotation/workspace/images', headers={'x-test-user': 'alice'},
            files={'file': ('large.png', image.getvalue(), 'image/png')}).json()
        url = '/annotation/workspace/images/' + asset['id']
        for _ in range(2):
            response = self.client.get(url + '?thumbnail=true', headers={'x-test-user': 'alice'})
            self.assertEqual(response.status_code, 200, response.text[:100])
            self.assertEqual(response.headers['content-type'], 'image/jpeg')
            thumb = Image.open(io.BytesIO(response.content))
            self.assertLessEqual(thumb.width, 240)
            self.assertLessEqual(thumb.height, 180)
        original = self.client.get(url, headers={'x-test-user': 'alice'})
        self.assertEqual(Image.open(io.BytesIO(original.content)).size, (2048, 1536))
        self.assertEqual(self.client.get(url + '?thumbnail=true', headers={'x-test-user': 'bob'}).status_code, 404)

    def test_annotation_permission_applies_to_upload_and_save(self):
        self.assertEqual(required_permission('/annotation/workspace', 'PUT'), 'VisionAnnotate')
        self.assertEqual(required_permission('/annotation/workspace/images', 'POST'), 'VisionAnnotate')


if __name__ == '__main__':
    unittest.main()
