"""Enforce request size before multipart parsing, including chunked bodies."""
import os
from fastapi import HTTPException
from starlette.responses import JSONResponse


def upload_limit(*, dataset=False):
    if dataset:
        return int(os.getenv('MAX_DATASET_UPLOAD_BYTES', str(5 * 1024**3)))
    return int(os.getenv('MAX_UPLOAD_BYTES', str(100 * 1024**2)))


def upload_limit_message(maximum):
    return f'上传文件超过大小限制（{maximum / 1024**2:g} MiB）'


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        is_dataset = scope['method'] == 'POST' and scope['path'] == '/upload/dataset'
        file_limit = upload_limit(dataset=is_dataset)
        if scope['path'] == '/visual-debug/recipes/import-package':
            from core.image_policy import MAX_BYTES
            file_limit += MAX_BYTES + 2 * 1024**2
        maximum = file_limit + 1024**2
        detail = upload_limit_message(file_limit)
        headers = dict(scope.get('headers', []))
        try:
            length = int(headers.get(b'content-length', b'0'))
        except ValueError:
            length = maximum + 1
        if length > maximum:
            return await JSONResponse({'detail': detail}, status_code=413)(scope, receive, send)
        total = 0

        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get('body', b''))
            if total > maximum:
                raise HTTPException(413, detail)
            return message

        await self.app(scope, limited_receive, send)
