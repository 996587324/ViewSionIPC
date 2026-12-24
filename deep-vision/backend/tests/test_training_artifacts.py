"""最佳权重保留、项目命名、旧模型兼容以及同名任务隔离回归。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from core import store, paths
from core.training_artifacts import finalize_best, model_stem, model_title


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.cwd = Path.cwd(); os.chdir(self.root)
        self.environment = patch.dict(os.environ, {'DATABASE_PATH':str(self.root/'state/platform.db')})
        self.environment.start(); self.base = patch.object(paths,'BASE',self.root); self.base.start()

    def tearDown(self):
        self.base.stop(); self.environment.stop(); os.chdir(self.cwd); self.temp.cleanup()

    def weights(self, name):
        run = self.root/'runs/train'/name
        (run/'weights').mkdir(parents=True)
        for filename,data in [('best.pt',b'best'),('last.pt',b'last'),('epoch0.pt',b'epoch'),('epoch10.pt',b'epoch')]:
            (run/'weights'/filename).write_bytes(data)
        (run/'results.csv').write_text('metrics\n')
        return run

    def register(self, task_id, path, title='电路板端子识别'):
        store.create_task(task_id,'training',{'training':{'project_name':title}})
        info = {'model_path':str(path),'training_config':{'project_name':title}}
        store.update_task(task_id,'completed',100,'完成',info)
        store.save_resource('model:'+task_id,'model_version',info)

    def test_best_bytes_preserved_named_by_project_and_evidence_untouched(self):
        run = self.weights('training-one')
        target = finalize_best(run,'电路板端子识别')
        self.assertEqual(target.name,'电路板端子识别.pt')
        self.assertEqual(target.read_bytes(),b'best')
        self.assertEqual(list((run/'weights').iterdir()),[target])
        self.assertEqual((run/'results.csv').read_text(),'metrics\n')

    def test_same_project_runs_do_not_overwrite_each_other_and_reserved_names_are_safe(self):
        first = finalize_best(self.weights('one'),'同名项目')
        second = finalize_best(self.weights('two'),'同名项目')
        self.assertNotEqual(first,second)
        self.assertTrue(first.exists() and second.exists())
        for name in ('../项目:a?','CON','NUL.pt','...','a/b\\c','项目名称.pt'):
            stem = model_stem(name)
            self.assertFalse(any(char in stem for char in '/\\:*?<>|"'))
            self.assertTrue(stem and stem not in ('.','..','CON','NUL'))
        self.assertEqual(model_stem('项目名称.pt'),'项目名称')
        # 项目名恰好为last时，重命名后的最佳文件不能被清理逻辑删掉。
        last = finalize_best(self.weights('three'),'last')
        self.assertEqual(last.read_bytes(),b'best')
        self.assertEqual(len(list(last.parent.glob('*.pt'))),1)

    def test_missing_best_does_not_remove_recovery_weights(self):
        run = self.weights('missing'); (run/'weights/best.pt').unlink()
        with self.assertRaises(RuntimeError): finalize_best(run,'project')
        self.assertTrue((run/'weights/last.pt').exists())

    def test_model_center_uses_project_title_and_never_resurrects_last(self):
        from routers.models import list_models
        run = self.weights('training-first')
        target = finalize_best(run,'电路板端子识别')
        self.register('first',target)
        legacy = self.weights('training-legacy')
        self.register('legacy',legacy/'weights/best.pt','空调外观检测')
        running = self.weights('training_running')
        store.create_task('running','training',{'training':{'project_name':'仍在训练'}})
        models = [item for item in list_models()['models'] if item['type']=='trained']
        self.assertEqual({item['display_name'] for item in models},{'电路板端子识别','空调外观检测'})
        self.assertTrue(all(item['weight_type']=='best' for item in models))
        self.assertEqual(model_title(legacy/'weights/best.pt'),'空调外观检测')
        (legacy/'weights/best.pt').unlink()
        models = [item for item in list_models()['models'] if item['type']=='trained']
        self.assertEqual([item['display_name'] for item in models],['电路板端子识别'])

    def test_export_uses_project_filename_and_preserves_training_weight(self):
        from core.jobs import export_job
        from core.visual_engine import available_models
        run = self.weights('training-export')
        source = run/'weights/best.pt'
        self.register('export-source',source,'空调定位')
        store.create_task('named-export','export',{})
        class FakeYOLO:
            def __init__(self, path):
                self.path = Path(path)
            def export(self, **options):
                self.path.with_suffix('.onnx').write_bytes(b'onnx')
                return str(self.path.with_suffix('.onnx'))
        with patch('ultralytics.YOLO',FakeYOLO):
            result = export_job({'model_path':str(source),'config':{'format':'onnx','optimize':False}},'named-export')
        artifact = Path(result['exported_files'][0])
        self.assertEqual(artifact.name,'空调定位.onnx')
        self.assertEqual(source.read_bytes(),b'best')
        store.update_task('named-export','completed',100,'完成',result)
        self.assertEqual(next(m['name'] for m in available_models() if m['ref']=='export:named-export'),'空调定位')
