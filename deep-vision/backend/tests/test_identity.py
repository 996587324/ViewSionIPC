"""独立认证的行为测试：权限、会话撤销、历史归属及设备隔离。"""
import hashlib
import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from PIL import Image
from core import identity, store
from core.security import AccessMiddleware, router as auth_router
from routers.identity_admin import router as admin_router


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {'DATABASE_PATH': str(Path(self.temp.name) / 'platform.db'),
                                     'ADMIN_PASSWORD': 'independent-admin-password',
                                     'VISION_PLATFORM_AUTH_SOURCE': 'sql',
                                     'VISION_PLATFORM_USERINFO_URL': 'http://unreachable.invalid'})
        env.start(); self.addCleanup(env.stop)
        identity.bootstrap()
        app = FastAPI(); app.add_middleware(AccessMiddleware)
        app.include_router(auth_router); app.include_router(admin_router)

        @app.post('/train')
        def train():
            return {'ok': True}

        @app.post('/export')
        def export():
            return {'ok': True}

        @app.post('/edge/releases')
        def publish():
            return {'ok': True}

        @app.get('/models')
        def models():
            return []

        @app.post('/edge/device/session')
        def machine():
            return {'ok': True}

        @app.websocket('/ws/realtime/test')
        async def stream(ws: WebSocket):
            await ws.accept(); await ws.send_json({'ok': True}); await ws.close()

        @app.websocket('/ws/realtime/live')
        async def live(ws: WebSocket):
            await ws.accept(); await ws.send_json({'ok': True})
            try:
                while True:
                    await ws.receive_text()
            except WebSocketDisconnect:
                pass

        self.app = app
        self.admin = self.client()
        login = self.admin.post('/vision-api/auth/login', json={'username': 'admin', 'password': 'independent-admin-password'})
        self.assertEqual(login.status_code, 200, login.text)
        self.assertIn('HttpOnly', login.headers['set-cookie'])
        self.admin_id = login.json()['user_id']

    def client(self):
        client = TestClient(self.app)
        self.addCleanup(client.close)
        return client

    def create(self, name='alice', roles=None):
        data = {'username': name, 'display_name': name, 'password': 'independent-user-password', 'roles': roles or ['trainer'], 'enabled': True}
        response = self.admin.post('/vision-api/system/users', json=data)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()['id'], data

    def login(self, name='alice', password='independent-user-password'):
        client = self.client()
        response = client.post('/vision-api/auth/login', json={'username': name, 'password': password})
        self.assertEqual(response.status_code, 200, response.text)
        return client

    def test_managed_accounts(self):
        engineer, data = self.create('eng', ['engineer'])
        tech, tech_data = self.create('tech', ['technician'])
        eng = self.login('eng')
        client = self.login('tech')
        self.assertEqual([m['id'] for m in client.get('/navigation').json()], ['Dashboard'])
        self.assertEqual(client.get('/visual-debug/iot/trace').status_code, 403)
        self.assertEqual(client.get('/datasets').status_code, 403)
        self.assertNotEqual(client.get('/visual-debug/models').status_code, 403)
        self.assertEqual(eng.put('/system/users/'+self.admin_id, json=tech_data).status_code, 403)
        self.assertEqual(eng.put('/system/users/'+tech, json=data).status_code, 403)
        self.assertEqual(eng.post('/system/roles', json={'name':'x'}).status_code, 403)
        self.assertEqual(eng.post('/auth/users', json={}).status_code, 403)
        url = '/system/users/'+tech+'/access'
        self.assertEqual(eng.get(url).json()['routes'], [])
        self.assertEqual(eng.put(url, json={'restrictions':['btn:detect']}).status_code, 200)
        self.assertEqual(client.get('/auth/me').status_code, 401)
        self.assertEqual(self.login('tech').post('/visual-debug/photo').status_code, 403)
        url = '/system/users/'+engineer+'/access'
        self.assertEqual(eng.put(url, json={'restrictions':[]}).status_code, 403)
        self.assertEqual(self.admin.put(url, json={'restrictions':['VisionTraining','btn:grant']}).status_code, 200)
        eng = self.login('eng')
        self.assertNotIn('VisionTraining', eng.get('/navigation').text)
        self.assertEqual(eng.post('/train').status_code, 403)
        self.assertEqual(eng.put('/system/users/'+tech+'/access', json={'restrictions':[]}).status_code, 403)

    def test_independent_login_and_both_prefixes_share_authorization(self):
        self.assertEqual(self.admin.get('/vision-api/auth/me').json()['user_id'], self.admin_id)
        self.assertEqual(self.admin.get('/auth/me').json()['user_id'], self.admin_id)
        self.assertEqual(self.admin.post('/vision-api/auth/platform-session').status_code, 404)
        self.assertEqual(self.client().get('/vision-api/models').status_code, 401)
        self.assertEqual(self.client().get('/system/users').status_code, 401)

    def test_role_permissions_are_checked_on_server_and_navigation(self):
        self.create(); alice = self.login()
        for prefix in ('', '/vision-api'):
            self.assertEqual(alice.post(prefix + '/train').status_code, 200)
            self.assertEqual(alice.post(prefix + '/edge/releases').status_code, 403)
            self.assertEqual(alice.get(prefix + '/system/users').status_code, 403)
        nav = alice.get('/vision-api/navigation').json()
        self.assertNotIn('System', [node['name'] for node in nav])
        self.assertEqual(alice.get('/vision-api/auth/audit').status_code, 403)
        self.assertEqual(self.admin.get('/vision-api/auth/audit').status_code, 200)

    def test_password_change_logout_disable_and_reset_revoke_sessions(self):
        user_id, data = self.create()
        alice = self.login(); second = self.login()
        changed = alice.post('/vision-api/auth/password', json={'oldPassword': data['password'], 'newPassword': 'new-independent-password'})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(second.get('/vision-api/auth/me').status_code, 401)
        alice = self.login(password='new-independent-password')
        data['password'] = 'reset-independent-password'
        self.assertEqual(self.admin.put('/vision-api/system/users/' + user_id, json=data).status_code, 200)
        self.assertEqual(alice.get('/vision-api/auth/me').status_code, 401)
        alice = self.login(password=data['password'])
        data['enabled'] = False
        self.assertEqual(self.admin.put('/system/users/' + user_id, json=data).status_code, 200)
        self.assertEqual(alice.get('/auth/me').status_code, 401)
        self.assertEqual(alice.post('/auth/login', json={'username': 'alice', 'password': data['password']}).status_code, 401)

    def test_last_administrator_and_self_delete_protected(self):
        data = {'username': 'admin', 'display_name': '管理员', 'roles': ['reader'], 'enabled': True}
        self.assertEqual(self.admin.put('/system/users/' + self.admin_id, json=data).status_code, 409)
        self.assertEqual(self.admin.delete('/system/users/' + self.admin_id).status_code, 409)
        self.assertIn('admin', self.admin.get('/auth/me').json()['roles'])
        self.assertEqual(self.admin.put('/system/roles/admin', json={'name': '管理员'}).status_code, 409)

    def test_delegated_user_manager_cannot_escalate(self):
        role = self.admin.post('/system/roles', json={'name': '用户管理员', 'permissions': ['SystemUsers'], 'menu_ids': ['User']}).json()['id']
        self.create(roles=[role]); alice = self.login()
        self.assertEqual(alice.get('/system/users').status_code, 200)
        data = {'username': 'evil', 'display_name': 'evil', 'password': 'independent-user-password', 'roles': ['admin']}
        self.assertEqual(alice.post('/system/users', json=data).status_code, 403)
        self.assertEqual(alice.get('/system/users/role-options').json(), [{'id': role, 'name': '用户管理员'}])

    def test_role_change_immediately_denies_operations_and_websocket(self):
        role_data = {'name': '测试推理', 'permissions': ['VisionRead', 'VisionInfer'], 'menu_ids': ['VisionInference']}
        role = self.admin.post('/system/roles', json=role_data).json()['id']
        self.create(roles=[role]); alice = self.login()
        with alice.websocket_connect('/vision-api/ws/realtime/test') as socket:
            self.assertTrue(socket.receive_json()['ok'])
        role_data['permissions'] = ['VisionRead']
        self.assertEqual(self.admin.put('/system/roles/' + role, json=role_data).status_code, 200)
        with self.assertRaises(WebSocketDisconnect):
            with alice.websocket_connect('/ws/realtime/test'):
                pass

    def test_menus_persist_and_components_cannot_be_injected(self):
        self.assertEqual(self.admin.put('/system/menus/VisionModels', json={'title': '模型仓库', 'icon': '', 'sort': 1, 'enabled': False}).status_code, 200)
        nav = self.admin.get('/navigation').json()
        vision = next(node for node in nav if node['name'] == 'Vision')
        self.assertNotIn('VisionModels', [node['name'] for node in vision['children']])
        self.assertEqual(self.admin.put('/system/menus/Console', json={'title': '工作台', 'enabled': False}).status_code, 409)
        self.assertEqual(self.admin.put('/system/menus/User', json={'title': '用户', 'component': '/evil'}).status_code, 422)

    def test_active_socket_closes_after_account_is_disabled(self):
        user_id, data = self.create(); alice = self.login()
        with patch('core.security.WS_RECHECK_SECONDS', .05):
            with alice.websocket_connect('/vision-api/ws/realtime/live') as socket:
                self.assertTrue(socket.receive_json()['ok'])
                data['enabled'] = False
                self.assertEqual(self.admin.put('/system/users/' + user_id, json=data).status_code, 200)
                with self.assertRaises(WebSocketDisconnect) as error:
                    socket.receive_json()
                self.assertEqual(error.exception.code, 4401)

    def test_avatar_uses_own_cookie_and_persists(self):
        image = io.BytesIO(); Image.new('RGB', (16, 16), 'white').save(image, format='PNG')
        result = self.admin.post('/vision-api/profile/avatar', files={'file': ('avatar.png', image.getvalue(), 'image/png')})
        self.assertEqual(result.status_code, 200, result.text)
        version = result.json()['avatarVersion']
        self.assertEqual(self.admin.get('/profile/avatar/info').json()['avatarVersion'], version)
        response = self.admin.get('/vision-api/profile/avatar')
        self.assertEqual(response.headers['content-type'], 'image/png')
        self.assertEqual(Image.open(io.BytesIO(response.content)).size, (16, 16))
        self.assertEqual(self.client().get('/profile/avatar').status_code, 401)
        self.assertEqual(self.admin.post('/profile/avatar/reset').status_code, 200)
        self.assertEqual(self.admin.get('/profile/avatar').status_code, 204)

    def test_csrf_and_legacy_tokens_are_rejected(self):
        self.assertEqual(self.admin.post('/train', headers={'Origin': 'http://evil.example'}).status_code, 403)
        self.assertEqual(self.admin.post('/train', headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        other = self.client(); other.cookies.set('vision_platform_session', 'legacy')
        self.assertEqual(other.get('/vision-api/models').status_code, 401)
        self.assertEqual(other.get('/models', headers={'Authorization': 'Bearer legacy-token'}).status_code, 401)

    def test_device_credentials_do_not_grant_website_access(self):
        with store.connection() as db:
            db.execute("INSERT INTO edge_devices(id,name,product,station,token_hash) VALUES(?,?,?,?,?)", ('W01', 'W01', 'AC', 'W01', hashlib.sha256(b'device-secret').hexdigest()))
        machine = self.client(); headers = {'Authorization': 'Bearer device-secret'}
        self.assertEqual(machine.post('/edge/device/session', headers=headers).status_code, 200)
        self.assertEqual(machine.get('/vision-api/system/users', headers=headers).status_code, 401)
        self.assertEqual(self.admin.post('/edge/device/session').status_code, 401)

    def test_expiration_and_logout(self):
        self.create(); alice = self.login(); second = self.login()
        self.assertEqual(alice.post('/auth/logout').status_code, 200)
        self.assertEqual(alice.get('/auth/me').status_code, 401)
        self.assertEqual(second.get('/auth/me').status_code, 200)
        with store.connection() as db:
            db.execute('UPDATE auth_sessions SET expires=?', (time.time() - 1,))
        self.assertEqual(second.get('/auth/me').status_code, 401)


class MigrationTests(unittest.TestCase):
    def test_cached_users_keep_workspace_identity_without_same_name_merge(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'DATABASE_PATH': str(Path(directory) / 'platform.db')}):
            with store.connection() as db:
                db.execute('INSERT INTO users VALUES(?,?,?)', ('admin', identity.password_hash('old-local-password'), 'admin'))
                db.execute('INSERT INTO platform_sessions VALUES(?,?,?,?,?,?)', ('cached', 'old-session', 'old-user-77', 'admin', '[]', 1))
            identity.bootstrap(); identity.bootstrap()
            with store.connection() as db:
                rows = db.execute('SELECT * FROM auth_users').fetchall()
            self.assertEqual(len(rows), 2)
            local = next(row for row in rows if row['username'] == 'admin')
            imported = next(row for row in rows if row['legacy_user_id'])
            self.assertTrue(identity.valid_password('old-local-password', local['password']))
            self.assertEqual(local['workspace_identity'], 'local:admin')
            self.assertFalse(imported['enabled'])
            self.assertNotEqual(local['id'], imported['id'])
            self.assertEqual(identity.workspace_key(dict(imported)), hashlib.sha256(b'platform:old-user-77').hexdigest())

    def test_fresh_admin_uses_generated_password_and_bootstrap_preserves_it(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'DATABASE_PATH': str(Path(directory) / 'platform.db'), 'ADMIN_PASSWORD': ''}):
            identity.bootstrap()
            password_file = Path(directory) / 'admin-initial-password.txt'
            generated = password_file.read_text(encoding='utf-8').splitlines()[1].split('：', 1)[1]
            identity.bootstrap()
            with store.connection() as db:
                row = db.execute("SELECT * FROM auth_users WHERE username='admin'").fetchone()
            self.assertNotEqual(generated, '123')
            self.assertTrue(identity.valid_password(generated, row['password']))


if __name__ == '__main__':
    unittest.main()
