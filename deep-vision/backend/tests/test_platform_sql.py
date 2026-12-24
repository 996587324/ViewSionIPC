"""Regression checks for SQL-backed vision sessions."""

import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import jwt
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from core.platform_sql import _resolve_permissions
from core.security import AccessMiddleware, router

KEY = "test-only-vision-signing-key-32-bytes"


class SqlVisionAuthTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        settings = patch.dict(os.environ, {
            "DATABASE_PATH": str(Path(temporary.name) / "test.db"),
            "VISION_PLATFORM_AUTH_SOURCE": "sql",
            "VISION_PLATFORM_JWT_KEY": KEY,
            "VISION_PLATFORM_JWT_ISSUER": "fixture-issuer",
            "VISION_PLATFORM_JWT_AUDIENCE": "fixture-audience",
        })
        settings.start()
        self.addCleanup(settings.stop)
        app = FastAPI()
        app.add_middleware(AccessMiddleware)
        app.include_router(router)
        app.get("/models")(lambda: {})
        app.post("/train")(lambda: {})
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def exchange(self, key=KEY, **overrides):
        claims = {
            "Id": "user-guid", "SessionId": "session-guid", "AppCode": "A",
            "TokenPurpose": "app", "iss": "fixture-issuer", "aud": "fixture-audience",
            "exp": int(time.time()) + 600, **overrides
        }
        token = jwt.encode(claims, key, algorithm="HS256")
        return self.client.post("/vision-api/auth/platform-session", headers={"Authorization": f"Bearer {token}"})

    def test_legacy_sql_tokens_never_query_shared_database(self):
        with patch('core.platform_sql.read_identity') as query:
            for token in ({}, {'AppCode':'B'}, {'TokenPurpose':'portal'}):
                self.assertEqual(self.exchange(**token).status_code,404)
            self.client.cookies.set('vision_platform_sql_session','old-cookie')
            self.assertEqual(self.client.get('/vision-api/models').status_code,401)
            query.assert_not_called()

    def test_direct_grant_takes_precedence_until_role_cutover(self):
        row = {"direct_id": 1, "direct_enabled": True, "cutover_user_id": None,
               "use_legacy": True, "all_resources": True, "permissions_json": '["VisionRead"]',
               "permission_keys": "VisionAnnotate"}
        role = {"permission_keys": "VisionInfer",
                "definition_json": '{"Enabled":true,"Permissions":["VisionReview"],"AllResources":true}',
                "scope_json": None, "resource_group_id": None, "group_app_code": None,
                "group_scope_json": None}
        self.assertEqual(_resolve_permissions(row, [role]), (["VisionRead", "VisionAnnotate", "VisionInfer"], True))
        row["direct_enabled"] = False
        with self.assertRaises(HTTPException):
            _resolve_permissions(row, [role])
        row["cutover_user_id"] = "user-guid"
        self.assertEqual(_resolve_permissions(row, [role]), (["VisionReview"], True))
        role["scope_json"] = '{"AllResources":false}'
        self.assertEqual(_resolve_permissions(row, [role]), (["VisionReview"], False))
