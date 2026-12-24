"""端子组位置/计数、铭牌联合对齐及真实本地 OCR。"""

import unittest
import json
import threading
from unittest.mock import patch
import cv2
import numpy as np
from fastapi import HTTPException
from core.visual_contracts import DebugSettings, TextVerification
from core.visual_engine import evaluate
from core.inspection_groups import validate_groups
from core.recipe_alignment import locate, crop_original, map_detection, AlignmentFailure
from core.label_ocr import normalize_text, read_label, status
from tests.test_visual_debug import VisualTests


def grouped():
    return DebugSettings(
        mode="recipe",
        inspection_scene="assembly",
        inference_mode="crop",
        image_width=640,
        image_height=480,
        crops=[
            dict(name="UVW组", x=180, y=230, width=300, height=200, expected_total=3)
        ],
        regions=[
            dict(
                name=label,
                label=label,
                x=180,
                y=240 + i * 60,
                width=300,
                height=50,
                expected_count=1,
                crop_name="UVW组",
                expected_text="",
            )
            for i, label in enumerate(["IPM1-U", "IPM1-V", "IPM1-W"])
        ],
    )


class GroupTests(unittest.TestCase):
    labels = ["IPM1-U", "IPM1-V", "IPM1-W"]

    def detections(self):
        return [
            dict(label=label, x=200, y=250 + i * 60, width=100, height=20)
            for i, label in enumerate(self.labels)
        ]

    def test_correct_swapped_missing_and_extra(self):
        settings = grouped()
        detections = self.detections()
        self.assertEqual(evaluate(settings, detections, self.labels, 640, 480)[0], "OK")
        swapped = [dict(d) for d in detections]
        swapped[0]["label"], swapped[1]["label"] = (
            swapped[1]["label"],
            swapped[0]["label"],
        )
        self.assertEqual(evaluate(settings, swapped, self.labels, 640, 480)[0], "NG")
        self.assertEqual(
            evaluate(settings, detections[:2], self.labels, 640, 480)[0], "NG"
        )
        extra = [*detections, dict(label="IPM1-U", x=200, y=410, width=30, height=10)]
        verdict, rules = evaluate(settings, extra, self.labels, 640, 480)
        self.assertEqual(verdict, "NG")
        self.assertEqual(
            next(r for r in rules if r["name"].startswith("整组"))["actual"], 4
        )

    def test_parent_bounds_overlap_and_counts_rejected(self):
        settings = grouped()
        validate_groups(settings)
        settings.regions[0].x = 0
        with self.assertRaises(HTTPException):
            validate_groups(settings)
        settings = grouped()
        settings.regions[1].y = settings.regions[0].y
        with self.assertRaises(HTTPException):
            validate_groups(settings)
        settings = grouped()
        settings.crops[0].expected_total = 2
        with self.assertRaises(HTTPException):
            validate_groups(settings)

    def test_text_is_independent_of_predicted_class(self):
        settings = grouped()
        settings.text_verification.enabled = True
        for r in settings.regions:
            r.expected_text = r.label
        detections = self.detections()
        for d in detections:
            d["text"] = {"status": "read", "text": d["label"], "confidence": 0.99}
            d["label"] = "IPM1-W"
        self.assertEqual(evaluate(settings, detections, self.labels, 640, 480)[0], "OK")
        detections[0]["text"]["text"] = "IPM1-V"
        self.assertEqual(evaluate(settings, detections, self.labels, 640, 480)[0], "NG")
        detections[0]["text"]["status"] = "unreadable"
        self.assertEqual(
            evaluate(settings, detections, self.labels, 640, 480)[0], "REVIEW"
        )


class AlignmentTests(unittest.TestCase):
    def fixture(self, method="similarity"):
        image = np.full((480, 640, 3), 220, np.uint8)
        rng = np.random.default_rng(77)
        for x, y, w, h in [(30, 30, 160, 130), (420, 40, 160, 140)]:
            for _ in range(120):
                px, py = (
                    int(rng.integers(x + 8, x + w - 8)),
                    int(rng.integers(y + 8, y + h - 8)),
                )
                cv2.circle(
                    image,
                    (px, py),
                    int(rng.integers(2, 6)),
                    tuple(int(v) for v in rng.integers(0, 210, 3)),
                    -1,
                )
        cv2.putText(
            image, "IPM-123", (40, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2
        )
        settings = grouped()
        settings.alignment.enabled = True
        settings.alignment.method = method
        from core.visual_contracts import InferenceCrop

        settings.alignment.primary = InferenceCrop(
            name="铭牌", x=30, y=30, width=160, height=130
        )
        settings.alignment.auxiliaries = [
            InferenceCrop(name="固定结构", x=420, y=40, width=160, height=140)
        ]
        return image, settings

    def test_rotation_translation_scale_and_original_coordinates(self):
        reference, settings = self.fixture()
        affine = cv2.getRotationMatrix2D((320, 240), 27, 1.1)
        affine[:, 2] += [100, 100]
        current = cv2.warpAffine(
            reference, affine, (900, 750), borderValue=(255, 255, 255)
        )
        matrix, report = locate(reference, current, settings)
        self.assertEqual(report["status"], "passed")
        expected = np.vstack([affine, [0, 0, 1]])
        self.assertLess(np.max(np.abs(matrix - expected)), 1)
        local, scale = crop_original(current, settings.crops[0], matrix)
        self.assertGreater(local.shape[1], settings.crops[0].width)
        mapped = map_detection(
            dict(x=200, y=250, width=100, height=20, label="IPM1-U"), matrix
        )
        self.assertEqual(len(mapped["polygon"]), 4)
        self.assertEqual(mapped["reference_box"]["x"], 200)

    def test_upside_down_and_perspective(self):
        for angle in [180, -90]:
            reference, settings = self.fixture()
            affine = cv2.getRotationMatrix2D((320, 240), angle, 1)
            affine[:, 2] += [120, 120]
            current = cv2.warpAffine(
                reference, affine, (900, 850), borderValue=(255, 255, 255)
            )
            self.assertEqual(
                locate(reference, current, settings)[1]["status"], "passed"
            )
        reference, settings = self.fixture("perspective")
        matrix = np.array([[1, 0.03, 40], [0.02, 1, 30], [0.0001, 0.00005, 1.0]])
        current = cv2.warpPerspective(reference, matrix, (800, 650))
        self.assertEqual(locate(reference, current, settings)[1]["status"], "passed")

    def test_missing_primary_or_auxiliary_fails(self):
        reference, settings = self.fixture()
        for anchor in [settings.alignment.primary, settings.alignment.auxiliaries[0]]:
            current = reference.copy()
            current[
                anchor.y : anchor.y + anchor.height, anchor.x : anchor.x + anchor.width
            ] = 255
            with self.assertRaises(AlignmentFailure):
                locate(reference, current, settings)


class RealOcrTests(unittest.TestCase):
    def test_normalization_does_not_substitute_characters(self):
        self.assertEqual(normalize_text(" ipm1 - u "), "IPM1U")
        self.assertNotEqual(normalize_text("IPM1-U"), normalize_text("IPM1-V"))
        self.assertNotEqual(normalize_text("IPM1-FU"), normalize_text("IPM1-U"))

    def test_real_local_read_and_blank(self):
        if not status()["ready"]:
            self.skipTest("local OCR models not installed")
        for label in ["IPM1-U", "IPM1-V", "IPM1-W"]:
            image = np.full((110, 500, 3), 255, np.uint8)
            cv2.putText(
                image, label, (15, 75), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 3
            )
            result = read_label(image, TextVerification(enabled=True))
            self.assertEqual(result["status"], "read", result)
            self.assertEqual(normalize_text(result["text"]), normalize_text(label))
        self.assertEqual(
            read_label(
                np.full((80, 300, 3), 255, np.uint8), TextVerification(enabled=True)
            )["status"],
            "unreadable",
        )


class AlignedApiTests(unittest.TestCase):
    setUp = VisualTests.setUp
    tearDown = VisualTests.tearDown

    def test_real_onnx_alignment_failure_and_explicit_manual_mode(self):
        image, settings = AlignmentTests().fixture()
        settings.model_ref = self.reference
        settings.regions = [
            __import__("core.visual_contracts", fromlist=["DebugRegion"]).DebugRegion(
                name="安装位",
                label="kongtiao",
                x=180,
                y=230,
                width=300,
                height=200,
                expected_count=1,
                crop_name="UVW组",
            )
        ]
        settings.crops[0].expected_total = 1
        png = cv2.imencode(".png", image)[1].tobytes()
        frame = self.client.post(
            "/visual-debug/frames", files={"file": ("reference.png", png, "image/png")}
        ).json()
        response = self.client.post(
            "/visual-debug/recipes",
            json={
                "name": "自动对齐",
                "version": "1.0",
                "settings": settings.model_dump(),
                "reference_frame_id": frame["id"],
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        recipe = response.json()
        affine = cv2.getRotationMatrix2D((320, 240), 27, 1.1)
        affine[:, 2] += [100, 100]
        current = cv2.warpAffine(image, affine, (900, 750), borderValue=(255, 255, 255))
        result = self.client.post(
            "/visual-debug/photo",
            files={
                "file": (
                    "rotated.png",
                    cv2.imencode(".png", current)[1].tobytes(),
                    "image/png",
                )
            },
            data={"recipe_run": json.dumps({"recipe_id": recipe["id"]})},
        )
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertEqual(data["alignment"]["status"], "passed")
        self.assertEqual(data["verdict"], "OK")
        self.assertEqual(len(data["detections"][0]["polygon"]), 4)
        self.assertTrue(data["aligned_preview"])
        bad = image.copy()
        bad[30:160, 30:190] = 255
        result = self.client.post(
            "/visual-debug/photo",
            files={
                "file": ("bad.png", cv2.imencode(".png", bad)[1].tobytes(), "image/png")
            },
            data={"recipe_run": json.dumps({"recipe_id": recipe["id"]})},
        ).json()
        self.assertEqual(result["verdict"], "NG")
        self.assertEqual(result["alignment"]["status"], "failed")
        self.assertTrue(result["label_checks"])
        self.assertTrue(all(item["verdict"] == "NG" and item["reason"] == "产品基准未定位"
                            for item in result["label_checks"]))
        override = {
            "recipe_id": recipe["id"],
            "crops": [c.model_dump() for c in settings.crops],
            "regions": [r.model_dump() for r in settings.regions],
            "image_width": 640,
            "image_height": 480,
        }
        self.assertEqual(
            self.client.post(
                "/visual-debug/photo",
                files={"file": ("ref.png", png, "image/png")},
                data={"recipe_run": json.dumps(override)},
            ).status_code,
            422,
        )
        override["manual_alignment"] = True
        manual = self.client.post(
            "/visual-debug/photo",
            files={"file": ("ref.png", png, "image/png")},
            data={"recipe_run": json.dumps(override)},
        ).json()
        self.assertEqual(manual["alignment"]["status"], "manual")
        self.assertEqual(manual["verdict"], "OK")
        override["crops"][0]["expected_total"] = 2
        self.assertEqual(
            self.client.post(
                "/visual-debug/photo",
                files={"file": ("ref.png", png, "image/png")},
                data={"recipe_run": json.dumps(override)},
            ).status_code,
            422,
        )


if __name__ == "__main__":
    unittest.main()
