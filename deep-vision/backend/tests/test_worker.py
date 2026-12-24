import json
import os
import subprocess
import sys
import time
from pathlib import Path
from test_platform import IsolatedTest
from core import store

WORKER = Path(__file__).resolve().parents[1]/'compute_worker.py'


class WorkerTests(IsolatedTest):
    def test_running_task_cancellation_stops_the_child(self):
        store.create_task('cancel-worker','export',{'model_path':'models/missing.pt','config':{'format':'torchscript'}})
        with (self.root/'cancel.log').open('w', encoding='utf-8') as log:
            process=subprocess.Popen([sys.executable,str(WORKER)], stdout=log, stderr=log,
                                     env={**os.environ,'WORKER_ONCE':'true','PYTHONUTF8':'1'})
            try:
                deadline=time.monotonic()+15
                while store.get_task('cancel-worker')['status']=='pending' and time.monotonic()<deadline:
                    time.sleep(.05)
                self.assertEqual(store.get_task('cancel-worker')['status'],'running')
                store.cancel('cancel-worker')
                self.assertEqual(self.wait_for_task('cancel-worker',20)['status'],'cancelled')
                process.wait(15)
                self.assertEqual(process.returncode,0)
            finally:
                if process.poll() is None:
                    import psutil
                    for child in psutil.Process(process.pid).children(recursive=True):
                        child.kill()
                    process.kill()
                    process.wait()

    def wait_for_task(self, task_id, timeout):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            task = store.get_task(task_id)
            if task['status'] in ('completed', 'failed', 'cancelled'):
                return task
            time.sleep(.25)
        self.fail(f'worker timeout: {store.get_task(task_id)}')

    def run_worker(self, task_id, timeout=45):
        with (self.root/'worker.log').open('w', encoding='utf-8') as log:
            process = subprocess.Popen([sys.executable, str(WORKER)], stdout=log, stderr=log, env={**os.environ, "WORKER_ONCE": "true", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
            try:
                result = self.wait_for_task(task_id, timeout)
                process.wait(20)
                self.assertEqual(result['status'], 'completed', (result, (self.root/'worker.log').read_text(encoding='utf-8', errors='replace')))
                return result
            finally:
                if process.poll() is None:
                    import psutil
                    try:
                        children = psutil.Process(process.pid).children(recursive=True)
                    except psutil.NoSuchProcess:
                        children = []
                    for child in children:
                        try:
                            child.terminate()
                        except psutil.NoSuchProcess:
                            pass
                    psutil.wait_procs(children, timeout=10)
                    for child in children:
                        if child.is_running():
                            child.kill()
                    process.terminate()
                try:
                    process.wait(15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    def test_real_frame_extraction_in_separate_worker(self):
        import cv2
        import numpy as np
        path = self.root/'static/videos/test.avi'
        path.parent.mkdir(parents=True)
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 10, (64, 64))
        self.assertTrue(writer.isOpened())
        for index in range(20):
            writer.write(np.full((64,64,3),index*10,dtype=np.uint8))
        writer.release()
        store.create_task('frames-test','frames', {'video_id':'test','video_path':str(path),'frame_interval':2,'max_frames':3})
        result = self.run_worker('frames-test')
        self.assertEqual(result['results']['extracted_frames'],3)
        self.assertEqual(len(list((self.root/'static/frames/frames-test').glob('*.jpg'))),3)

    def test_real_cpu_training_when_requested(self):
        if os.getenv('RUN_ML_SMOKE') != '1':
            self.skipTest('set RUN_ML_SMOKE=1 for real one-epoch CPU training')
        import numpy as np
        from PIL import Image
        from ultralytics import YOLO
        import yaml
        model = self.root/'models/smoke.pt'
        YOLO('yolo11n.yaml').save(model)
        dataset = self.root/'datasets/smoke'
        for split in ('train','val'):
            (dataset/split/'images').mkdir(parents=True)
            (dataset/split/'labels').mkdir()
            for index in range(2):
                Image.fromarray(np.full((64,64,3),100+index*30,dtype=np.uint8)).save(dataset/split/'images'/f'{index}.jpg')
                (dataset/split/'labels'/f'{index}.txt').write_text('0 0.5 0.5 0.4 0.4\n')
        (dataset/'classes.txt').write_text('0: band\n', encoding='utf-8')
        original = (dataset/'train/labels/0.txt').read_bytes()
        store.create_task('training-smoke','training',{'dataset_path':str(dataset),'training':{'model_name':str(model),'epochs':1,'img_size':64,'batch_size':2,'device':'cpu','project_name':'端子识别测试','class_names':[], 'auto_export_onnx':False}})
        result = self.run_worker('training-smoke',180)
        self.assertTrue(Path(result['results']['model_path']).is_file())
        self.assertEqual(Path(result['results']['model_path']).name,'端子识别测试.pt')
        self.assertEqual(len(list(Path(result['results']['model_path']).parent.glob('*.pt'))),1)
        self.assertTrue(Path(result['results']['model_path']).resolve().is_relative_to(self.root/'runs/train'))
        self.assertEqual(yaml.safe_load(Path(result['results']['config_path']).read_text())['names'], {0: 'band'})
        self.assertEqual((dataset/'train/labels/0.txt').read_bytes(),original)
        self.assertIsNotNone(store.get_resource('model:training-smoke'))
        # 本测试单独检查导出；独立报告任务已由报告测试覆盖，避免占用WORKER_ONCE的执行槽。
        for queued in store.list_tasks():
            if queued['kind'] == 'training_report': store.cancel(queued['task_id'])
        store.create_task('export-smoke','export',{'model_path':result['results']['model_path'],
                          'config':{'format':'torchscript','optimize':False,'half_precision':False,'img_size':64}})
        exported = self.run_worker('export-smoke',90)
        self.assertTrue(Path(exported['results']['exported_files'][0]).is_file())
        self.assertEqual(Path(exported['results']['exported_files'][0]).stem,'端子识别测试')
        store.create_task('onnx-smoke','export',{'model_path':result['results']['model_path'],
                          'training_task_id':'training-smoke',
                          'config':{'format':'onnx','optimize':False,'half_precision':False,'img_size':64}})
        onnx_result = self.run_worker('onnx-smoke',90)
        artifact = Path(onnx_result['results']['exported_files'][0])
        self.assertEqual(artifact.name,'端子识别测试.onnx')
        from routers.edge import inspect_onnx
        self.assertEqual(inspect_onnx(artifact)['labels'],['band'])
