"""视觉平台自有身份数据。此模块不访问外部身份接口或共享身份库。"""
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException
from core.store import connection, now

COOKIE = 'vision_session'
SESSION_SECONDS = 12 * 60 * 60
VISION_PERMISSIONS = {
    'VisionRead': '查看视觉数据', 'VisionAnnotate': '上传数据集与标注',
    'VisionTrain': '提交与停止训练', 'VisionInfer': '图片、视频与实时推理',
    'VisionExport': '导出模型', 'VisionReview': '审核样本与生成数据集',
    'VisionPublish': '发布与分配工位模型', 'VisionAdmin': '视觉业务管理',
}
PERMISSIONS = {**VISION_PERMISSIONS, 'SystemUsers': '管理用户', 'SystemRoles': '管理角色与授权',
               'SystemMenus': '管理菜单', 'SystemAudit': '查看操作记录'}

# 页面组件由服务端目录限定；菜单编辑只修改名称、排序和启用状态。
MENUS = [
    ('Dashboard', '', '/dashboard', '/index/index', '工作台', 'ri:dashboard-line', '', 0),
    ('Console', 'Dashboard', 'console', '/dashboard/console', '工作台', 'ri:dashboard-line', '', 0),
    ('Vision', '', '/vision', '/vision/VisionWorkspace', '视觉训练', 'ri:scan-2-line', 'VisionRead', 10),
    ('VisionDatasets', 'Vision', 'datasets', '/vision/views/Dataset', '数据集管理', 'ri:folder-image-line', 'VisionRead', 10),
    ('VisionAnnotation', 'Vision', 'annotation', '/vision/views/Annotation', '数据标注', 'ri:edit-box-line', 'VisionAnnotate', 20),
    ('VisionTraining', 'Vision', 'training', '/vision/views/Training', '模型训练', 'ri:cpu-line', 'VisionRead', 30),
    ('VisionModels', 'Vision', 'models', '/vision/views/ModelHub', '模型中心', 'ri:box-3-line', 'VisionRead', 40),
    ('VisionInference', 'Vision', 'inference', '/vision/views/VisualDebug', '视觉调试', 'ri:focus-3-line', 'VisionInfer', 50),
    ('VisionBarcodeTrace', 'Vision', 'barcode-trace', '/vision/views/BarcodeTrace', '条码追溯查询', 'ri:barcode-line', 'VisionInfer', 55),
    ('VisionMonitor', 'Vision', 'monitor', '/vision/views/Monitor', '实时监控', 'ri:vidicon-line', 'VisionInfer', 60),
    ('VisionPlans', 'Vision', 'plans', '/vision/views/Plans', '视觉方案', 'ri:git-branch-line', 'VisionRead', 70),
    ('VisionWorkcells', 'Vision', 'workcells', '/vision/views/Workcells', '工位联动与复核', 'ri:computer-line', 'VisionRead', 80),
    ('System', '', '/system', '/index/index', '系统管理', 'ri:settings-3-line', '', 20),
    ('User', 'System', 'user', '/system/user/index', '用户管理', 'ri:user-line', 'SystemUsers', 10),
    ('Role', 'System', 'role', '/system/role/index', '角色管理', 'ri:group-line', 'SystemRoles', 20),
    ('Menu', 'System', 'menu', '/system/menu/index', '菜单管理', 'ri:menu-line', 'SystemMenus', 30),
]


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 600000).hex()
    return f'{salt}${digest}'


def valid_password(password, encoded):
    return bool(encoded) and hmac.compare_digest(password_hash(password, encoded.split('$')[0]), encoded)


def check_password(password):
    if not 12 <= len(password) <= 256:
        raise HTTPException(422, '密码长度应为 12 至 256 位')


def bootstrap():
    """幂等建表。旧本地账号保留密码和草稿；缓存的后台账号只作停用导入。"""
    database = Path(os.getenv('DATABASE_PATH', 'state/platform.db')).resolve()
    if database.is_file():
        with closing(sqlite3.connect(database)) as source:
            migrated = source.execute("SELECT 1 FROM sqlite_master WHERE name='auth_users'").fetchone()
            backup = database.with_name(database.stem + '.before-independent-auth.db')
            if not migrated and not backup.exists():
                # 使用 SQLite 在线备份，包含 WAL 中已提交的数据，避免直接复制漏数据。
                with closing(sqlite3.connect(backup)) as destination:
                    source.backup(destination)
    with connection() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS account_limits (
          user_id TEXT PRIMARY KEY, restrictions TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS auth_users (
          id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
          password TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
          workspace_identity TEXT NOT NULL UNIQUE, legacy_user_id TEXT UNIQUE,
          created_at TEXT NOT NULL, avatar_version TEXT);
        CREATE TABLE IF NOT EXISTS auth_roles (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', built_in INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS auth_user_roles (user_id TEXT NOT NULL, role_id TEXT NOT NULL, PRIMARY KEY(user_id,role_id));
        CREATE TABLE IF NOT EXISTS auth_role_permissions (role_id TEXT NOT NULL, permission TEXT NOT NULL, PRIMARY KEY(role_id,permission));
        CREATE TABLE IF NOT EXISTS auth_role_menus (role_id TEXT NOT NULL, menu_id TEXT NOT NULL, PRIMARY KEY(role_id,menu_id));
        CREATE TABLE IF NOT EXISTS auth_sessions (
          token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS auth_menus (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, icon TEXT NOT NULL, sort INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS auth_migrations (id TEXT PRIMARY KEY, completed_at TEXT NOT NULL);
        ''')
        db.execute('BEGIN IMMEDIATE')
        for menu in MENUS:
            db.execute('INSERT OR IGNORE INTO auth_menus VALUES(?,?,?,?,1)', (menu[0], menu[4], menu[5], menu[7]))
        roles = {
            'admin': ('管理员', list(PERMISSIONS)),
            'engineer': ('工程师', list(PERMISSIONS)),
            'technician': ('技术员', ['VisionRead', 'VisionInfer']),
            'annotator': ('标注人员', ['VisionRead', 'VisionAnnotate']),
            'trainer': ('训练人员', ['VisionRead', 'VisionTrain', 'VisionExport', 'VisionInfer']),
            'reviewer': ('审核与发布人员', ['VisionRead', 'VisionReview', 'VisionPublish']),
            'reader': ('只读人员', ['VisionRead']),
            'operator': ('原本地操作员', ['VisionRead', 'VisionAnnotate', 'VisionTrain', 'VisionInfer', 'VisionExport']),
        }
        for key, (label, permissions) in roles.items():
            if db.execute('SELECT 1 FROM auth_roles WHERE id=?', (key,)).fetchone():
                continue
            db.execute('INSERT INTO auth_roles VALUES(?,?,?,1)', (key, label, '系统预置角色'))
            db.executemany('INSERT INTO auth_role_permissions VALUES(?,?)', [(key, p) for p in permissions])
            db.executemany('INSERT INTO auth_role_menus VALUES(?,?)', [(key, m[0]) for m in MENUS if key != 'technician' or m[0] in ('Dashboard','Console')])
        if not db.execute('SELECT 1 FROM auth_users LIMIT 1').fetchone():
            legacy = db.execute('SELECT * FROM users').fetchall()
            for row in legacy:
                import_local_user(db, row)
            if not legacy:
                password = os.getenv('ADMIN_PASSWORD', '')
                if password:
                    check_password(password)
                else:
                    password = secrets.token_urlsafe(20)
                    target = Path(os.getenv('DATABASE_PATH', 'state/platform.db')).resolve().parent / 'admin-initial-password.txt'
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text('初始账号：admin\n初始密码：' + password + '\n登录后请修改密码并删除本文件。\n', encoding='utf-8')
                    logging.getLogger(__name__).warning('初始管理员密码已保存至 %s', target)
                insert_user(db, 'admin', '管理员', password_hash(password), ['admin'])
        # 新页面沿用现有视觉调试菜单的授权，仅迁移一次。
        if not db.execute("SELECT 1 FROM auth_migrations WHERE id='barcode-trace-menu-v1'").fetchone():
            db.execute("INSERT OR IGNORE INTO auth_role_menus SELECT role_id, 'VisionBarcodeTrace' FROM auth_role_menus WHERE menu_id='VisionInference'")
            db.execute("INSERT INTO auth_migrations VALUES('barcode-trace-menu-v1',?)", (now(),))
        # 一次性从本机缓存导入，不查询 calmadmin，也不按同名账号合并。
        if not db.execute("SELECT 1 FROM auth_migrations WHERE id='cached-platform-users-v1'").fetchone():
            for row in db.execute('SELECT DISTINCT user_id,username FROM platform_sessions').fetchall():
                if db.execute('SELECT 1 FROM auth_users WHERE legacy_user_id=?', (row['user_id'],)).fetchone():
                    continue
                username = row['username'][:64]
                if db.execute('SELECT 1 FROM auth_users WHERE username=?', (username,)).fetchone():
                    username = username[:45] + '-legacy-' + uuid.uuid4().hex[:8]
                insert_user(db, username, row['username'], password_hash(secrets.token_urlsafe(32)), ['reader'],
                            enabled=False, workspace_identity=f"platform:{row['user_id']}", legacy_id=row['user_id'])
            db.execute("INSERT INTO auth_migrations VALUES('cached-platform-users-v1',?)", (now(),))


def insert_user(db, username, display_name, encoded_password, roles, *, enabled=True, workspace_identity=None, legacy_id=None):
    identity = uuid.uuid4().hex
    db.execute('INSERT INTO auth_users VALUES(?,?,?,?,?,?,?,?,NULL)',
               (identity, username, display_name, encoded_password, int(enabled), workspace_identity or f'vision:{identity}', legacy_id, now()))
    db.executemany('INSERT INTO auth_user_roles VALUES(?,?)', [(identity, role) for role in roles])
    return identity


def import_local_user(db, row):
    """兼容旧数据库；用户名不再作为新账号的业务归属主键。"""
    return insert_user(db, row['username'], row['username'], row['password'],
                       [row['role'] if row['role'] in ('admin', 'operator', 'reader') else 'reader'],
                       workspace_identity=f"local:{row['username']}")


def restrictions(db, uid):
    row = db.execute('SELECT restrictions FROM account_limits WHERE user_id=?', (uid,)).fetchone()
    return json.loads(row[0]) if row else []


def user_info(db, row):
    roles = [r[0] for r in db.execute('SELECT role_id FROM auth_user_roles WHERE user_id=?', (row['id'],))]
    permissions = {r[0] for r in db.execute('''SELECT DISTINCT p.permission FROM auth_role_permissions p
        JOIN auth_user_roles ur ON ur.role_id=p.role_id WHERE ur.user_id=?''', (row['id'],))}
    superadmin = 'admin' in roles
    if superadmin:
        permissions.update(PERMISSIONS)
    if 'VisionAdmin' in permissions:
        permissions.update(VISION_PERMISSIONS)
    if any(p in VISION_PERMISSIONS for p in permissions):
        permissions.add('VisionRead')
    return {'user_id': row['id'], 'userId': row['id'], 'username': row['username'], 'userName': row['display_name'],
            'accountKey': row['username'], 'roles': roles, 'permissions': sorted(permissions),
            'restrictions': restrictions(db, row['id']), 'permissionKeys': sorted(permissions), 'buttons': sorted(permissions),
            'role': 'admin' if 'VisionAdmin' in permissions else ('operator' if permissions - {'VisionRead'} else 'reader'),
            'is_superadmin': superadmin, 'workspace_identity': row['workspace_identity'],
            'legacy_user_id': row['legacy_user_id'], 'enabled': bool(row['enabled']),
            'avatar': None, 'avatarVersion': row['avatar_version'], 'systemName': '视觉训练平台'}


def session_user(cookie):
    if not cookie:
        return None
    with connection() as db:
        row = db.execute('''SELECT u.* FROM auth_sessions s JOIN auth_users u ON s.user_id=u.id
            WHERE s.token=? AND s.expires>? AND u.enabled=1''', (hashlib.sha256(cookie.encode()).hexdigest(), time.time())).fetchone()
        return user_info(db, row) if row else None


def require(user, permission):
    if not user or permission not in user.get('permissions', []):
        raise HTTPException(403, '当前账号没有执行此操作的权限')


def workspace_key(user):
    # 兼容已有平台身份生成的资源键；迁移账号保留原命名空间，文件无需搬动。
    identity = user.get('workspace_identity') or (f"platform:{user['user_id']}" if user.get('user_id') is not None else f"local:{user['username']}")
    return hashlib.sha256(identity.encode()).hexdigest()


def menu_tree(user, *, management=False):
    with connection() as db:
        settings = {r['id']: dict(r) for r in db.execute('SELECT * FROM auth_menus')}
        grants = {r[0] for r in db.execute('''SELECT DISTINCT m.menu_id FROM auth_role_menus m
            JOIN auth_user_roles ur ON ur.role_id=m.role_id WHERE ur.user_id=?''', (user['user_id'],))}
    def children(parent):
        result = []
        for key, p, path, component, title, icon, permission, sort in MENUS:
            if p != parent:
                continue
            if not management and key in user.get('restrictions', []):
                continue
            config = settings[key]
            if not management and (not config['enabled'] or (permission and permission not in user['permissions'])):
                continue
            nested = children(key)
            is_parent = any(m[1] == key for m in MENUS)
            if not management and key not in ('Dashboard', 'Console'):
                if is_parent and not nested:
                    continue
                if not is_parent and not user['is_superadmin'] and key not in grants:
                    continue
            node = {'id': key, 'name': key, 'path': path, 'component': component,
                    'title': config['title'], 'enabled': bool(config['enabled']), 'sort': config['sort'], 'permission': permission,
                    'meta': {'title': config['title'], 'icon': config['icon'], 'keepAlive': False, 'fixedTab': key == 'Console'}}
            if is_parent:
                node['children'] = nested
            result.append(node)
        return sorted(result, key=lambda node: node['sort'])
    return children('')


def ensure_admin_remains(db):
    if not db.execute('''SELECT 1 FROM auth_users u JOIN auth_user_roles r ON r.user_id=u.id
                         WHERE u.enabled=1 AND r.role_id='admin' LIMIT 1''').fetchone():
        raise HTTPException(409, '至少保留一名已启用的管理员')


def revoke_sessions(db, user_id):
    db.execute('DELETE FROM auth_sessions WHERE user_id=?', (user_id,))
