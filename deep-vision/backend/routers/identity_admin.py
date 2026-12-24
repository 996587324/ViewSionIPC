"""独立用户、角色、菜单和个人头像接口。写入事务保护最后一位管理员。"""
import io
import json
import sqlite3
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field
from core import identity
from core.store import connection

router = APIRouter(tags=['identity administration'])


class UserSave(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: str = Field(min_length=1, max_length=64, pattern=r'^[\w.@-]+$')
    display_name: str = Field(min_length=1, max_length=100)
    enabled: bool = True
    roles: list[str] = Field(default_factory=list, max_length=100)
    password: str | None = Field(default=None, min_length=12, max_length=256)


class RoleSave(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default='', max_length=500)
    permissions: list[str] = Field(default_factory=list, max_length=100)
    menu_ids: list[str] = Field(default_factory=list, max_length=100)


class MenuSave(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=100)
    icon: str = Field(default='', max_length=100)
    sort: int = Field(default=0, ge=0, le=10000)
    enabled: bool = True


def role_assignment(db, actor, roles):
    """用户管理员不能借分配角色获得自己没有的权限。"""
    if {'engineer', 'technician'} & set(roles) and len(set(roles)) != 1:
        raise HTTPException(422, '工程师和技术员须单独使用')
    if 'engineer' in actor['roles'] and set(roles) != {'technician'}:
        raise HTTPException(403, '工程师只能管理技术员')
    for role in set(roles):
        if not db.execute('SELECT 1 FROM auth_roles WHERE id=?', (role,)).fetchone():
            raise HTTPException(422, '选择的角色不存在')
        permissions = {r[0] for r in db.execute('SELECT permission FROM auth_role_permissions WHERE role_id=?', (role,))}
        if not actor['is_superadmin'] and (role in ('admin', 'engineer') or not permissions.issubset(actor['permissions'])):
            raise HTTPException(403, '不能授予高于当前账号的权限')


def user_record(db, row):
    return {key: row[key] for key in ('id', 'username', 'display_name', 'enabled', 'created_at', 'legacy_user_id')} | {
        'roles': [r[0] for r in db.execute('SELECT role_id FROM auth_user_roles WHERE user_id=?', (row['id'],))]}


@router.get('/navigation')
def navigation(request: Request):
    return identity.menu_tree(request.state.user)


class AccountLimits(BaseModel):
    restrictions: list[str] = Field(max_length=1500)


def access_target(db, actor, uid):
    row = db.execute('SELECT * FROM auth_users WHERE id=?', (uid,)).fetchone()
    if not row:
        raise HTTPException(404, '账号不存在')
    target = identity.user_info(db, row)
    if not actor['is_superadmin'] and not (
            'engineer' in actor['roles'] and target['roles'] == ['technician']):
        raise HTTPException(403, '无权管理该账号')
    return target


@router.get('/system/users/{uid}/access')
def account_access(uid: str, request: Request):
    with connection() as db:
        target = access_target(db, request.state.user, uid)
        routes = [{'id': item['id'], 'name': item['title']}
                  for group in identity.menu_tree({**target, 'restrictions': []})
                  for item in group.get('children', []) if item['id'] != 'Console']
        return dict(routes=routes, restrictions=target['restrictions'], roles=target['roles'])


@router.put('/system/users/{uid}/access')
def update_access(uid: str, data: AccountLimits, request: Request):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        target = access_target(db, request.state.user, uid)
        if uid == request.state.user['user_id']:
            raise HTTPException(409, '请由其他管理员调整本人权限')
        limits = set(data.restrictions)
        menus = {m[0] for m in identity.MENUS if m[1] and m[0] != 'Console'}
        if any(k not in menus and not (k.startswith('btn:') and len(k) <= 200) for k in limits):
            raise HTTPException(422, '权限编号无效')
        if 'technician' in target['roles'] and limits & menus:
            raise HTTPException(422, '技术员仅使用工作台')
        db.execute('INSERT OR REPLACE INTO account_limits VALUES(?,?)',
                   (uid, json.dumps(sorted(limits))))
        identity.revoke_sessions(db, uid)
    return {'ok': True}


@router.get('/system/users')
def users(search: str = '', current: int = 1, size: int = 20):
    current, size = max(1, current), max(1, min(size, 100))
    with connection() as db:
        condition = '%' + search[:100] + '%'
        total = db.execute('SELECT count(*) FROM auth_users WHERE username LIKE ? OR display_name LIKE ?', (condition, condition)).fetchone()[0]
        rows = db.execute('SELECT * FROM auth_users WHERE username LIKE ? OR display_name LIKE ? ORDER BY created_at,id LIMIT ? OFFSET ?',
                          (condition, condition, size, (current - 1) * size)).fetchall()
        return {'records': [user_record(db, row) for row in rows], 'total': total, 'current': current, 'size': size}


@router.get('/system/users/role-options')
def role_options(request: Request):
    with connection() as db:
        result = []
        for row in db.execute('SELECT id,name FROM auth_roles ORDER BY built_in DESC,id').fetchall():
            try:
                role_assignment(db, request.state.user, [row['id']])
                result.append(dict(row))
            except HTTPException:
                pass
        return result


@router.post('/system/users', status_code=201)
def create_user(data: UserSave, request: Request):
    if not data.password:
        raise HTTPException(422, '创建账号时必须设置密码')
    try:
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            role_assignment(db, request.state.user, data.roles)
            user_id = identity.insert_user(db, data.username, data.display_name, identity.password_hash(data.password), list(set(data.roles)), enabled=data.enabled)
        return {'id': user_id}
    except sqlite3.IntegrityError:
        raise HTTPException(409, '用户名已存在')


@router.put('/system/users/{user_id}')
def update_user(user_id: str, data: UserSave, request: Request):
    try:
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM auth_users WHERE id=?', (user_id,)).fetchone()
            if not row:
                raise HTTPException(404, '账号不存在')
            role_assignment(db, request.state.user, data.roles)
            existing_roles = [r[0] for r in db.execute('SELECT role_id FROM auth_user_roles WHERE user_id=?', (user_id,))]
            role_assignment(db, request.state.user, existing_roles)
            db.execute('UPDATE auth_users SET username=?,display_name=?,enabled=?,password=? WHERE id=?',
                       (data.username, data.display_name, data.enabled, identity.password_hash(data.password) if data.password else row['password'], user_id))
            db.execute('DELETE FROM auth_user_roles WHERE user_id=?', (user_id,))
            db.executemany('INSERT INTO auth_user_roles VALUES(?,?)', [(user_id, role) for role in set(data.roles)])
            if set(existing_roles) != set(data.roles):
                db.execute('DELETE FROM account_limits WHERE user_id=?', (user_id,))
            identity.ensure_admin_remains(db)
            # 改名不改变草稿归属；密码、角色、停用状态变动必须重新登录。
            if data.password or not data.enabled or set(existing_roles) != set(data.roles):
                identity.revoke_sessions(db, user_id)
        return {'ok': True}
    except sqlite3.IntegrityError:
        raise HTTPException(409, '用户名已存在')


@router.delete('/system/users/{user_id}')
def delete_user(user_id: str, request: Request):
    if user_id == request.state.user['user_id']:
        raise HTTPException(409, '不能删除当前登录账号')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM auth_users WHERE id=?', (user_id,)).fetchone():
            raise HTTPException(404, '账号不存在')
        role_assignment(db, request.state.user, [r[0] for r in db.execute('SELECT role_id FROM auth_user_roles WHERE user_id=?', (user_id,))])
        db.execute('DELETE FROM account_limits WHERE user_id=?', (user_id,))
        db.execute('DELETE FROM auth_users WHERE id=?', (user_id,))
        db.execute('DELETE FROM auth_user_roles WHERE user_id=?', (user_id,))
        identity.revoke_sessions(db, user_id)
        identity.ensure_admin_remains(db)
    return {'ok': True}


@router.get('/system/roles/catalog')
def permission_catalog(request: Request):
    return {'permissions': [{'id': key, 'name': label} for key, label in identity.PERMISSIONS.items()],
            'menus': [{'id': m[0], 'name': m[4]} for m in identity.MENUS if m[1] and m[0] != 'Console']}


@router.get('/system/roles')
def roles():
    with connection() as db:
        return [{**dict(row),
                 'permissions': [r[0] for r in db.execute('SELECT permission FROM auth_role_permissions WHERE role_id=?', (row['id'],))],
                 'menu_ids': [r[0] for r in db.execute('SELECT menu_id FROM auth_role_menus WHERE role_id=?', (row['id'],))]}
                for row in db.execute('SELECT * FROM auth_roles ORDER BY built_in DESC,id').fetchall()]


def save_role(db, role_id, data, actor):
    if not set(data.permissions).issubset(identity.PERMISSIONS) or not set(data.menu_ids).issubset(m[0] for m in identity.MENUS):
        raise HTTPException(422, '权限或菜单编号无效')
    if not actor['is_superadmin'] and not set(data.permissions).issubset(actor['permissions']):
        raise HTTPException(403, '不能授予高于当前账号的权限')
    db.execute('UPDATE auth_roles SET name=?,description=? WHERE id=?', (data.name, data.description, role_id))
    db.execute('DELETE FROM auth_role_permissions WHERE role_id=?', (role_id,))
    db.execute('DELETE FROM auth_role_menus WHERE role_id=?', (role_id,))
    db.executemany('INSERT INTO auth_role_permissions VALUES(?,?)', [(role_id, key) for key in set(data.permissions)])
    db.executemany('INSERT INTO auth_role_menus VALUES(?,?)', [(role_id, key) for key in set(data.menu_ids)])


@router.post('/system/roles', status_code=201)
def create_role(data: RoleSave, request: Request):
    role_id = uuid.uuid4().hex
    with connection() as db:
        db.execute('INSERT INTO auth_roles VALUES(?,?,?,0)', (role_id, data.name, data.description))
        save_role(db, role_id, data, request.state.user)
    return {'id': role_id}


@router.put('/system/roles/{role_id}')
def update_role(role_id: str, data: RoleSave, request: Request):
    if role_id in ('admin', 'engineer', 'technician'):
        raise HTTPException(409, '管控角色的基础权限固定，请在用户管理中按账号授权')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        role_assignment(db, request.state.user, [role_id])
        save_role(db, role_id, data, request.state.user)
    return {'ok': True}


@router.delete('/system/roles/{role_id}')
def delete_role(role_id: str, request: Request):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM auth_roles WHERE id=?', (role_id,)).fetchone()
        if not row:
            raise HTTPException(404, '角色不存在')
        if row['built_in']:
            raise HTTPException(409, '内置角色不可删除')
        role_assignment(db, request.state.user, [role_id])
        if db.execute('SELECT 1 FROM auth_user_roles WHERE role_id=?', (role_id,)).fetchone():
            raise HTTPException(409, '角色仍有用户使用，请先调整用户角色')
        for table in ('auth_roles', 'auth_role_permissions', 'auth_role_menus'):
            db.execute(f'DELETE FROM {table} WHERE {"id" if table == "auth_roles" else "role_id"}=?', (role_id,))
    return {'ok': True}


@router.get('/system/menus')
def menus(request: Request):
    return identity.menu_tree(request.state.user, management=True)


@router.put('/system/menus/{menu_id}')
def update_menu(menu_id: str, data: MenuSave):
    if menu_id in ('Dashboard', 'Console') and not data.enabled:
        raise HTTPException(409, '工作台是固定首页，不能停用')
    with connection() as db:
        result = db.execute('UPDATE auth_menus SET title=?,icon=?,sort=?,enabled=? WHERE id=?',
                            (data.title, data.icon, data.sort, int(data.enabled), menu_id))
        if not result.rowcount:
            raise HTTPException(404, '菜单不存在')
    return {'ok': True}


def avatar_path(user_id):
    import os
    return Path(os.getenv('DATABASE_PATH', 'state/platform.db')).resolve().parent / 'avatars' / (user_id + '.png')


@router.get('/profile/avatar/info')
def avatar_info(request: Request):
    return {'avatar': None, 'avatarVersion': request.state.user['avatarVersion']}


@router.get('/profile/avatar')
def avatar(request: Request):
    path = avatar_path(request.state.user['user_id'])
    if not path.is_file():
        return Response(status_code=204)
    return Response(path.read_bytes(), media_type='image/png')


@router.post('/profile/avatar')
async def upload_avatar(request: Request, file: UploadFile = File(...)):
    data = await file.read(2 * 1024**2 + 1)
    if len(data) > 2 * 1024**2:
        raise HTTPException(413, '头像不能超过 2 MiB')
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > 16_000_000:
                raise ValueError()
            image = image.convert('RGBA'); image.thumbnail((512, 512))
            output = io.BytesIO(); image.save(output, format='PNG')
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, '头像图片无效')
    path = avatar_path(request.state.user['user_id']); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(output.getvalue())
    version = uuid.uuid4().hex
    with connection() as db:
        db.execute('UPDATE auth_users SET avatar_version=? WHERE id=?', (version, request.state.user['user_id']))
    return {'avatar': None, 'avatarVersion': version}


@router.post('/profile/avatar/reset')
def reset_avatar(request: Request):
    avatar_path(request.state.user['user_id']).unlink(missing_ok=True)
    with connection() as db:
        db.execute('UPDATE auth_users SET avatar_version=NULL WHERE id=?', (request.state.user['user_id'],))
    return {'avatar': None, 'avatarVersion': None}
