"""大图边界、并发释放、缩略图与原分辨率 ROI 坐标回归。"""
import io
import threading
import unittest
from unittest.mock import patch
from PIL import Image
from fastapi import HTTPException
from core import image_policy
from core.visual_workspace import decode_image
from tests.test_visual_debug import VisualTests


class PolicyTests(unittest.TestCase):
    def test_default_and_exact_boundaries(self):
        self.assertEqual(image_policy.MAX_PIXELS, 64000000)
        image_policy.validate_dimensions(8000, 8000)
        with self.assertRaises(HTTPException): image_policy.validate_dimensions(8001, 8000)
        with self.assertRaises(HTTPException): image_policy.validate_dimensions(20001, 1)
        image_policy.validate_bytes(image_policy.MAX_BYTES)
        with self.assertRaises(HTTPException): image_policy.validate_bytes(image_policy.MAX_BYTES+1)

    def test_operation_slot_covers_full_operation_reenters_and_releases_after_failure(self):
        slot = threading.BoundedSemaphore(1)
        entered = threading.Event()
        with patch.object(image_policy, '_slots', slot):
            with image_policy.image_slot():
                with image_policy.image_slot():
                    self.assertFalse(slot.acquire(blocking=False))
                def compete():
                    try:
                        with image_policy.image_slot(): entered.set()
                    except HTTPException as error: self.assertEqual(error.status_code, 503)
                thread = threading.Thread(target=compete); thread.start(); thread.join()
                self.assertFalse(entered.is_set())
            try:
                with image_policy.image_slot(): raise RuntimeError('test')
            except RuntimeError: pass
            self.assertTrue(slot.acquire(blocking=False)); slot.release()


class LargeImageTests(unittest.TestCase):
    setUp = VisualTests.setUp
    tearDown = VisualTests.tearDown

    def test_24mp_original_preserved_preview_small_and_reference_survives(self):
        data = io.BytesIO()
        with Image.new('RGB', (6000, 4000), 'white') as image: image.save(data, format='JPEG')
        response = self.client.post('/visual-debug/frames', files={'file': ('24mp.jpg',data.getvalue(),'image/jpeg')})
        self.assertEqual(response.status_code, 201, response.text)
        frame = response.json(); self.assertEqual((frame['width'],frame['height']), (6000,4000))
        preview = self.client.get('/visual-debug/frames/'+frame['id']+'/preview')
        self.assertEqual(Image.open(io.BytesIO(preview.content)).size, (1600,1067))
        self.assertEqual(self.bob.get('/visual-debug/frames/'+frame['id']+'/preview').status_code, 404)
        settings = dict(model_ref=self.reference, mode='model', inference_mode='crop', image_width=6000,image_height=4000,
                        crops=[dict(name='小目标',x=1000,y=1000,width=128,height=64)])
        recipe = self.client.post('/visual-debug/recipes',json=dict(name='大图配方',version='1.0',settings=settings,reference_frame_id=frame['id']))
        self.assertEqual(recipe.status_code, 201, recipe.text)
        result = self.client.post('/visual-debug/photo',data={'prepared_frame_id':frame['id'],'recipe_run':__import__('json').dumps({'recipe_id':recipe.json()['id']})})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['detections'][0]['x'],1040)
        reference = self.client.get('/visual-debug/recipes/'+recipe.json()['id']+'/reference')
        self.assertEqual(Image.open(io.BytesIO(reference.content)).size,(1600,1067))
        self.assertEqual(self.bob.post('/visual-debug/photo',data={'prepared_frame_id':frame['id']}).status_code,404)

    def test_policy_endpoint_bytes_and_exif_orientation(self):
        self.assertEqual(self.client.get('/visual-debug/image-policy').json()['max_pixels'],64000000)
        with patch.object(image_policy, 'MAX_BYTES', 10):
            response = self.client.post('/visual-debug/frames', files={'file': ('bad.jpg',b'a'*11,'image/jpeg')})
            self.assertEqual(response.status_code,413)
        data=io.BytesIO()
        with Image.new('RGB',(120,80),'red') as image:
            exif=image.getexif(); exif[274]=6; image.save(data,format='JPEG',exif=exif)
        frame=decode_image(data.getvalue())
        self.assertEqual(frame.shape[:2],(120,80))

    def test_saved_images_and_preview_support_chinese_paths(self):
        from core.visual_workspace import read_frame, preview_asset
        path = self.root/'参考原图.png'
        Image.new('RGB',(2000,1000),'white').save(path)
        self.assertEqual(read_frame(path).shape[:2],(1000,2000))
        with Image.open(preview_asset(path)) as image:
            self.assertEqual(image.size,(1600,800))


if __name__ == '__main__': unittest.main()
