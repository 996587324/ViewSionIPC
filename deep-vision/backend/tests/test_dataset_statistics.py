"""包装目录、嵌套图片、背景标签及训练集划分保持回归。"""
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from utils.dataset_utils import DatasetManager


class DatasetStatisticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = DatasetManager(str(self.root))

    def populate(self, root):
        for split in ('train', 'val', 'test'):
            for kind in ('images', 'labels'):
                (root/split/kind/'camera1').mkdir(parents=True)
            (root/split/'images/camera1/a.WEBP').write_bytes(b'original')
            (root/split/'labels/camera1/a.txt').write_text('0 .5 .5 .2 .2\n0 .1 .1 .8 .1 .5 .9\n')
            (root/split/'labels/background.txt').write_text('')
        (root/'dataset.yaml').write_text('path: .\ntrain: train/images\nval: val/images\nnames: [part]\n')
        (root/'classes.txt').write_text('part')

    def test_wrapped_dataset_and_old_empty_splits_keep_original_partitions(self):
        wrapped = self.root/'yolo_dataset_verified'; self.populate(wrapped)
        for split in ('train', 'val', 'test'):
            (self.root/split/'images').mkdir(parents=True)
            (self.root/split/'labels').mkdir()
        self.assertTrue(self.manager.normalize_root(self.root))
        self.assertFalse(self.manager.normalize_root(self.root), '重复导入处理必须幂等')
        self.assertTrue(self.manager.validate_structure(self.root))
        for split in ('train', 'val', 'test'):
            self.assertEqual((self.root/split/'images/camera1/a.WEBP').read_bytes(), b'original')
        stats = self.manager.analyze_dataset(self.root)
        self.assertEqual(stats['image_count'], 3)
        self.assertEqual(stats['label_count'], 6)
        self.assertEqual(stats['annotation_count'], 6, '空标签不计目标，分割与检测每行都计目标')
        self.assertGreater(stats['size'], 0)

    def test_recursive_statistics_does_not_trust_empty_outer_directories(self):
        self.populate(self.root/'wrapped')
        (self.root/'train').mkdir(); (self.root/'val').mkdir()
        stats = self.manager.analyze_dataset(self.root)
        self.assertEqual(stats['image_count'],3)
        self.assertEqual(stats['annotation_count'],6)

    def test_wrapper_conflicts_do_not_overwrite_existing_files(self):
        self.populate(self.root/'wrapped')
        (self.root/'train').mkdir(); (self.root/'train/existing.txt').write_text('keep')
        with self.assertRaises(HTTPException):
            self.manager.normalize_root(self.root)
        self.assertEqual((self.root/'train/existing.txt').read_text(), 'keep')
        self.assertTrue((self.root/'wrapped/dataset.yaml').exists())
