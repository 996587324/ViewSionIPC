"""本机账号恢复与旧身份导入工具。密码交互输入，不放在命令行或日志中。"""
import argparse
import getpass
import secrets
from core import identity
from core.store import connection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    reset = actions.add_parser('reset-password', help='重置独立账号密码并撤销所有会话')
    reset.add_argument('username')
    legacy = actions.add_parser('import-legacy', help='按明确的旧用户编号导入停用账号，并保留其草稿归属')
    legacy.add_argument('username')
    legacy.add_argument('legacy_user_id')
    args = parser.parse_args()
    identity.bootstrap()
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        if args.action == 'reset-password':
            row = db.execute('SELECT id FROM auth_users WHERE username=?', (args.username,)).fetchone()
            if not row:
                parser.error('账号不存在')
            password = getpass.getpass('新密码（至少12位）：')
            if password != getpass.getpass('再次输入：'):
                parser.error('两次密码不一致')
            identity.check_password(password)
            db.execute('UPDATE auth_users SET password=? WHERE id=?', (identity.password_hash(password), row['id']))
            identity.revoke_sessions(db, row['id'])
            print('密码已重置；账号原有启用状态与角色保持不变。')
        else:
            if not 1 <= len(args.username) <= 64 or not 1 <= len(args.legacy_user_id) <= 128:
                parser.error('账号或旧用户编号长度无效')
            if db.execute('SELECT 1 FROM auth_users WHERE username=? OR legacy_user_id=?', (args.username, args.legacy_user_id)).fetchone():
                parser.error('账号或旧用户编号已存在；请在用户管理中查看，不能重复绑定')
            identity.insert_user(db, args.username, args.username, identity.password_hash(secrets.token_urlsafe(32)), ['reader'],
                                 enabled=False, workspace_identity='platform:' + args.legacy_user_id, legacy_id=args.legacy_user_id)
            print('旧账号已停用导入。请由管理员设置密码、角色并启用。')


if __name__ == '__main__':
    main()
