"""多板型共用模型、复制参考图、直接检测与旧客户端确认兼容。"""
import json
import unittest
from core import store
from tests.test_inspection_recipes import RecipeTests


class BoardRecipeTests(unittest.TestCase):
    setUp = RecipeTests.setUp
    tearDown = RecipeTests.tearDown
    upload = RecipeTests.upload
    draft = RecipeTests.draft
    run_recipe = RecipeTests.run_recipe

    def test_two_board_recipes_share_model_and_run_without_confirmation(self):
        board={'code':'PCB-A','revision':'A1','operation':'正面线路'}
        first,payload=self.draft(board=board)
        direct=self.run_recipe(first['id'])
        self.assertEqual(direct.status_code,200,direct.text)
        verification=direct.json()['recipe']['board_verification']
        self.assertEqual(verification['status'],'not_verified')
        self.assertEqual(verification['method'],'recipe_selection')
        self.assertEqual(direct.json()['recipe']['board'],board)
        wrong={**board,'revision':'A2'}
        self.assertEqual(self.run_recipe(first['id'],board_confirmation=wrong).status_code,422)
        good=self.run_recipe(first['id'],board_confirmation=board)
        self.assertEqual(good.status_code,200,good.text)
        self.assertEqual(good.json()['recipe']['board_verification']['method'],'manual')
        payload.update(name='B板配方',board={**board,'code':'PCB-B'},base_id=first['id'],copy_for_board=True,reference_frame_id='')
        self.assertEqual(self.client.post('/visual-debug/recipes',json=payload).status_code,422)
        payload['reference_frame_id']=self.upload()['id']
        second=self.client.post('/visual-debug/recipes',json=payload)
        self.assertEqual(second.status_code,201,second.text)
        second=second.json()
        self.assertEqual(second['model']['sha256'],first['model']['sha256'])
        self.assertNotEqual(second['id'],first['id'])
        self.assertEqual(self.run_recipe(second['id']).status_code,200)
        self.assertEqual(self.run_recipe(second['id'],board_confirmation=board).status_code,422)
        with store.connection() as db:
            specs=[json.loads(row[0]) for row in db.execute('SELECT spec FROM edge_plans')]
        self.assertNotEqual(specs[0]['reference_path'],specs[1]['reference_path'])
        self.assertEqual(self.client.get('/visual-debug/recipes').json()[1]['board'],board)

    def test_profile_change_requires_new_reference_and_complete_metadata(self):
        board={'code':'PCB-A','revision':'1','operation':'线路'}
        item,payload=self.draft(board=board)
        payload.update(revision=item['revision'],reference_frame_id='',board={**board,'revision':'2'})
        self.assertEqual(self.client.put('/visual-debug/recipes/'+item['id'],json=payload).status_code,422)
        payload['reference_frame_id']=self.upload()['id']
        self.assertEqual(self.client.put('/visual-debug/recipes/'+item['id'],json=payload).status_code,200)
        payload['board']={'code':'PCB-A'}
        self.assertEqual(self.client.post('/visual-debug/recipes',json=payload).status_code,422)

    def test_operator_cannot_copy_or_publish_board_recipe(self):
        item,payload=self.draft(board={'code':'PCB-A','revision':'1','operation':'线路'})
        self.assertEqual(self.bob.post('/visual-debug/recipes',json=payload).status_code,403)
        self.assertEqual(self.bob.post('/visual-debug/recipes/'+item['id']+'/publish').status_code,403)
        self.assertEqual(self.client.post('/visual-debug/recipes/'+item['id']+'/publish').status_code,200)
        good=self.bob.post('/visual-debug/photo',files={'file':('photo.png',self.png,'image/png')},data={'recipe_run':json.dumps({'recipe_id':item['id']})})
        self.assertEqual(good.status_code,200,good.text)
