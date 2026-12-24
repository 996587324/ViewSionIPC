"""相对排序不依赖安装位小框；独立验证类别、方向、歧义及规则锁定。"""
import unittest
import numpy as np
from fastapi import HTTPException
from core.visual_contracts import DebugSettings
from core.visual_engine import evaluate, validate_inspection_rules
from core.relative_geometry import project
from core.relative_order import project_points
from tests import test_inspection_recipes as recipes


def settings(items=('A','B','C'), **sequence):
    return DebugSettings.model_validate(dict(mode='recipe',inspection_scene='assembly',inference_mode='crop',
        image_width=1000,image_height=700,geometry_mode='relative',other_label_policy='ng',
        crops=[dict(name='线路组',x=100,y=200,width=800,height=300,
                    sequence=dict(items=[dict(label=i) for i in items],**sequence))]))


def detections(labels=('A','B','C')):
    return [dict(label=label,x=200+i*180,y=240+i*30,width=50,height=20,confidence=.9) for i,label in enumerate(labels)]


class OrderTests(unittest.TestCase):
    def run_order(self, config, found, matrix=None):
        return evaluate(config,found,['A','B','C','X'],config.image_width,config.image_height,matrix=matrix)

    def test_empty_or_invalid_projection(self):
        self.assertEqual(project_points([], None).shape, (0, 2))
        self.assertEqual(project_points([], np.eye(3)).shape, (0, 2))
        np.testing.assert_array_equal(project_points([[1, 2]], np.eye(3)), [[1, 2]])
        with self.assertRaisesRegex(ValueError, '有限坐标'):
            project_points([[1, 2]], np.zeros((3, 3)))
        found = detections()
        verdict, rules = self.run_order(settings(), found, np.zeros((3, 3)))
        self.assertEqual(verdict, 'REVIEW')
        self.assertIn('投影无效', next(rule['reason'] for rule in rules if 'actual_order' in rule))
        self.assertTrue(all('sequence_position' not in item for item in found))

    def test_translation_spacing_swap_missing_duplicate_and_other(self):
        config=settings()
        self.assertEqual(self.run_order(config,detections())[0],'OK')
        moved=detections()
        for i,d in enumerate(moved): d.update(x=d['x']+30+i*25,y=d['y']+80)
        self.assertEqual(self.run_order(config,moved)[0],'OK')
        for found in (detections(('A','C','B')),detections()[:2],detections(('A','B','B')),detections()+[dict(label='X',x=750,y=250,width=40,height=20)]):
            self.assertEqual(self.run_order(config,found)[0],'NG')
        verdict,rules=self.run_order(config,detections(('A','C','B')))
        self.assertEqual(rules[-2]['actual_order'],['A','C','B'])

    def test_repeated_classes_counts_only_and_ambiguous_centers(self):
        self.assertEqual(self.run_order(settings(('A','A','B')),detections(('A','A','B')))[0],'OK')
        self.assertEqual(self.run_order(settings(('A','A','B')),detections(('A','B','A')))[0],'NG')
        self.assertEqual(self.run_order(settings(check_order=False),detections(('C','A','B')))[0],'OK')
        found=detections();found[1]['x']=found[0]['x']+2
        self.assertEqual(self.run_order(settings(),found)[0],'REVIEW')

    def test_product_direction_does_not_try_reversing_to_pass(self):
        config=settings(basis='reference')
        with self.assertRaises(HTTPException):validate_inspection_rules(config,['A','B','C'])
        config.alignment.enabled=True
        from core.visual_contracts import InferenceCrop
        config.alignment.primary=InferenceCrop(name='铭牌',x=0,y=0,width=60,height=60)
        config.alignment.auxiliaries=[InferenceCrop(name='基准',x=900,y=0,width=60,height=60)]
        matrix=np.array([[-1,0,1000],[0,-1,700],[0,0,1]])
        self.assertEqual(self.run_order(config,detections(),matrix)[0],'OK')
        config.crops[0].sequence.basis='image'
        self.assertEqual(self.run_order(config,detections(),matrix)[0],'NG')
        config.crops[0].sequence.basis='reference';config.alignment.enabled=False
        self.assertEqual(self.run_order(config,detections())[0],'REVIEW')

    def test_vertical_reverse_scale_and_conflicting_fixed_slots(self):
        config=settings(direction='top_to_bottom')
        self.assertEqual(self.run_order(config,detections())[0],'OK')
        config.crops[0].sequence.direction='bottom_to_top'
        self.assertEqual(self.run_order(config,detections())[0],'NG')
        config=settings();scaled,_=project(config,2000,1400)
        found=detections()
        for d in found:
            for k in ('x','y','width','height'):d[k]*=2
        self.assertEqual(self.run_order(scaled,found)[0],'OK')
        from core.visual_contracts import DebugRegion
        config.regions=[DebugRegion(name='旧小框',label='A',crop_name='线路组',x=100,y=200,width=200,height=100)]
        with self.assertRaises(HTTPException):validate_inspection_rules(config,['A','B','C'])

    def test_repeated_class_text_must_match_its_actual_sorted_position(self):
        config=settings(('A','A','B'));config.text_verification.enabled=True
        config.crops[0].sequence.items[0].expected_text='T1'
        config.crops[0].sequence.items[1].expected_text='T2'
        found=detections(('A','A','B'))
        for d,text in zip(found,('T1','T2','B')):d['text']={'status':'read','text':text}
        self.assertEqual(self.run_order(config,found)[0],'OK')
        found[0]['text'],found[1]['text']=found[1]['text'],found[0]['text']
        self.assertEqual(self.run_order(config,found)[0],'NG')
        found[0]['text']['status']='unreadable'
        self.assertEqual(self.run_order(config,found)[0],'REVIEW')


class SequenceRecipeTests(unittest.TestCase):
    setUp=recipes.RecipeTests.setUp
    tearDown=recipes.RecipeTests.tearDown
    upload=recipes.RecipeTests.upload
    draft=recipes.RecipeTests.draft
    run_recipe=recipes.RecipeTests.run_recipe

    def test_save_real_onnx_execute_and_single_photo_cannot_remove_order(self):
        config=dict(model_ref=self.reference,mode='recipe',inspection_scene='assembly',inference_mode='crop',
                    image_width=128,image_height=64,regions=[],crops=[dict(name='组',x=32,y=0,width=64,height=64,
                    sequence=dict(items=[dict(label='kongtiao')]))])
        recipe,_=self.draft(settings=config)
        response=self.run_recipe(recipe['id'])
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['verdict'],'OK')
        self.assertEqual(response.json()['detections'][0]['sequence_position'],1)
        self.assertEqual(response.json()['rules'][-2]['actual_order'],['kongtiao'])
        override=[{**config['crops'][0],'sequence':None}]
        self.assertEqual(self.run_recipe(recipe['id'],crops=override,regions=[],image_width=128,image_height=64).status_code,422)

    def test_switch_to_whole_frame_preserves_groups_and_checks_original_coordinates(self):
        config = dict(model_ref=self.reference, mode='recipe', inspection_scene='assembly',
                      inference_mode='crop', image_width=128, image_height=64, regions=[],
                      crops=[dict(name='线路组', x=32, y=0, width=64, height=64, expected_total=1,
                                  sequence=dict(items=[dict(label='kongtiao')]))])
        recipe, payload = self.draft(settings=config)
        path = '/visual-debug/recipes/' + recipe['id']
        payload['revision'] = recipe['revision']
        payload['settings']['inference_mode'] = 'whole'
        saved = self.client.put(path, json=payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()['settings']['crops'][0]['expected_total'], 1)

        result = self.run_recipe(recipe['id'])
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertEqual(data['inference_mode'], 'whole')
        self.assertEqual(data['verdict'], 'OK')
        self.assertEqual(data['label_checks'][0]['group'], '线路组')
        self.assertEqual(data['detections'][0]['sequence_position'], 1)
        self.assertEqual(data['roi_results'][0]['detections'][0]['x'], data['detections'][0]['x'] - 32)

        moved = [{**config['crops'][0], 'width': 32, 'x': 96}]
        checked = self.run_recipe(recipe['id'], crops=moved, regions=[], image_width=128, image_height=64)
        self.assertEqual(checked.status_code, 200, checked.text)
        self.assertEqual(checked.json()['verdict'], 'NG')
        self.assertEqual(checked.json()['roi_results'][0]['detections'], [])
        moved[0]['width'] = 40
        self.assertEqual(self.run_recipe(recipe['id'], crops=moved, regions=[],
                                         image_width=128, image_height=64).status_code, 422)
