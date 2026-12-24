"""自有 Cookie 会话与接口授权；网站账号和工位凭据分别认证。"""
import asyncio
import contextlib
import hashlib
import logging
import os
import secrets
import time
import uuid
from urllib.parse import urlsplit
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from core.store import connection, now
from core import identity
from core.authorization import required_permission, account_allowed

bootstrap = identity.bootstrap
password_hash = identity.password_hash
router = APIRouter(prefix='/auth', tags=['auth'])
WS_RECHECK_SECONDS = 15


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@router.post('/login')
def login(data: Login, response: Response, request: Request):
    actor = request.client.host if request.client else 'unknown'
    with connection() as db:
        failures = db.execute("SELECT count(*) FROM audit WHERE actor=? AND action='login' AND status=401 AND julianday('now')-julianday(timestamp)<5.0/1440", (actor,)).fetchone()[0]
        if failures >= 10:
            raise HTTPException(429, '登录失败过多，请5分钟后重试')
        row = db.execute('SELECT * FROM auth_users WHERE username=?', (data.username,)).fetchone()
        valid = row and row['enabled'] and identity.valid_password(data.password, row['password'])
        db.execute('INSERT INTO audit(timestamp,actor,action,resource,status) VALUES(?,?,?,?,?)', (now(), actor, 'login', data.username, 200 if valid else 401))
        if valid:
            token = secrets.token_urlsafe(32)
            expires = time.time() + identity.SESSION_SECONDS
            db.execute('DELETE FROM auth_sessions WHERE expires<?', (time.time(),))
            # 重复登录只替换当前浏览器会话，不踢掉其他独立设备。
            old = request.cookies.get(identity.COOKIE, '')
            db.execute('DELETE FROM auth_sessions WHERE token=?', (hashlib.sha256(old.encode()).hexdigest(),))
            db.execute('INSERT INTO auth_sessions VALUES(?,?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), row['id'], expires, now()))
            user = identity.user_info(db, row)
    if not valid:
        raise HTTPException(401, '用户名或密码错误，或账号已停用')
    response.set_cookie(identity.COOKIE, token, path='/', httponly=True,
                        secure=os.getenv('COOKIE_SECURE', 'false').lower() == 'true', samesite='strict', max_age=identity.SESSION_SECONDS)
    response.headers['Cache-Control'] = 'no-store'
    return {**user, 'expires_at': expires}


@router.get('/me')
def me(request: Request):
    return request.state.user


@router.post('/logout')
def logout(request: Request, response: Response):
    token = request.cookies.get(identity.COOKIE, '')
    with connection() as db:
        db.execute('DELETE FROM auth_sessions WHERE token=?', (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(identity.COOKIE, path='/')
    return {'ok': True}


class PasswordChange(BaseModel):
    oldPassword: str = Field(max_length=256)
    newPassword: str = Field(min_length=12, max_length=256)
    confirmPassword: str | None = None


@router.post('/password')
def change_password(data: PasswordChange, request: Request, response: Response):
    if data.confirmPassword is not None and data.confirmPassword != data.newPassword:
        raise HTTPException(422, '两次输入的新密码不一致')
    with connection() as db:
        row = db.execute('SELECT password FROM auth_users WHERE id=?', (request.state.user['user_id'],)).fetchone()
        if not identity.valid_password(data.oldPassword, row['password']):
            raise HTTPException(400, '原密码错误')
        db.execute('UPDATE auth_users SET password=? WHERE id=?', (password_hash(data.newPassword), request.state.user['user_id']))
        identity.revoke_sessions(db, request.state.user['user_id'])
    response.delete_cookie(identity.COOKIE, path='/')
    return {'ok': True}


# 旧本地客户端可继续通过该入口创建账号；仍受 SystemUsers 权限约束。
class UserInput(Login):
    role: str = 'reader'


@router.post('/users')
def create_legacy_user(data: UserInput, request: Request):
    identity.require(request.state.user, 'SystemUsers')
    identity.check_password(data.password)
    if data.role not in ('admin', 'operator', 'reader'):
        raise HTTPException(422, '角色不合法')
    if data.role == 'admin' and not request.state.user['is_superadmin']:
        raise HTTPException(403, '只有管理员可以授予管理员角色')
    with connection() as db:
        if db.execute('SELECT 1 FROM auth_users WHERE username=?', (data.username,)).fetchone():
            raise HTTPException(409, '用户名已存在')
        identity.insert_user(db, data.username, data.username, password_hash(data.password), [data.role])
    return {'username': data.username, 'role': data.role}


@router.get('/audit')
def audit(request: Request):
    identity.require(request.state.user, 'SystemAudit')
    with connection() as db:
        return [dict(row) for row in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 200')]


def permission_for(path, method):
    if path.startswith('/system/'):
        area = path.split('/')[2]
        return {'users': 'SystemUsers', 'roles': 'SystemRoles', 'menus': 'SystemMenus', 'audit': 'SystemAudit'}.get(area)
    if path in ('/auth/me', '/auth/logout', '/auth/password', '/navigation') or path.startswith('/profile/'):
        return 'authenticated'
    if path == '/auth/users':
        return 'SystemUsers'
    if path == '/auth/audit':
        return 'SystemAudit'
    permission = required_permission(path, method)
    if permission == 'task':
        from core.store import get_task
        task = get_task(path.rsplit('/', 1)[-1])
        if method == 'DELETE':
            return 'VisionAdmin'
        return {'training': 'VisionTrain', 'export': 'VisionExport', 'frames': 'VisionAnnotate',
                'annotation_agent': 'VisionAnnotate', 'training_report': 'VisionTrain'}.get(task['kind']) if task else 'VisionTrain'
    return permission


class AccessMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        from starlette.requests import HTTPConnection
        from starlette.responses import JSONResponse
        path = scope['path']
        if path.startswith('/vision-api/'):
            path = path[len('/vision-api'):]
            scope = {**scope, 'path': path, 'raw_path': path.encode('utf-8')}
        request = HTTPConnection(scope)
        method = scope.get('method', 'WS')
        public = (path == '/health' and method in ('GET', 'HEAD')) or (path == '/auth/login' and method == 'POST') or (
            method in ('GET', 'HEAD') and path in ('/docs', '/redoc', '/openapi.json', '/docs/oauth2-redirect'))
        token = request.cookies.get(identity.COOKIE, '')
        user = await asyncio.to_thread(identity.session_user, token) if token and not public else None
        device = path.startswith('/edge/device/')
        if device:
            user = None
            authorization = request.headers.get('authorization', '')
            if authorization.startswith('Bearer '):
                digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
                with connection() as db:
                    row = db.execute('''SELECT id,name FROM edge_devices WHERE token_hash=? AND enabled=1
                        AND NOT EXISTS (SELECT 1 FROM edge_device_deletions WHERE device_id=edge_devices.id)''', (digest,)).fetchone()
                if row:
                    user = {'username': row['id'], 'role': 'device', 'device_id': row['id']}
        permission = permission_for(path, method) if not device and not public else None
        error = None
        mutating = method not in ('GET', 'HEAD', 'OPTIONS')
        # 同源代理保留 Host；Cookie 接口拒绝跨站写入和跨站 WebSocket 握手。
        origin = request.headers.get('origin')
        if not device and mutating and ((origin and urlsplit(origin).netloc != request.headers.get('host')) or request.headers.get('sec-fetch-site') == 'cross-site'):
            error = (403, '请求来源不被允许')
        elif path == '/auth/platform-session':
            error = (404, '已改为独立登录，请更新前端')
        elif not public:
            if not user:
                error = (401, '请先登录')
            elif not device and not account_allowed(user, path, method):
                error = (403, '该账号无权使用此功能')
            elif not device and permission != 'authenticated' and (not permission or permission not in user['permissions']):
                error = (403, '当前账号没有执行此操作的权限')
        request_id = uuid.uuid4().hex
        if error:
            with connection() as db:
                db.execute('INSERT INTO audit(timestamp,actor,action,resource,status,request_id) VALUES(?,?,?,?,?,?)',
                           (now(), user['username'] if user else 'anonymous', method, path, error[0], request_id))
            if scope['type'] == 'websocket':
                return await send({'type': 'websocket.close', 'code': 4403 if error[0] == 403 else 4401})
            return await JSONResponse({'detail': error[1]}, status_code=error[0])(scope, receive, send)
        scope.setdefault('state', {})['user'] = user
        status = 101
        disconnected = False
        started = time.monotonic()

        async def tracked_receive():
            nonlocal disconnected
            message = await receive()
            if message['type'] == 'websocket.disconnect':
                disconnected = True
            return message

        async def tracked_send(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
                message.setdefault('headers', []).append((b'x-request-id', request_id.encode()))
                if not public:
                    message['headers'] = [(k, v) for k, v in message['headers'] if k.lower() != b'cache-control'] + [(b'cache-control', b'private, no-store')]
            await send(message)

        try:
            if scope['type'] == 'websocket' and not device:
                handler = asyncio.create_task(self.app(scope, tracked_receive, tracked_send))
                try:
                    while not handler.done():
                        await asyncio.wait({handler}, timeout=WS_RECHECK_SECONDS)
                        if handler.done():
                            break
                        current = await asyncio.to_thread(identity.session_user, token)
                        if not current or not account_allowed(current, path, method) or (permission != 'authenticated' and permission not in current['permissions']):
                            handler.cancel()
                            with contextlib.suppress(asyncio.CancelledError):
                                await handler
                            status = 4401 if not current else 4403
                            await send({'type': 'websocket.close', 'code': status})
                            break
                    if not handler.cancelled():
                        await handler
                finally:
                    # 断开后让路由完成相机释放；不能再次 cancel 正在执行的 finally。
                    import anyio
                    with anyio.CancelScope(shield=True):
                        if not handler.done():
                            if not disconnected and not handler.cancelling():
                                handler.cancel()
                            with contextlib.suppress(asyncio.CancelledError):
                                await handler
            else:
                await self.app(scope, receive, tracked_send)
        finally:
            logging.getLogger('requests').info('request_id=%s method=%s path=%s status=%s duration_ms=%.1f', request_id, method, path, status, (time.monotonic()-started)*1000)
            if mutating and path != '/auth/login':
                with connection() as db:
                    db.execute('INSERT INTO audit(timestamp,actor,action,resource,status,request_id) VALUES(?,?,?,?,?,?)', (now(), user['username'] if user else 'anonymous', method, path, status, request_id))
