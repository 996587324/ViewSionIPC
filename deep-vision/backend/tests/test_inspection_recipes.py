"""使用真实 ONNX 验证 ROI 坐标、重叠去重、配方锁定与发布权限。"""
import json
import unittest
from core import store
from tests.test_visual_debug import VisualTests
from routers.edge_plans import _plan
from fastapi import HTTPException


class RecipeTests(unittest.TestCase):
    setUp = VisualTests.setUp
    tearDown = VisualTests.tearDown
    upload = VisualTests.upload

    def draft(self, **changes):
        frame = self.upload()
        settings = {'model_ref': self.reference, 'inference_mode': 'crop', 'image_width': 128, 'image_height': 64,
                    'crops': [dict(name='端子组', x=32, y=0, width=64, height=64)],
                    'mode': 'recipe', 'regions': [dict(name='安装位', label='kongtiao', x=32, y=0, width=64, height=64, expected_count=1)]}
        payload = dict(name='电路板', product='board', station='test', version='1.0',
                       settings=settings, reference_frame_id=frame['id'])
        payload.update(changes)
        response = self.client.post('/visual-debug/recipes', json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json(), payload

    def run_recipe(self, identity, **override):
        return self.client.post('/visual-debug/photo', files={'file': ('photo.png', self.png, 'image/png')},
                                data={'recipe_run': json.dumps({'recipe_id': identity, **override})})

    def test_real_crop_coordinates_and_overlap_nms(self):
        recipe, payload = self.draft()
        payload['settings']['crops'].append({**payload['settings']['crops'][0], 'name': '重叠区域'})
        payload['revision'] = recipe['revision']
        self.assertEqual(self.client.put('/visual-debug/recipes/'+recipe['id'], json=payload).status_code, 200)
        result = self.run_recipe(recipe['id'])
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertEqual(data['verdict'], 'OK')
        self.assertEqual(len(data['roi_results']), 2)
        self.assertEqual(len(data['detections']), 1)
        self.assertEqual([data['detections'][0][k] for k in ('x','y','width','height')], [52,24,24,16])
        self.assertEqual(data['roi_results'][0]['detections'][0]['x'], 20)
        self.assertTrue(data['annotated_image'].startswith('data:image/jpeg'))

    def test_package_import_with_new_local_assets(self):
        recipe, _ = self.draft()
        url = '/visual-debug/recipes/' + recipe['id'] + '/package'
        self.assertEqual(self.bob.get(url).status_code, 403)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        files = {'file': ('recipe.zip', response.content)}
        endpoint = '/visual-debug/recipes/import-package'
        self.assertEqual(self.client.post(endpoint, files=files, data={'trusted':'true'}).status_code, 409)
        (self.root/'exports/test.onnx').unlink()
        imported = self.client.post(endpoint, files=files, data={'trusted':'true', 'version':'2.0'})
        self.assertEqual(imported.status_code, 201, imported.text)
        row = imported.json()
        self.assertEqual(row['state'], 'draft')
        self.assertNotEqual(row['model']['ref'], self.reference)
        self.assertEqual(self.run_recipe(row['id']).json()['verdict'], 'OK')
        self.assertEqual(self.client.post('/visual-debug/recipes/'+row['id']+'/publish').status_code, 200)
        self.assertEqual(self.client.post(endpoint, files={'file':('bad.zip',b'broken')},
                                          data={'trusted':'true'}).status_code, 422)

    def test_version_immutability_reference_and_pinning(self):
        recipe, payload = self.draft()
        self.assertEqual(self.client.get('/visual-debug/recipes/'+recipe['id']+'/reference').status_code, 200)
        self.assertEqual(self.bob.post('/visual-debug/recipes/'+recipe['id']+'/publish').status_code, 403)
        self.assertEqual(self.run_recipe(recipe['id']).status_code, 200)
        self.assertEqual(self.client.post('/visual-debug/recipes/'+recipe['id']+'/publish').status_code, 200)
        payload['revision'] = recipe['revision']
        self.assertEqual(self.client.put('/visual-debug/recipes/'+recipe['id'], json=payload).status_code, 409)
        payload['version'] = '2.0'; payload['base_id'] = recipe['id']; payload['reference_frame_id'] = ''
        copy = self.client.post('/visual-debug/recipes', json=payload)
        self.assertEqual(copy.status_code, 201, copy.text)
        self.assertEqual(copy.json()['state'], 'draft')
        path = self.root/'exports/test.onnx'; path.write_bytes(path.read_bytes()+b'changed')
        self.assertEqual(self.run_recipe(recipe['id']).status_code, 409)

    def test_cas_bounds_and_duplicate_version(self):
        recipe, payload = self.draft()
        self.assertEqual(self.client.put('/visual-debug/recipes/'+recipe['id'], json=payload).status_code, 409)
        self.assertEqual(self.client.post('/visual-debug/recipes', json=payload).status_code, 409)
        payload['revision'] = recipe['revision']; payload['settings']['crops'][0]['width'] = 128
        self.assertEqual(self.client.put('/visual-debug/recipes/'+recipe['id'], json=payload).status_code, 422)
        payload['settings']['crops'] = []
        self.assertEqual(self.client.put('/visual-debug/recipes/'+recipe['id'], json=payload).status_code, 422)

    def test_photo_override_does_not_mutate_and_invalid_geometry_rejected(self):
        recipe, _ = self.draft()
        self.assertEqual(self.run_recipe(recipe['id'], crops=[], image_width=128, image_height=64).status_code, 422)
        self.assertEqual(self.run_recipe(recipe['id'], crops=recipe['settings']['crops'],
                                        regions=recipe['settings']['regions'], image_width=640, image_height=640).status_code, 422)
        result = self.run_recipe(recipe['id'], crops=[dict(name='临时区域',x=0,y=0,width=64,height=64)],
                                regions=[dict(name='安装位',label='kongtiao',x=0,y=0,width=128,height=64,expected_count=1)],
                                image_width=128,image_height=64)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()['coordinates_adjusted'])
        saved = self.client.get('/visual-debug/recipes').json()[0]
        self.assertEqual(saved['settings']['crops'][0]['name'], '端子组')

    def test_stopped_draft_access_and_legacy_guard(self):
        recipe, payload = self.draft()
        self.assertEqual(self.bob.post('/visual-debug/recipes', json=payload).status_code, 403)
        response = self.bob.post('/visual-debug/photo', files={'file': ('photo.png',self.png,'image/png')},
                                 data={'recipe_run': json.dumps({'recipe_id': recipe['id']})})
        self.assertEqual(response.status_code, 403)
        with store.connection() as db:
            with self.assertRaises(HTTPException) as failure: _plan(db, recipe['id'])
            self.assertEqual(failure.exception.status_code, 409)
        self.assertEqual(self.client.post('/visual-debug/recipes/'+recipe['id']+'/stop').status_code, 200)
        self.assertEqual(self.run_recipe(recipe['id']).status_code, 409)

    def test_single_photo_cannot_bypass_published_rules(self):
        recipe, _ = self.draft()
        self.client.post('/visual-debug/recipes/'+recipe['id']+'/publish')
        changed = [{**recipe['settings']['regions'][0], 'expected_count': 0}]
        response = self.run_recipe(recipe['id'], crops=recipe['settings']['crops'], regions=changed,
                                   image_width=128, image_height=64)
        self.assertEqual(response.status_code, 422)

    def test_allowed_only_recipe_persists_and_runs(self):
        recipe, payload = self.draft()
        payload['revision'] = recipe['revision']
        payload['settings'].update(inspection_scene='assembly', allowed_labels=['kongtiao'], regions=[], other_label_policy='review')
        response = self.client.put('/visual-debug/recipes/'+recipe['id'], json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['settings']['inspection_scene'], 'assembly')
        self.assertEqual(self.run_recipe(recipe['id']).json()['verdict'], 'OK')
        payload['revision'] += 1; payload['settings']['allowed_labels'] = ['missing']
        self.assertEqual(self.client.put('/visual-debug/recipes/'+recipe['id'], json=payload).status_code, 422)


if __name__ == '__main__':
    unittest.main()
