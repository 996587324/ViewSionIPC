import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from core import store, training_pause as pause


class TrainingPauseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, DATABASE_PATH=str(root / 'qa.db')))
        self.last = root / 'last.pt'
        data = root / 'dataset.yaml'
        self.enterContext(patch.object(pause, 'paths', return_value=(self.last, data)))
        self.last.write_bytes(b'checkpoint')
        data.write_text('names: [test]')
        store.save_resource('dataset-version:test', 'dataset_version', {'snapshot': str(root)})
        store.create_task('test', 'training', {'training': {'epochs': 120}})
        store.claim('qa')

    def test_persist_and_continue_once(self):
        pause.request_pause('test')
        store.update_task('test', 'running', 20, 'epoch')
        self.assertTrue(pause.save_pause('test', 7, 120))
        store.update_task('test', 'failed', 0, 'late update')
        store.recover_stale()
        self.assertEqual(store.get_task('test')['status'], 'paused')
        self.assertIsNone(store.claim('other'))
        self.assertEqual(pause.resume('test')['status'], 'pending')
        with self.assertRaises(HTTPException):
            pause.resume('test')
        task = store.claim('other')
        self.assertEqual(task['config']['checkpoint']['epoch'], 7)
        self.assertEqual(task['config']['training']['epochs'], 120)

    def test_changed_checkpoint_is_rejected(self):
        pause.request_pause('test')
        pause.save_pause('test', 1, 120)
        self.last.write_bytes(b'changed')
        with self.assertRaises(HTTPException):
            pause.resume('test')
        self.assertEqual(store.get_task('test')['status'], 'paused')

    def test_cancel_wins(self):
        pause.request_pause('test')
        store.cancel('test')
        self.assertFalse(pause.save_pause('test', 7, 120))
        self.assertEqual(store.get_task('test')['status'], 'cancelling')
