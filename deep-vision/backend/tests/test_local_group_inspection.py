"""局部模式先识别组身份再验规则，不通过尝试不同模板把 NG 变成 OK。"""
import copy
import unittest
from unittest.mock import patch
import numpy as np
from fastapi import HTTPException
from core.visual_contracts import DebugSettings
from core.local_group_inspection import match_groups, infer_local_group
from tests import test_inspection_recipes as recipes


def config(second=('X','Y','Z')):
    return DebugSettings.model_validate(dict(mode='recipe', inspection_scene='assembly', inference_mode='crop',
        image_width=1000,image_height=700,other_label_policy='ng',
        crops=[dict(name=name,x=x,y=400,width=300,height=200,sequence=dict(items=[dict(label=i) for i in items]))
               for name,x,items in [('UVW组',50,('U','V','W')),('其他组',600,second)]]))


def found(labels=('U','V','W')):
    return [dict(label=label,x=20+i*70,y=100,width=40,height=30,confidence=.9,class_id=i) for i,label in enumerate(labels)]


class LocalGroupTests(unittest.TestCase):
    def run_local(self, settings, detections, selected='', **options):
        original=settings.model_dump()
        output=dict(verdict='TEST',detections=copy.deepcopy(detections),labels=['U','V','W','X','Y','Z','Q'],
            model={'name':'test','ref':'export:test','sha256':'hash','format':'onnx'},
            image_width=300,image_height=300,rules=[],roi_results=[],inference_mode='whole')
        with patch('core.local_group_inspection.infer_frame',return_value=output) as infer:
            result=infer_local_group(np.zeros((300,300,3),dtype=np.uint8),settings,{},selected,**options)
        self.assertEqual(infer.call_count,1)
        runtime=infer.call_args.args[1]
        self.assertEqual(runtime.inference_mode,'whole')
        self.assertEqual(runtime.crops,[])
        self.assertFalse(runtime.alignment.enabled)
        self.assertEqual(settings.model_dump(),original)
        self.assertEqual(result['roi_results'],[])
        self.assertIsNone(result['inspection_scope']['full_board_verdict'])
        return result

    def test_direct_whole_photo_only_checks_identified_group(self):
        result=self.run_local(config(),found())
        self.assertEqual(result['verdict'],'OK')
        self.assertEqual(result['inspection_scope']['matched_group'],'UVW组')
        self.assertEqual(result['inspection_scope']['not_inspected'],['其他组'])
        self.assertEqual([d['sequence_position'] for d in result['detections']],[1,2,3])

    def test_swapped_missing_duplicate_and_extra_not_accepted(self):
        for labels in [('U','W','V'),('U','V'),('U','U','V'),('U','V','W','Q')]:
            result=self.run_local(config(),found(labels))
            self.assertEqual(result['inspection_scope']['matched_group'],'UVW组')
            self.assertEqual(result['verdict'],'NG',labels)

    def test_ambiguity_never_selects_template_that_happens_to_pass(self):
        settings=config(second=('W','V','U'))
        result=self.run_local(settings,found(('W','V','U')))
        self.assertEqual(result['verdict'],'REVIEW')
        self.assertEqual(result['inspection_scope']['status'],'ambiguous')
        self.assertEqual(len(result['inspection_scope']['candidates']),2)
        manual=self.run_local(settings,found(('W','V','U')),'UVW组')
        self.assertEqual(manual['verdict'],'NG')
        self.assertEqual(manual['inspection_scope']['selection'],'manual')
        with self.assertRaises(HTTPException):self.run_local(config(),found(),'其他组')

    def test_insufficient_unknown_and_multiple_groups_are_review(self):
        for labels,status in [(('U',),'insufficient'),(('Q',),'unmatched'),(('U','V','X'),'multiple_groups')]:
            result=self.run_local(config(),found(labels))
            self.assertEqual(result['verdict'],'REVIEW')
            self.assertEqual(result['inspection_scope']['status'],status)
            self.assertIsNone(result['inspection_scope']['matched_group'])
        chosen=self.run_local(config(),found(('U',)),'UVW组')
        self.assertEqual(chosen['verdict'],'NG')

    def test_product_basis_is_explicitly_replaced_by_operator_preset_only_in_local_mode(self):
        settings=config()
        settings.crops[0].sequence.basis='reference'
        from core.visual_contracts import InferenceCrop
        settings.alignment.enabled=True
        settings.alignment.primary=InferenceCrop(name='铭牌',x=0,y=0,width=80,height=80)
        settings.alignment.auxiliaries=[InferenceCrop(name='基准',x=900,y=0,width=80,height=80)]
        result=self.run_local(settings,found())
        self.assertEqual(result['verdict'],'OK')
        self.assertEqual(result['inspection_scope']['direction_basis'],'operator_preset')
        self.assertEqual(next(r for r in result['rules'] if r.get('actual_order'))['basis'],'image')
        self.assertEqual(settings.crops[0].sequence.basis,'reference')

    def test_fixed_group_has_one_row_per_expected_label_even_when_nothing_is_found(self):
        settings = config()
        def summarize(detections):
            output = self.run_local(settings, detections, preset='UVW组', include_label_checks=True)
            self.assertEqual(output['inspection_scope']['selection'], 'preset')
            self.assertEqual(output['verdict'], 'NG')
            self.assertEqual(output['inspection_scope']['not_inspected'], ['其他组'])
            return [(item['label'], item['verdict'], item['reason']) for item in output['label_checks']]
        self.assertEqual(summarize(found(('U', 'V'))),
                         [('U', 'OK', ''), ('V', 'OK', ''), ('W', 'NG', '未检出')])
        self.assertEqual(summarize(found(())),
                         [(label, 'NG', '未检出') for label in ('U', 'V', 'W')])
        self.assertEqual(summarize(found(('V', 'U', 'W'))),
                         [('U', 'NG', '位置不符'), ('V', 'NG', '位置不符'), ('W', 'OK', '')])

    def test_checklist_uses_physical_marking_and_identifies_partial_reverse_order(self):
        settings = config()
        settings.crops[0].sequence.items[0].expected_text = 'IPM1-U'
        settings.crops[0].sequence.items[1].expected_text = 'IPM1-V'
        detections = found(('V', 'U'))
        for detection in detections:
            detection['text'] = dict(status='read', text='IPM1-' + detection['label'])
        result = self.run_local(settings, detections, preset='UVW组', include_label_checks=True)
        self.assertEqual([row['label'] for row in result['label_checks']], ['IPM1-U', 'IPM1-V', 'W'])
        self.assertEqual([row['reason'] for row in result['label_checks']],
                         ['相对顺序不符', '相对顺序不符', '未检出'])


class LocalRecipeTests(unittest.TestCase):
    setUp=recipes.RecipeTests.setUp
    tearDown=recipes.RecipeTests.tearDown
    upload=recipes.RecipeTests.upload
    draft=recipes.RecipeTests.draft
    run_recipe=recipes.RecipeTests.run_recipe

    def test_real_onnx_request_scope_ambiguity_permissions_and_pinning(self):
        config=dict(model_ref=self.reference,mode='recipe',inspection_scene='assembly',inference_mode='crop',
            image_width=128,image_height=64,regions=[],crops=[dict(name=name,x=x,y=0,width=60,height=64,
            sequence=dict(items=[dict(label='kongtiao')])) for name,x in [('左组',0),('右组',68)]])
        recipe,_=self.draft(settings=config)
        result=self.run_recipe(recipe['id'],inspection_mode='local_group')
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['verdict'],'REVIEW')
        good=self.run_recipe(recipe['id'],inspection_mode='local_group',local_group_name='左组')
        self.assertEqual(good.status_code,200,good.text)
        self.assertEqual(good.json()['verdict'],'OK')
        self.assertEqual(good.json()['inspection_scope']['not_inspected'],['右组'])
        self.assertEqual(good.json()['image_width'],128)
        self.assertEqual(self.run_recipe(recipe['id'],inspection_mode='local_group',local_group_name='任意组').status_code,422)
        self.assertEqual(self.run_recipe(recipe['id'],inspection_mode='local_group',crops=[]).status_code,422)
        self.assertEqual(self.run_recipe(recipe['id'],local_group_name='左组').status_code,422)
        self.assertEqual(self.client.get('/visual-debug/recipes').json()[0]['settings'],recipe['settings'])
        self.assertEqual(self.client.post('/visual-debug/recipes/'+recipe['id']+'/publish').status_code,200)
        import json
        response=self.bob.post('/visual-debug/photo',files={'file':('photo.png',self.png,'image/png')},
            data={'recipe_run':json.dumps({'recipe_id':recipe['id'],'inspection_mode':'local_group','local_group_name':'左组'})})
        self.assertEqual(response.status_code,200,response.text)
        path=self.root/'exports/test.onnx';path.write_bytes(path.read_bytes()+b'changed')
        self.assertEqual(self.run_recipe(recipe['id'],inspection_mode='local_group').status_code,409)

    def test_legacy_position_only_recipe_needs_explicit_group_templates(self):
        recipe,_=self.draft()
        self.assertEqual(self.run_recipe(recipe['id'],inspection_mode='local_group').status_code,422)
        self.assertEqual(self.run_recipe(recipe['id']).status_code,200)

    def test_photo_and_continuous_frame_share_the_same_saved_group_rules(self):
        import json
        settings = dict(model_ref=self.reference, mode='recipe', inspection_scene='assembly',
                        inference_mode='crop', image_width=128, image_height=64,
                        crops=[dict(name='组', x=0, y=0, width=128, height=64,
                                    sequence=dict(items=[dict(label='kongtiao')]))])
        recipe, _ = self.draft(settings=settings)
        group_run = dict(recipe_id=recipe['id'], inspection_mode='local_group', local_group_preset='组')
        for run in (group_run, dict(recipe_id=recipe['id'])):
            payload = dict(recipe_run=json.dumps(run))
            files = {'file': ('photo.png', self.png, 'image/png')}
            still = self.client.post('/visual-debug/photo', files=files, data=payload)
            video = self.client.post('/visual-debug/photo', files=files,
                                     data={**payload, 'continuous_frame': 'true'})
            self.assertEqual(still.status_code, 200, still.text)
            self.assertEqual(video.status_code, 200, video.text)
            self.assertEqual(still.json()['label_checks'], video.json()['label_checks'])
            self.assertEqual(video.json()['label_checks'][0]['verdict'], 'OK')
            self.assertEqual(video.json()['roi_results'], [])
