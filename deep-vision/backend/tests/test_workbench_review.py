"""真实 ONNX 与模拟视觉模型消息的工作台复核回归。"""
import json
import unittest
from unittest.mock import patch

import numpy as np

from core import store, workbench_review as review
from core.vision_agents import CONFIG_KEY
from tests import test_inspection_recipes as recipes
from tests.test_local_group_inspection import config, found


PROVIDER = {'enabled': True, 'protocol': 'openai_chat', 'endpoint': 'http://vision.test',
            'review_model': 'review-model', 'api_key': 'test-secret'}


def evidence(labels, texts=None, complete=True, total=None, ids=None):
    texts = texts or [''] * len(labels)
    ids = ids or range(1, len(labels) + 1)
    return json.dumps({
        'coverage_complete': complete,
        'total_targets': total,
        'observations': [
            dict(candidate_id=index, label=label, text=value, status='read')
            for index, label, value in zip(ids, labels, texts)
        ],
    })


class PhotoReviewApiTests(unittest.TestCase):
    setUp = recipes.RecipeTests.setUp
    tearDown = recipes.RecipeTests.tearDown
    upload = recipes.RecipeTests.upload
    draft = recipes.RecipeTests.draft
    run_recipe = recipes.RecipeTests.run_recipe

    @patch('core.label_ocr.status', return_value={'ready': True, 'sha256': 'fixture-ocr'})
    @patch('core.local_group_inspection.verify_detections')
    def test_review_uses_server_evidence_and_a_one_use_account_ticket(self, ocr, _status):
        def read_label(_frame, detections, _settings, _matrix, _labels):
            for detection in detections:
                detection['text'] = {'status': 'read', 'text': 'WIRE-U', 'confidence': .95}
        ocr.side_effect = read_label
        store.save_resource(CONFIG_KEY, 'vision_agent_provider', PROVIDER)
        target = self.client.get('/visual-debug/photo/review-target').json()['target']
        self.assertEqual(target, {
            'model': 'review-model', 'endpoint': 'http://vision.test/v1/chat/completions',
            'protocol': 'openai_chat',
        })
        settings = dict(model_ref=self.reference, mode='recipe', inference_mode='crop',
                        image_width=128, image_height=64,
                        text_verification={'enabled': True},
                        crops=[dict(name='标签组', x=0, y=0, width=60, height=64,
                                    sequence=dict(items=[dict(label='kongtiao', expected_text='WIRE-U')]))])
        recipe, payload = self.draft(settings=settings)
        with patch.object(review, 'generate', return_value=evidence(['kongtiao'], ['wire u'], complete=False)) as model, \
                patch('core.label_ocr.verify_detections', side_effect=read_label):
            whole = self.run_recipe(recipe['id'], ai_review=target)
            self.assertEqual(whole.status_code, 200, whole.text)
            whole_ticket = whole.json()['ai_review']['ticket']
            whole_review = self.client.post('/visual-debug/photo/review', json={'ticket': whole_ticket})
            self.assertEqual(whole_review.status_code, 200, whole_review.text)
            self.assertEqual(whole_review.json()['verdict'], 'OK')
            self.assertEqual(whole_review.json()['label_checks'][0]['verdict'], 'OK')
            self.assertIn('标准图', model.call_args.args[2])
            self.assertEqual(len(model.call_args.args[3]), 3)
            model.reset_mock()
            model.return_value = evidence(['kongtiao'], ['wire u'])
            plain = self.run_recipe(recipe['id'], inspection_mode='local_group').json()
            self.assertEqual(plain['verdict'], 'OK')
            self.assertNotIn('ai_review', plain)
            result = self.run_recipe(recipe['id'], inspection_mode='local_group', ai_review=target)
            self.assertEqual(result.status_code, 200, result.text)
            pending = result.json()
            self.assertEqual(pending['verdict'], 'NG')
            self.assertEqual(pending['ai_review']['status'], 'pending')
            self.assertEqual(pending['recipe']['revision'], recipe['revision'])
            ticket = {'ticket': pending['ai_review']['ticket']}
            self.assertEqual(self.bob.post('/visual-debug/photo/review', json=ticket).status_code, 404)
            self.assertEqual(self.reader.post('/visual-debug/photo/review', json=ticket).status_code, 403)
            self.assertEqual(self.client.post('/visual-debug/photo/review',
                                              json={**ticket, 'verdict': 'OK'}).status_code, 422)
            model.assert_not_called()

            # 编辑同一草稿后，已提交的照片仍与当时实际使用的规则匹配。
            payload['revision'] = recipe['revision']
            settings['crops'][0]['sequence']['items'][0]['expected_text'] = 'WIRE-V'
            updated = self.client.put('/visual-debug/recipes/' + recipe['id'], json=payload)
            self.assertEqual(updated.status_code, 200, updated.text)
            verified = self.client.post('/visual-debug/photo/review', json=ticket)
            self.assertEqual(verified.status_code, 200, verified.text)
            self.assertEqual(verified.json()['verdict'], 'OK')
            self.assertEqual([(item['label'], item['verdict']) for item in verified.json()['label_checks']],
                             [('WIRE-U', 'OK')])
            self.assertEqual(verified.json()['ai_review']['observations'][0]['text'], 'wire u')
            self.assertEqual(len(model.call_args.args[3]), 2)
            self.assertNotIn('WIRE-U', model.call_args.args[2])
            self.assertNotIn('WIRE-V', model.call_args.args[2])
            self.assertEqual(self.client.post('/visual-debug/photo/review', json=ticket).status_code, 404)
            model.assert_called_once()


class PhotoReviewVerdictTests(unittest.TestCase):
    def run_board_review(self, original, result):
        from core.visual_engine import evaluate
        settings = config()
        area = settings.crops[0].model_copy(update=dict(x=0, y=0, width=300, height=300))
        settings = settings.model_copy(update=dict(inference_mode='whole', crops=[area], image_width=300, image_height=300))
        detections = found(original)
        checks = []
        labels = ['U', 'V', 'W']
        base, rules = evaluate(settings, detections, labels, 300, 300, label_checks=checks)
        output = dict(verdict=base, detections=detections, label_checks=checks, labels=labels, rules=rules)
        frame = np.zeros((300, 300, 3), dtype=np.uint8)
        target = review.review_target(PROVIDER)
        with patch('core.paths.within', return_value='standard.png'), \
                patch('core.visual_workspace.read_frame', return_value=frame), \
                patch.object(review, 'provider_config', return_value=PROVIDER), \
                patch.object(review, 'generate', return_value=result):
            pending = review.prepare('operator', frame, settings, output, target, whole=True, standard_path='standard.png')
            return review.review('operator', pending['ai_review']['ticket'])

    def test_whole_board_checks_candidates_independently_of_full_frame_coverage(self):
        self.assertEqual(self.run_board_review(('U', 'V', 'W'),
                        evidence(['U', 'V', 'W'], complete=False))['verdict'], 'OK')
        self.assertEqual(self.run_board_review(('U', 'V', 'W'), evidence(['U', 'V']))['verdict'], 'NG')

    def test_whole_board_corrects_readable_labels_then_reapplies_rules(self):
        corrected = self.run_board_review(('U', 'U', 'W'), evidence(['U', 'V', 'W'], ['', ' v ', '']))
        self.assertEqual(corrected['ai_review']['base_verdict'], 'NG')
        self.assertEqual(corrected['verdict'], 'OK')
        self.assertEqual(corrected['detections'][1]['label_source'], 'ai_review')
        self.assertTrue(corrected['annotated_image'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(corrected['ai_review']['corrections'][0]['previous_label'], 'U')
        self.assertEqual(corrected['label_checks'][1]['observed_label'], 'V')
        swapped = self.run_board_review(('U', 'V', 'W'), evidence(['U', 'W', 'V'], ['', 'W', 'V']))
        self.assertEqual(len(swapped['ai_review']['corrections']), 2)
        self.assertEqual(swapped['verdict'], 'NG')
        unverified = self.run_board_review(('U', 'U', 'W'), evidence(['U', 'V', 'W']))
        self.assertEqual(unverified['ai_review']['corrections'], [])
        self.assertEqual(unverified['verdict'], 'NG')

    def run_review(self, response, verdict='OK', detections=None, scope='UVW组',
                   settings=None, config_after=None, label_checks=()):
        settings = settings or config()
        target = review.review_target(PROVIDER)
        output = dict(verdict=verdict, detections=found() if detections is None else detections,
                      label_checks=label_checks,
                      inspection_scope=dict(matched_group=scope, reason='组别未匹配'))
        frame = np.zeros((300, 300, 3), dtype=np.uint8)
        with patch.object(review, 'provider_config', side_effect=[PROVIDER, config_after or PROVIDER]), \
                patch.object(review, 'generate') as model:
            if isinstance(response, Exception):
                model.side_effect = response
            else:
                model.return_value = response
            prepared = review.prepare('operator', frame, settings, output, target)
            if prepared['ai_review']['status'] != 'pending':
                model.assert_not_called()
                return prepared
            result = review.review('operator', prepared['ai_review']['ticket'])
            if config_after is not None:
                model.assert_not_called()
            return result

    def test_ai_keeps_missing_row_and_only_changes_the_disputed_observation(self):
        from core.label_checks import row
        settings = config()
        detections = found(('U', 'V'))
        indexed = [dict(item, _check_index=i) for i, item in enumerate(detections)]
        group = settings.crops[0]
        checks = [row(group.name, index + 1, item, indexed[index] if index < len(indexed) else None)
                  for index, item in enumerate(group.sequence.items)]
        result = self.run_review(evidence(['U', 'W']), verdict='NG', detections=detections,
                                 settings=settings, label_checks=checks)
        self.assertEqual(result['verdict'], 'NG')
        self.assertEqual([(item['label'], item['verdict'], item['reason']) for item in result['label_checks']],
                         [('U', 'OK', ''), ('V', 'NG', 'AI 类别与检测结果不一致'), ('W', 'NG', '未检出')])

    def test_correct_sequence_passes_and_wrong_unknown_or_extra_go_ng(self):
        ok = evidence(['U', 'V', 'W'])
        self.assertEqual(self.run_review(ok)['verdict'], 'OK')
        for output in (evidence(['U', 'W', 'V']), evidence(['U', 'V', 'W'], complete=False),
                       evidence(['U', 'V', 'W'], ids=[2, 1, 3]), evidence(['U', 'V']),
                       evidence(['U', 'V', 'W', 'U'], ids=[1, 2, 3, None]),
                       evidence(['U', 'V', 'W'], ids=[1, 1, 3])):
            self.assertEqual(self.run_review(output)['verdict'], 'NG', output)
        self.assertEqual(self.run_review(ok, verdict='NG')['verdict'], 'OK')
        self.assertEqual(self.run_review(ok, verdict='REVIEW')['verdict'], 'OK')
        adjusted = found()
        adjusted[0]['model_label'] = 'W'
        self.assertEqual(self.run_review(ok, detections=adjusted)['verdict'], 'NG')

    def test_checks_required_texts_and_group_total_with_or_without_order(self):
        settings = config()
        group = settings.crops[0]
        group.sequence.items[0].expected_text = 'IPM1-U'
        group.expected_total = 3
        wrong = evidence(['U', 'V', 'W'], ['IPM1-V', '', ''], total=3)
        self.assertIn('线号', self.run_review(wrong, settings=settings)['ai_review']['reason'])
        correct = evidence(['U', 'V', 'W'], ['IPM1-U', '', ''], total=3)
        self.assertEqual(self.run_review(correct, settings=settings)['verdict'], 'OK')
        missing_total = evidence(['U', 'V', 'W'], ['IPM1-U', '', ''])
        self.assertEqual(self.run_review(missing_total, settings=settings)['verdict'], 'NG')
        group.sequence.check_order = False
        unordered = evidence(['W', 'U', 'V'], ['', 'IPM1-U', ''], total=3, ids=[3, 1, 2])
        self.assertEqual(self.run_review(unordered, settings=settings)['verdict'], 'OK')

    def test_service_error_changed_target_and_unknown_group_fail_closed(self):
        malformed = self.run_review('{"verdict": "OK"}')
        unavailable = self.run_review(ValueError('模型请求超时'))
        changed = self.run_review('', config_after={**PROVIDER, 'endpoint': 'http://other.test'})
        for result in (malformed, unavailable, changed):
            self.assertEqual((result['verdict'], result['ai_review']['status']), ('NG', 'error'))
        unresolved = self.run_review('', scope=None)
        self.assertEqual((unresolved['verdict'], unresolved['ai_review']['status']), ('NG', 'unresolved'))
