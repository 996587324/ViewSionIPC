"""独立身份切换后，旧后台票据与会话不得绕过登录。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from core.security import AccessMiddleware, router

class PlatformBoundaryTests(unittest.TestCase):
    def test_old_bridge_and_cookies_are_not_accepted(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'DATABASE_PATH':str(Path(directory)/'test.db')}):
            app=FastAPI(); app.add_middleware(AccessMiddleware); app.include_router(router)
            app.get('/models')(lambda: {})
            with TestClient(app) as client, patch('core.platform_auth._verify_user') as verify:
                for method in ('post','delete'):
                    response=getattr(client,method)('/vision-api/auth/platform-session',headers={'Authorization':'Bearer old-token'})
                    self.assertEqual(response.status_code,404)
                client.cookies.set('vision_platform_session','old-cookie')
                self.assertEqual(client.get('/vision-api/models').status_code,401)
                self.assertEqual(client.get('/models').status_code,401)
                verify.assert_not_called()
                self.assertEqual(client.post('/vision-api/auth/platform-session',headers={'Origin':'https://another.example'}).status_code,403)
