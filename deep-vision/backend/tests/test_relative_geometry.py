"""真实 ONNX 验证分辨率变化、百分比快照、原图坐标及旧配方兼容。"""

import io
import json
import unittest
from PIL import Image
from fastapi import HTTPException
from core import store
from core.visual_contracts import DebugSettings
from core.relative_geometry import normalized, project
from tests import test_inspection_recipes as fixtures


class RelativeRecipeTests(unittest.TestCase):
    setUp = fixtures.RecipeTests.setUp
    tearDown = fixtures.RecipeTests.tearDown
    upload = fixtures.RecipeTests.upload
    draft = fixtures.RecipeTests.draft
    run_recipe = fixtures.RecipeTests.run_recipe

    def run_size(self, identity, width, height, **extra):
        data = io.BytesIO()
        Image.new("RGB", (width, height), "white").save(data, "PNG")
        return self.client.post(
            "/visual-debug/photo",
            files={"file": ("resize.png", data.getvalue(), "image/png")},
            data={"recipe_run": json.dumps({"recipe_id": identity, **extra})},
        )

    def test_same_field_of_view_different_resolution_keeps_rules_and_original_pixels(
        self,
    ):
        recipe, _ = self.draft()
        before = self.run_size(recipe["id"], 128, 64).json()
        response = self.run_size(recipe["id"], 256, 128)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["verdict"], "OK")
        self.assertEqual(result["coordinate_mapping"]["image_size"], [256, 128])
        self.assertFalse(result["coordinate_mapping"]["aspect_ratio_changed"])
        self.assertEqual(
            [result["roi_results"][0][k] for k in ("x", "y", "width", "height")],
            [64, 0, 128, 128],
        )
        for key in ("x", "y", "width", "height"):
            self.assertAlmostEqual(
                result["detections"][0][key], before["detections"][0][key] * 2
            )
        with store.connection() as db:
            spec = json.loads(
                db.execute(
                    "SELECT spec FROM edge_plans WHERE id=?", (recipe["id"],)
                ).fetchone()[0]
            )
        self.assertEqual(spec["relative_geometry"]["contract"], "normalized-roi-v1")
        self.assertEqual(spec["relative_geometry"]["crops"][0]["x"], 0.25)
        self.assertEqual(spec["relative_geometry"]["crops"][0]["width"], 0.5)
        self.assertEqual(
            self.client.get("/visual-debug/recipes").json()[0]["settings"][
                "image_width"
            ],
            128,
        )

    def test_legacy_published_recipe_scales_without_modifying_saved_record(self):
        recipe, _ = self.draft()
        self.client.post("/visual-debug/recipes/" + recipe["id"] + "/publish")
        with store.connection() as db:
            spec = json.loads(
                db.execute(
                    "SELECT spec FROM edge_plans WHERE id=?", (recipe["id"],)
                ).fetchone()[0]
            )
            spec.pop("relative_geometry")
            spec["settings"].pop("geometry_mode")
            saved = json.dumps(spec)
            db.execute("UPDATE edge_plans SET spec=? WHERE id=?", (saved, recipe["id"]))
        response = self.run_size(recipe["id"], 256, 128)
        self.assertEqual(response.status_code, 200, response.text)
        with store.connection() as db:
            self.assertEqual(
                db.execute(
                    "SELECT spec FROM edge_plans WHERE id=?", (recipe["id"],)
                ).fetchone()[0],
                saved,
            )

    def test_explicit_fixed_pixels_stay_strict_and_manual_override_is_not_scaled_twice(
        self,
    ):
        recipe, payload = self.draft()
        payload["revision"] = recipe["revision"]
        payload["settings"]["geometry_mode"] = "pixel"
        self.assertEqual(
            self.client.put(
                "/visual-debug/recipes/" + recipe["id"], json=payload
            ).status_code,
            200,
        )
        self.assertEqual(self.run_size(recipe["id"], 256, 128).status_code, 422)
        payload["revision"] += 1
        payload["settings"]["geometry_mode"] = "relative"
        updated = self.client.put(
            "/visual-debug/recipes/" + recipe["id"], json=payload
        ).json()
        settings = DebugSettings.model_validate(updated["settings"])
        actual, _ = project(settings, 256, 128)
        result = self.run_size(
            recipe["id"],
            256,
            128,
            crops=[b.model_dump() for b in actual.crops],
            regions=[b.model_dump() for b in actual.regions],
            image_width=256,
            image_height=128,
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["roi_results"][0]["x"], 64)
        self.assertIsNone(result.json()["coordinate_mapping"])
        self.assertEqual(
            self.run_size(
                recipe["id"],
                256,
                128,
                crops=[b.model_dump() for b in actual.crops],
                regions=[b.model_dump() for b in actual.regions],
                image_width=512,
                image_height=256,
            ).status_code,
            422,
        )

    def test_independent_xy_scaling_warns_when_aspect_ratio_changes(self):
        recipe, _ = self.draft()
        response = self.run_size(recipe["id"], 256, 64)
        self.assertEqual(response.status_code, 200, response.text)
        mapping = response.json()["coordinate_mapping"]
        self.assertEqual((mapping["scale_x"], mapping["scale_y"]), (2, 1))
        self.assertTrue(mapping["aspect_ratio_changed"])


class RelativeProjectionTests(unittest.TestCase):
    def test_half_pixel_rounding_matches_browser(self):
        settings = DebugSettings(geometry_mode='relative', image_width=100, image_height=100,
                                 crops=[{'name':'half','x':1,'y':1,'width':20,'height':20}])
        result, _ = project(settings, 50, 50)
        self.assertEqual((result.crops[0].x,result.crops[0].y,result.crops[0].width),(1,1,10))

    def test_parent_slots_and_shared_edges_scale_together(self):
        settings = DebugSettings(
            geometry_mode="relative",
            image_width=1000,
            image_height=800,
            inference_mode="crop",
            crops=[
                {
                    "name": "group",
                    "x": 100,
                    "y": 100,
                    "width": 600,
                    "height": 600,
                    "expected_total": 2,
                }
            ],
            regions=[
                {
                    "name": "U",
                    "label": "U",
                    "crop_name": "group",
                    "x": 100,
                    "y": 100,
                    "width": 600,
                    "height": 300,
                },
                {
                    "name": "V",
                    "label": "V",
                    "crop_name": "group",
                    "x": 100,
                    "y": 400,
                    "width": 600,
                    "height": 300,
                },
            ],
        )
        result, _ = project(settings, 333, 267)
        self.assertEqual(
            result.regions[0].y + result.regions[0].height, result.regions[1].y
        )
        self.assertEqual(result.crops[0].x, result.regions[0].x)
        self.assertEqual(result.crops[0].expected_total, 2)
        self.assertEqual(settings.image_width, 1000)
        self.assertEqual(normalized(settings)["regions"][1]["label"], "V")

    def test_too_small_region_is_not_silently_expanded_and_alignment_is_not_double_scaled(
        self,
    ):
        settings = DebugSettings(
            geometry_mode="relative",
            image_width=1000,
            image_height=1000,
            crops=[{"name": "tiny", "x": 0, "y": 0, "width": 1, "height": 1}],
        )
        with self.assertRaisesRegex(HTTPException, "不足1像素"):
            project(settings, 10, 10)
        settings.alignment.enabled = True
        result, mapping = project(settings, 500, 500)
        self.assertIs(result, settings)
        self.assertIsNone(mapping)
