"""同图增强、旧配方兼容及对比接口回归。"""
import unittest
import cv2
import numpy as np
from core.image_enhancement import enhance_image
from core.visual_contracts import DebugSettings, ImageEnhancement
from tests import test_inspection_recipes as recipes


class ImageEnhancementTests(unittest.TestCase):
    def test_disabled_identity_brightness_gamma_and_color_clahe(self):
        image = np.full((64, 96, 3), [35, 60, 90], dtype=np.uint8)
        self.assertIs(enhance_image(image, ImageEnhancement()), image)
        config = ImageEnhancement(enabled=True, brightness=15, contrast=1.2, gamma=2)
        result = enhance_image(image, config)
        expected = np.floor((np.clip(image.astype(float) * 1.2 + 15, 0, 255) / 255) ** 2 * 255 + .5).astype('uint8')
        np.testing.assert_array_equal(result, expected)
        config.clahe_enabled = True
        processed = enhance_image(image, config)
        self.assertEqual(processed.shape, image.shape)
        self.assertFalse(np.array_equal(processed[:, :, 0], processed[:, :, 2]))
        self.assertEqual(image[0, 0].tolist(), [35, 60, 90])

    def test_legacy_defaults_and_invalid_parameters(self):
        self.assertFalse(DebugSettings.model_validate({}).image_enhancement.enabled)
        with self.assertRaises(ValueError):
            DebugSettings.model_validate({'image_enhancement': {'enabled': True, 'gamma': 0}})


class CompareApiTests(unittest.TestCase):
    setUp = recipes.RecipeTests.setUp
    tearDown = recipes.RecipeTests.tearDown
    upload = recipes.RecipeTests.upload
    draft = recipes.RecipeTests.draft
    run_recipe = recipes.RecipeTests.run_recipe

    def test_compare_uses_same_image_and_recipe_settings_are_locked(self):
        image = self.upload()
        settings = {'model_ref': self.reference, 'image_enhancement': {'enabled': True, 'brightness': 25}}
        result = self.client.post('/visual-debug/compare-enhancement', json={'frame_id': image['id'], 'settings': settings})
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertFalse(data['original']['image_enhancement']['enabled'])
        self.assertTrue(data['enhanced']['image_enhancement']['enabled'])
        self.assertEqual(data['original']['detections'], data['enhanced']['detections'])
        self.assertTrue(data['processed_preview'].startswith('data:image/jpeg'))
        recipe, payload = self.draft()
        payload['settings']['image_enhancement'] = {'enabled': True, 'brightness': 25}
        payload['revision'] = recipe['revision']
        saved = self.client.put('/visual-debug/recipes/' + recipe['id'], json=payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        output = self.run_recipe(recipe['id'])
        self.assertEqual(output.status_code, 200, output.text)
        self.assertEqual(output.json()['image_enhancement']['brightness'], 25)
