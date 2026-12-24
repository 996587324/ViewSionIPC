"""高清标注的坐标、分块覆盖、冲突、空响应、标准核对与审核隔离。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from core import store
from core.annotation_detail import (
    windows,
    map_box,
    merge_parts,
    recognize,
)
from core.vision_agents import annotation_job
from tests import test_vision_agents as fixtures


class DetailGeometryTests(unittest.TestCase):
    def test_windows_cover_original_and_limit_cost(self):
        parts = windows(3000, 4000)
        self.assertEqual(len(parts), 9)
        for x in range(0, 3000, 50):
            for y in range(0, 4000, 50):
                self.assertTrue(any(a <= x < c and b <= y < d for a, b, c, d in parts))
        self.assertTrue(all(c - a <= 1536 and d - b <= 1536 for a, b, c, d in parts))
        with self.assertRaisesRegex(ValueError, "超过单图"):
            windows(8000, 8000)
        box = map_box(
            {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4},
            (100, 200, 1100, 1200),
            2000,
            4000,
        )
        self.assertAlmostEqual(box["x"], 0.1)
        self.assertAlmostEqual(box["y"], 0.1)
        self.assertAlmostEqual(box["width"], 0.15)
        self.assertAlmostEqual(box["height"], 0.1)

    def test_duplicate_and_class_conflict_never_silently_choose_a_class(self):
        box = {"class": 0, "x": 0.2, "y": 0.3, "width": 0.2, "height": 0.1}
        self.assertEqual(len(merge_parts([box, dict(box)], [])[0]), 1)
        accepted, unknown = merge_parts([box, {**box, "class": 1}], [])
        self.assertEqual(accepted, [])
        self.assertEqual(len(unknown), 1)
        self.assertIn("类别判断冲突", unknown[0]["reason"])
        self.assertNotIn("class", unknown[0])

    def test_local_images_are_original_resolution_and_boxes_map_back(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = Image.new("RGB", (2000, 1000), "white")
            image.save(root / "original.png")
            standard = {
                "classes": ["U"],
                "annotations": [
                    {"class": 0, "x": 0.1, "y": 0.1, "width": 0.1, "height": 0.1}
                ],
                "instructions": "测试",
            }
            calls = []

            def invoke(prompt, images):
                with Image.open(images[-1]) as part:
                    calls.append(part.size)
                return json.dumps(
                    {
                        "annotations": [
                            {
                                "class": 0,
                                "x": 0.25,
                                "y": 0.3,
                                "width": 0.1,
                                "height": 0.1,
                            }
                        ],
                        "uncertain_targets": [
                            {
                                "x": 0.5,
                                "y": 0.5,
                                "width": 0.1,
                                "height": 0.1,
                                "reason": "字符不清",
                            }
                        ],
                    }
                )

            boxes, unknown, _, analysis = recognize(
                standard,
                root / "original.png",
                root / "original.png",
                "tiles",
                root,
                invoke,
                lambda *_: None,
            )
            self.assertEqual(calls, [(1536, 1000), (1536, 1000)])
            self.assertTrue(analysis["coverage_complete"])
            self.assertEqual(len(boxes), 2)
            self.assertEqual(len(unknown), 2)
            self.assertAlmostEqual(boxes[0]["width"], 0.0768)
            self.assertAlmostEqual(sorted(b["x"] for b in boxes)[1], 0.424)

    def test_partial_failure_is_not_successful_empty_background(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Image.new("RGB", (3000, 4000)).save(root / "image.jpg")
            standard = {
                "classes": ["U"],
                "annotations": [
                    {"class": 0, "x": 0.1, "y": 0.1, "width": 0.1, "height": 0.1}
                ],
                "instructions": "test",
            }
            calls = []

            def invoke(*_):
                calls.append(1)
                if len(calls) > 1:
                    raise ValueError("模型服务超时")
                return '{"annotations":[],"note":"未检出"}'

            boxes, _, note, analysis = recognize(
                standard,
                root / "image.jpg",
                root / "image.jpg",
                "tiles",
                root,
                invoke,
                lambda *_: None,
            )
            self.assertEqual(boxes, [])
            self.assertFalse(analysis["coverage_complete"])
            self.assertEqual(analysis["attempted_parts"], 3)
            self.assertIn("覆盖不完整", note)
            with self.assertRaisesRegex(ValueError, "均未产生有效响应"):
                recognize(
                    standard,
                    root / "image.jpg",
                    root / "image.jpg",
                    "tiles",
                    root,
                    lambda *_: "not json",
                    lambda *_: None,
                )


class DetailApiTests(unittest.TestCase):
    setUp = fixtures.AgentTests.setUp

    def test_reference_groups_preserve_coverage_partition_and_queued_samples(self):
        import io

        fixtures.AgentTests.configure(self)
        saved = self.client.get("/annotation/workspace").json()
        workspace = {key: saved[key] for key in ("revision", "classes", "current_image_id")}
        workspace["images"] = [
            {key: image[key] for key in ("asset_id", "name", "annotations")}
            for image in saved["images"]
        ]
        workspace["classes"].append("terminal")

        def upload(name, color, annotations):
            buffer = io.BytesIO()
            Image.new("RGB", (100, 100), color).save(buffer, "PNG")
            result = self.client.post("/annotation/workspace/images", files={
                "file": (name + ".png", buffer.getvalue(), "image/png")
            })
            self.assertEqual(result.status_code, 201, result.text)
            identity = result.json()["id"]
            workspace["images"].append({"asset_id": identity, "name": name + ".png", "annotations": annotations})
            return identity

        blue = upload("side", "blue", [{**self.box, "class": 1}])
        green = upload("same-board", "green", [])
        yellow = upload("other-board", "yellow", [])
        draft = self.client.put("/annotation/workspace", json=workspace)
        self.assertEqual(draft.status_code, 200, draft.text)

        def save_standard(asset_id, name):
            response = self.client.post("/agents/standards", json={
                "asset_id": asset_id, "name": name, "instructions": "框住目标"
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["id"]

        front_id = save_standard(self.asset["id"], "正拍")
        side_id = save_standard(blue, "侧拍")
        group_response = self.client.post("/agents/standard-groups", json={
            "name": "板型 A", "standard_ids": [front_id, side_id],
        })
        self.assertEqual(group_response.status_code, 200, group_response.text)
        group = group_response.json()
        self.assertEqual(group["diagnostics"]["missing_classes"], [])
        self.assertEqual(group["diagnostics"]["repeated_classes"], [])
        self.assertEqual(self.client.get("/agents/standard-groups", headers={"x-user": "bob"}).json(), [])
        self.assertEqual(self.client.post("/agents/standard-groups", json={
            "name": "过期标准", "standard_ids": [self.standard["id"]],
        }).status_code, 409)
        assignment = [
            {"group_id": group["id"], "asset_ids": [green]},
            {"standard_id": side_id, "asset_ids": [yellow]},
        ]
        body = {"assignments": assignment, "allow_image_transfer": True}
        estimate = self.client.post("/agents/annotation/estimate", json=body)
        self.assertEqual(estimate.status_code, 200, estimate.text)
        self.assertEqual(estimate.json()["request_count"], 2)
        self.assertEqual([item["standard_ids"] for item in estimate.json()["groups"]],
                         [[front_id, side_id], [side_id]])
        self.assertEqual(store.list_tasks(), [])
        self.assertEqual(self.client.post("/agents/annotation/estimate", headers={"x-user": "bob"},
                                          json=body).status_code, 404)
        self.assertEqual(self.client.post("/agents/annotation", json=body).status_code, 422)
        self.assertEqual(self.client.post("/agents/annotation/estimate", json={
            "assignments": [assignment[0], {**assignment[1], "asset_ids": [green]}],
        }).status_code, 422)

        def enqueue(mode):
            response = self.client.post("/agents/annotation", json={
                **body, "detail_mode": mode, "standard_review_confirmed": True,
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        whole_task, tiled_task = enqueue("whole"), enqueue("tiles")
        changed = self.client.put(f"/agents/standard-groups/{group['id']}", json={
            "name": "改名后的组", "standard_ids": [side_id],
        })
        self.assertEqual(changed.status_code, 200, changed.text)
        original = self.client.get("/annotation/workspace").json()
        calls = []

        def inspect_request(_agent, prompt, images, **_kwargs):
            pixels = []
            for path in images:
                with Image.open(path) as image:
                    if path.name.startswith("reference-"):
                        pixels.append([image.getpixel((15, 35)), image.getpixel((527, 35))])
                    else:
                        pixels.append(image.getpixel((0, 0)))
            calls.append((prompt, pixels))
            return json.dumps({"annotations": [self.box], "uncertain_targets": []})

        with patch("core.vision_agents.call_model", side_effect=inspect_request):
            for task in (whole_task, tiled_task):
                result = annotation_job(task["config"], task["task_id"])
                self.assertEqual(result["summary"]["box_count"], 2)
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[0][1], [(255, 255, 255), (0, 0, 255), (0, 128, 0)])
        self.assertEqual(calls[1][1], [(0, 0, 255), (255, 255, 0)])
        self.assertIn("正拍", calls[2][0])
        self.assertNotIn("正拍", calls[3][0])
        self.assertGreater(calls[2][1][0][0][0], 240)
        self.assertLess(calls[2][1][0][1][0], 15)
        self.assertLess(calls[3][1][0][0][0], 15)
        self.assertEqual(self.client.get("/annotation/workspace").json(), original)
        candidates = self.client.get("/agents/candidates").json()
        self.assertTrue(all(item["reference_name"] == "板型 A" for item in candidates if item["asset_id"] == green))

    def task(self, **changes):
        fixtures.AgentTests.configure(self)
        return self.client.post(
            "/agents/annotation",
            json={
                "standard_id": self.standard["id"],
                "asset_ids": [self.asset["id"]],
                "engine": "vision",
                "allow_image_transfer": True,
                **changes,
            },
        )

    def test_standard_coverage_requires_ack_without_relabeling(self):
        standard = store.get_resource("annotation-standard:" + self.standard["id"])
        workspace = store.get_resource("annotation-workspace:" + self.owner)
        standard["classes"].append("V")
        workspace["classes"].append("V")
        standard["annotations"].append(dict(self.box))
        store.save_resource(
            "annotation-standard:" + standard["id"], "annotation_standard", standard
        )
        store.save_resource(
            "annotation-workspace:" + self.owner, "annotation_workspace", workspace
        )
        diagnostics = self.client.get("/agents/standards").json()[0]["diagnostics"]
        self.assertEqual(diagnostics["missing_classes"], ["V"])
        self.assertEqual(diagnostics["repeated_classes"], ["screw"])
        self.assertEqual(self.task(detail_mode="tiles").status_code, 422)
        self.assertEqual(
            self.task(detail_mode="tiles", standard_review_confirmed=True).status_code,
            200,
        )
        self.assertEqual(
            store.get_resource("annotation-standard:" + standard["id"])["annotations"],
            standard["annotations"],
        )

    def test_estimate_is_local_owner_scoped_and_does_not_enqueue(self):
        body = {
            "standard_id": self.standard["id"],
            "asset_ids": [self.asset["id"]],
            "detail_mode": "tiles",
        }
        with patch(
            "core.vision_agents.call_model",
            side_effect=AssertionError("估算不能发送图片"),
        ):
            response = self.client.post("/agents/annotation/estimate", json=body)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["request_count"], 1)
        self.assertEqual(store.list_tasks(), [])
        self.assertEqual(
            self.client.post(
                "/agents/annotation/estimate", json=body, headers={"x-user": "bob"}
            ).status_code,
            404,
        )

    def test_uncertain_targets_are_separate_and_require_manual_confirmation(self):
        task = self.task(detail_mode="tiles").json()
        unknown = {
            "x": 0.5,
            "y": 0.5,
            "width": 0.2,
            "height": 0.1,
            "reason": "线号不清",
        }
        with patch(
            "core.vision_agents.call_model",
            return_value=json.dumps(
                {"annotations": [self.box], "uncertain_targets": [unknown]}
            ),
        ):
            result = annotation_job(task["config"], task["task_id"])
        self.assertEqual(result["summary"]["box_count"], 1)
        self.assertEqual(result["summary"]["uncertain_count"], 1)
        candidate = self.client.get("/agents/candidates").json()[0]
        self.assertEqual(len(candidate["annotations"]), 1)
        self.assertEqual(candidate["uncertain_targets"][0]["reason"], "线号不清")
        workspace = self.client.get("/annotation/workspace").json()
        self.assertEqual(len(workspace["images"][0]["annotations"]), 1)
        url = "/agents/candidates/" + candidate["id"] + "/review"
        body = {
            "decision": "accept",
            "revision": workspace["revision"],
            "annotations": [self.box],
        }
        self.assertEqual(self.client.post(url, json=body).status_code, 422)
        body["uncertain_confirmed"] = True
        self.assertEqual(self.client.post(url, json=body).status_code, 200)

    def test_empty_candidate_summary_and_invalid_output_are_distinct(self):
        task = self.task().json()
        with patch(
            "core.vision_agents.call_model",
            return_value='{"annotations":[],"note":"文字不清楚"}',
        ):
            result = annotation_job(task["config"], task["task_id"])
        self.assertEqual(result["summary"]["empty_images"], 1)
        candidate = self.client.get("/agents/candidates").json()[0]
        self.assertEqual(candidate["result_kind"], "empty")
        self.assertEqual(candidate["status"], "pending")
        with patch("core.vision_agents.call_model", return_value="not json"):
            with self.assertRaisesRegex(ValueError, "未返回有效标注"):
                annotation_job(task["config"], task["task_id"])
