"""正常装配、缺陷及混合场景：允许、必需与其他类别的边界。"""
import unittest
from fastapi import HTTPException
from core.visual_contracts import DebugSettings
from core.visual_engine import evaluate, validate_inspection_rules


class ScenarioTests(unittest.TestCase):
    labels = ['IPM1-U', 'IPM1-V', 'IPM1-W', 'scratch']

    def settings(self, **changes):
        return DebugSettings(mode='recipe', image_width=100, image_height=100,
                             inspection_scene='assembly', allowed_labels=['IPM1-U'], **changes)

    def detection(self, label='IPM1-U', x=10, y=10):
        return dict(label=label, x=x, y=y, width=10, height=10)

    def result(self, settings, detections):
        return evaluate(settings, detections, self.labels, 100, 100)

    def test_allowed_is_optional_but_empty_result_requires_review(self):
        config = self.settings()
        config.allowed_labels.append('IPM1-V')
        verdict, rules = self.result(config, [self.detection()])
        self.assertEqual(verdict, 'OK')
        optional = next(r for r in rules if r['label'] == 'IPM1-V')
        self.assertEqual(optional['actual'], 0)
        self.assertEqual(optional['verdict'], 'OK')
        self.assertEqual(self.result(config, [])[0], 'REVIEW')
        self.assertEqual(self.result(config, [self.detection('IPM1-W')])[0], 'REVIEW')

    def test_other_class_policy(self):
        for policy, expected in [('ignore', 'OK'), ('review', 'REVIEW'), ('ng', 'NG')]:
            with self.subTest(policy=policy):
                config = self.settings(other_label_policy=policy)
                self.assertEqual(self.result(config, [self.detection(), self.detection('IPM1-W')])[0], expected)

    def test_required_class_auto_allowed_and_missing_or_wrong_position_ng(self):
        region = dict(name='V端子', label='IPM1-V', x=0, y=0, width=50, height=50, expected_count=1)
        config = self.settings(other_label_policy='ng', regions=[region])
        self.assertEqual(self.result(config, [self.detection('IPM1-V')])[0], 'OK')
        self.assertEqual(self.result(config, [])[0], 'NG')
        self.assertEqual(self.result(config, [self.detection('IPM1-V', 75, 75)])[0], 'NG')
        self.assertEqual(self.result(config, [self.detection('IPM1-V'), self.detection('IPM1-V')])[0], 'NG')

    def test_defects_outside_required_region_are_checked_in_mixed_scene(self):
        config = self.settings(regions=[dict(name='U端子', label='IPM1-U', x=0,y=0,width=50,height=50,expected_count=1)])
        config.inspection_scene = 'mixed'; config.defect_labels = ['scratch']
        self.assertEqual(self.result(config, [self.detection(), self.detection('scratch',75,75)])[0], 'NG')

    def test_defect_scene_and_legacy_compatibility(self):
        config = DebugSettings(mode='recipe', image_width=100,image_height=100,
                               inspection_scene='defect', defect_labels=['scratch'])
        self.assertEqual(self.result(config, [self.detection()])[0], 'OK')
        self.assertEqual(self.result(config, [self.detection('scratch')])[0], 'NG')
        config = DebugSettings(mode='recipe', image_width=100,image_height=100,
                               regions=[dict(name='U端子',label='IPM1-U',x=0,y=0,width=50,height=50,expected_count=1)],
                               defect_labels=['scratch'])
        self.assertEqual(config.inspection_scene, 'legacy')
        self.assertEqual(self.result(config, [self.detection(), self.detection('scratch',75,75)])[0], 'OK')

    def test_invalid_configuration_cannot_be_saved_or_run(self):
        config = self.settings()
        invalids = [
            config.model_copy(update={'defect_labels': ['scratch']}),
            config.model_copy(update={'allowed_labels': ['not-in-model']}),
            config.model_copy(update={'allowed_labels': []}),
            config.model_copy(update={'inspection_scene': 'mixed', 'defect_labels': ['IPM1-U']}),
            config.model_copy(update={'inspection_scene': 'defect', 'defect_labels': ['scratch']}),
        ]
        for item in invalids:
            with self.assertRaises(HTTPException): validate_inspection_rules(item, self.labels)
        config.mode = 'model'
        self.assertEqual(self.result(config, [])[0], 'TEST')


if __name__ == '__main__':
    unittest.main()
