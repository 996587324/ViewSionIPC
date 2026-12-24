"""Agent 边界回归：密钥、账号隔离、人工审核并发、队列幂等与报告降级。"""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from core import store
from core.identity import workspace_key
from core.training_reports import enqueue_report, report_job, report_root
from core.vision_agents import annotation_job, validate_boxes
from core.authorization import required_permission
from routers.annotation_workspace import router as workspace_router
from routers.vision_agents import router


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        env = patch.dict(os.environ, {'DATABASE_PATH': str(self.folder/'platform.db')})
        env.start(); self.addCleanup(env.stop)
        app = FastAPI()
        @app.middleware('http')
        async def identity(request, next_call):
            request.state.user = {'username': request.headers.get('x-user', 'alice'),
                'permissions': request.headers.get('x-permissions', 'VisionAdmin VisionRead VisionAnnotate VisionReview VisionTrain VisionExport').split()}
            return await next_call(request)
        app.include_router(router); app.include_router(workspace_router)
        self.client = TestClient(app); self.addCleanup(self.client.close)
        self.owner = workspace_key({'username': 'alice'})
        buffer = io.BytesIO(); Image.new('RGB',(100,100),'white').save(buffer,'PNG')
        self.asset = self.client.post('/annotation/workspace/images', files={'file': ('image.png', buffer.getvalue(), 'image/png')}).json()
        self.box = {'class': 0, 'type': 'rect', 'x': .1, 'y': .2, 'width': .2, 'height': .3, 'points': []}
        saved = self.client.put('/annotation/workspace', json={'revision':0,'classes':['screw'],
            'images':[{'asset_id':self.asset['id'], 'name':'image.png', 'annotations':[self.box]}],
            'current_image_id':self.asset['id']})
        self.assertEqual(saved.status_code,200,saved.text)
        response = self.client.post('/agents/standards', json={'asset_id':self.asset['id'],'name':'螺丝标准','instructions':'框住整个螺丝'})
        self.assertEqual(response.status_code,200,response.text)
        self.standard = response.json()

    def configure(self):
        response = self.client.put('/agents/provider', json={'enabled':True,'endpoint':'https://models.example/v1/chat/completions',
            'api_key':'test-secret', 'annotation_model':'vision-test','report_model':'text-test'})
        self.assertEqual(response.status_code,200,response.text)
        return response

    def submit(self, **extra):
        return self.client.post('/agents/annotation', json={'standard_id':self.standard['id'],
            'asset_ids':[self.asset['id']], 'allow_image_transfer':True, **extra})

    def candidate(self, boxes=None):
        self.configure()
        task = self.submit().json()
        with patch('core.vision_agents.call_model', return_value=json.dumps({'annotations': boxes if boxes is not None else [self.box], 'note':'待人工核验'})):
            annotation_job(task['config'],task['task_id'])
        return self.client.get('/agents/candidates').json()[0]

    def test_secret_masked_and_provider_admin_only(self):
        response = self.configure()
        self.assertNotIn('test-secret',response.text)
        self.assertNotIn('test-secret',self.client.get('/agents/provider').text)
        self.assertEqual(self.client.get('/agents/provider',headers={'x-permissions':'VisionRead'}).status_code,403)
        self.assertEqual(self.client.put('/agents/provider',json={'enabled':False}).status_code,200)
        from core.vision_agents import provider_config
        self.assertEqual(provider_config()['api_key'],'test-secret')

    def test_requires_explicit_image_transfer_and_owner(self):
        self.configure()
        self.assertEqual(self.submit(allow_image_transfer=False).status_code,422)
        self.assertEqual(self.client.get('/agents/standards',headers={'x-user':'bob'}).json(),[])
        response = self.client.post('/agents/annotation',headers={'x-user':'bob'},json={
            'standard_id':self.standard['id'],'asset_ids':[self.asset['id']], 'allow_image_transfer':True})
        self.assertEqual(response.status_code,404)

    def test_candidate_does_not_mutate_and_review_is_atomic(self):
        new = {**self.box, 'x':.5}
        candidate = self.candidate([new])
        before = self.client.get('/annotation/workspace').json()
        self.assertEqual(before['images'][0]['annotations'],[self.box])
        url = f'/agents/candidates/{candidate["id"]}/review'
        response = self.client.post(url,json={'decision':'accept','revision':0,'annotations':[new]})
        self.assertEqual(response.status_code,409)
        response = self.client.post(url,json={'decision':'accept','revision':before['revision'],'annotations':[new]})
        self.assertEqual(response.status_code,200,response.text)
        after = self.client.get('/annotation/workspace').json()
        self.assertEqual(len(after['images'][0]['annotations']),2)
        self.assertEqual(after['revision'],before['revision']+1)
        self.assertEqual(self.client.post(url,json={'decision':'accept','revision':after['revision'],'annotations':[new]}).status_code,409)

    def test_edited_original_and_foreign_candidate_cannot_be_overwritten(self):
        candidate = self.candidate()
        url = f'/agents/candidates/{candidate["id"]}/review'
        self.assertEqual(self.client.get('/agents/candidates',headers={'x-user':'bob'}).json(),[])
        self.assertEqual(self.client.post(url,headers={'x-user':'bob'},json={'decision':'reject','revision':1}).status_code,404)
        workspace = self.client.get('/annotation/workspace').json()
        workspace['images'][0]['annotations'][0]['x'] = .3
        store.save_resource('annotation-workspace:'+self.owner,'annotation_workspace',workspace)
        self.assertEqual(self.client.post(url,json={'decision':'accept','revision':1,'annotations':[self.box]}).status_code,409)

    def test_empty_result_needs_human_confirmation(self):
        candidate = self.candidate([])
        url = f'/agents/candidates/{candidate["id"]}/review'
        self.assertEqual(self.client.post(url,json={'decision':'accept','revision':1}).status_code,422)
        self.assertEqual(self.client.post(url,json={'decision':'accept','revision':1,'empty_confirmed':True}).status_code,200)

    def test_review_permission_and_geometry(self):
        candidate = self.candidate()
        response = self.client.post(f'/agents/candidates/{candidate["id"]}/review',headers={'x-permissions':'VisionAnnotate'},json={'decision':'accept','revision':1})
        self.assertEqual(response.status_code,403)
        for boxes in ([{**self.box,'x':.95}], [{**self.box,'class':2}], [{'class':0,'type':'polygon','points':[{'x':.1,'y':.1}]*3}]):
            with self.assertRaises(ValueError): validate_boxes(boxes,['screw'])

    def training(self):
        run = self.folder/'runs/train/training-fixture'
        (run/'weights').mkdir(parents=True)
        (run/'weights/best.pt').write_bytes(b'fixture')
        (run/'results.csv').write_text('epoch,metrics/mAP50-95(B)\n1,0.2\n2,0.4\n3,0.3\n')
        store.create_task('training-fixture','training',{'training':{'epochs':10}},'alice')
        store.update_task('training-fixture','completed',100,'完成',{'model_path':str(run/'weights/best.pt'),
            'final_metrics':{'metrics/precision(B)':.68,'metrics/recall(B)':.84,'metrics/mAP50(B)':.87,'metrics/mAP50-95(B)':.44}})
        return run

    def test_report_idempotency_versions_and_failed_model_fallback(self):
        self.training(); self.configure()
        task = enqueue_report('training-fixture')
        self.assertEqual(task['task_id'],enqueue_report('training-fixture',regenerate=True)['task_id'])
        with patch('core.paths.BASE', self.folder), patch('core.vision_agents.call_model', side_effect=ValueError('failed')):
            result = report_job(task['config'],task['task_id'])
        self.assertEqual(result['ai_status'],'failed')
        store.update_task(task['task_id'],'completed',100,'完成',result)
        report = store.get_resource('training-report:'+task['task_id'])
        self.assertEqual(report['evidence']['best_epoch'],2)
        self.assertTrue((report_root()/task['task_id']/'report.pdf').read_bytes().startswith(b'%PDF'))
        self.assertEqual(enqueue_report('training-fixture',regenerate=True)['config']['version'],2)
        self.assertEqual(store.get_task('training-fixture')['status'],'completed')

    def test_permission_catalog(self):
        self.assertEqual(required_permission('/agents/provider','GET'),'VisionAdmin')
        self.assertEqual(required_permission('/agents/reports/a','POST'),'VisionTrain')
        self.assertEqual(required_permission('/agents/annotation','POST'),'VisionAnnotate')
        self.assertEqual(required_permission('/agents/candidates/a/review','POST'),'VisionReview')

    def test_private_job_is_hidden_from_generic_task_endpoints(self):
        from routers.training import router as training_router
        self.client.app.include_router(training_router)
        self.configure()
        task = self.submit().json()
        foreign = {'x-user':'bob'}
        self.assertEqual(self.client.get('/status/'+task['task_id'],headers=foreign).status_code,404)
        self.assertEqual(self.client.post('/stop/'+task['task_id'],headers=foreign).status_code,404)
        self.assertNotIn(task['task_id'], [t['task_id'] for t in self.client.get('/tasks',headers=foreign).json()['tasks']])
        self.assertEqual(store.get_task(task['task_id'])['status'],'pending')


if __name__ == '__main__':
    unittest.main()
