"""大数据集限制回归：不创建巨型测试文件，以请求头和小压缩包验证边界。"""
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI, Request, HTTPException
from fastapi.testclient import TestClient
from core.limits import upload_limit, BodyLimitMiddleware
from core.paths import extract_zip


class DatasetLimitsTests(unittest.TestCase):
    def test_chunked_limit_has_an_http_response(self):
        app = FastAPI()
        app.add_middleware(BodyLimitMiddleware)

        @app.post('/upload/video')
        async def video(request: Request):
            return {'bytes': len(await request.body())}

        with patch.dict(os.environ, {'MAX_UPLOAD_BYTES': '100'}), TestClient(app) as client:
            too_large = client.post('/upload/video', content=iter([b'a' * 1024**2, b'b' * 101]))
            self.assertNotIn('content-length', too_large.request.headers)
            self.assertEqual(too_large.status_code, 413)
            self.assertIn('上传文件超过大小限制', too_large.json()['detail'])
            self.assertEqual(client.post('/upload/video', content=iter([b'a' * 50])).json(), {'bytes': 50})
    def test_default_dataset_size_and_other_uploads_remain_separate(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(upload_limit(dataset=True), 5 * 1024**3)
            self.assertEqual(upload_limit(), 100 * 1024**2)
            app = FastAPI(); app.add_middleware(BodyLimitMiddleware)

            @app.post('/upload/dataset')
            async def dataset(request: Request):
                return {'bytes': len(await request.body())}

            @app.post('/upload/video')
            async def video():
                return {}

            with TestClient(app) as client:
                # 300 MiB 已超过旧上限；请求体不分配同等内存，仅验证前置限制。
                headers = {'Content-Length': str(300 * 1024**2)}
                self.assertEqual(client.post('/upload/dataset', content=b'test', headers=headers).status_code, 200)
                self.assertEqual(client.post('/upload/video', content=b'test', headers=headers).status_code, 413)
                self.assertEqual(client.post('/upload/dataset', headers={'Content-Length':str(6 * 1024**3)}).status_code, 413)

    def test_configured_extract_size_and_entries_are_enforced(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder)/'dataset.zip'
            with zipfile.ZipFile(archive, 'w') as stream:
                stream.writestr('images/a.txt', '1234')
                stream.writestr('labels/a.txt', '1234')
            with patch.dict(os.environ, {'MAX_EXTRACT_BYTES':'20','MAX_EXTRACT_ENTRIES':'1'}):
                with self.assertRaises(HTTPException) as error:
                    extract_zip(archive, Path(folder)/'extracted')
                self.assertEqual(error.exception.status_code, 413)
                self.assertIn('条目', error.exception.detail)
            with patch.dict(os.environ, {'MAX_EXTRACT_BYTES':'4','MAX_EXTRACT_ENTRIES':'10'}):
                with self.assertRaises(HTTPException) as error:
                    extract_zip(archive, Path(folder)/'extracted')
                self.assertIn('解压后', error.exception.detail)
            with patch.dict(os.environ, {'MAX_EXTRACT_BYTES':'20','MAX_EXTRACT_ENTRIES':'10'}):
                extract_zip(archive, Path(folder)/'extracted')
                self.assertEqual((Path(folder)/'extracted/labels/a.txt').read_text(), '1234')
