"""训练覆盖审查与参数传递回归，不加载模型或实际训练。"""
import tempfile
import json
import unittest
from pathlib import Path
from PIL import Image
from pydantic import ValidationError
from core.dataset_audit import audit_dataset
from core.schemas import TrainingConfig
from core.training_options import build_training_options


class TrainingReviewTests(unittest.TestCase):
    def test_independent_patience_and_augmentation_reach_training_engine(self):
        config = TrainingConfig(epochs=40, patience=30, img_size=1024, batch_size=2,
                                horizontal_flip=0, vertical_flip=0, mosaic=.2, learning_rate=.001)
        options=build_training_options(config.model_dump(), 'fixture', cuda_available=False)
        self.assertEqual(options['patience'],30)
        self.assertEqual(options['imgsz'],1024)
        self.assertEqual(options['batch'],2)
        self.assertEqual(options['fliplr'],0)
        self.assertEqual(options['flipud'],0)
        self.assertEqual(options['mosaic'],.2)
        self.assertEqual(options['device'],'cpu')
        self.assertEqual(options['save_period'],-1)
        self.assertEqual(build_training_options({'patience':0}, 'fixture', cuda_available=True)['patience'],0)
        self.assertEqual(build_training_options({}, 'fixture', cuda_available=True)['device'],'0')
        for field,value in [('patience',-1),('horizontal_flip',2),('mosaic',-1)]:
            with self.assertRaises(ValidationError): TrainingConfig(**{field:value})

    def test_coverage_distinguishes_unknown_empty_images_and_valid_annotations(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'dataset.yaml').write_text('names: [T, S]\n')
            for kind in ('images','labels'): (root/'train'/kind).mkdir(parents=True)
            for name in ('one','empty','missing'):
                Image.new('RGB',(600,800)).save(root/f'train/images/{name}.jpg')
            (root/'train/labels/one.txt').write_text('0 .5 .5 .1 .1\n1 .1 .1 .2 .1 .2 .2 .1 .2\n')
            (root/'train/labels/empty.txt').write_text('')
            before=(root/'train/labels/one.txt').read_bytes()
            result=audit_dataset(root)
            train=result['splits']['train']
            self.assertEqual(train['images'],3)
            self.assertEqual(train['annotated_images'],1)
            self.assertEqual(result['empty_images'],2)
            self.assertEqual(result['missing_labels'],1)
            self.assertEqual(train['objects_per_class'],{0:1,1:1})
            self.assertEqual((root/'train/labels/one.txt').read_bytes(),before)
            (root/'review_manifest.json').write_text(json.dumps({'review_required':True}))
            self.assertTrue(audit_dataset(root)['review_required'])
            (root/'train/labels/one.txt').write_text('99 NaN .5 .2 .2')
            self.assertTrue(audit_dataset(root)['issues'])
