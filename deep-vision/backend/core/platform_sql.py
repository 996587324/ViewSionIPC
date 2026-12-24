"""Read-only authentication and effective A permissions from the shared SQL Server."""

import json
import logging
import os
from contextlib import closing

from fastapi import HTTPException

APP = "A"
logger = logging.getLogger(__name__)

SESSION_SQL = """
SELECT u.user_id, u.user_name, u.roles, u.permission_keys, s.ExpiresAtUtc AS session_expires,
       d.Id AS direct_id, d.Enabled AS direct_enabled, d.UseLegacyPermissions AS use_legacy,
       d.AllResources AS all_resources, d.PermissionsJson AS permissions_json,
       c.UserId AS cutover_user_id
FROM dbo.SysPortalSession s
JOIN dbo.sys_user_info u ON u.user_id = s.UserId
JOIN dbo.SysApplication a ON a.AppCode = %s AND a.Enabled = 1
LEFT JOIN dbo.SysUserApplication d ON d.UserId = u.user_id AND d.AppCode = a.AppCode
LEFT JOIN dbo.SysUserRoleApplicationCutover c ON c.UserId = u.user_id AND c.AppCode = a.AppCode
WHERE s.SessionId = %s AND s.UserId = %s AND s.RevokedAtUtc IS NULL
  AND s.ExpiresAtUtc > SYSUTCDATETIME() AND u.enabled = 1
"""

ROLE_SQL = """
SELECT r.role_code, r.permission_keys, t.DefinitionJson AS definition_json,
       l.ScopeJson AS scope_json, l.ResourceGroupId AS resource_group_id,
       g.AppCode AS group_app_code, g.ScopeJson AS group_scope_json
FROM dbo.sys_role r
LEFT JOIN dbo.SysRoleApplication l ON l.RoleCode = r.role_code AND l.AppCode = %s
LEFT JOIN dbo.SysApplicationGrantTemplate t ON t.Id = l.TemplateId AND t.AppCode IN (%s, 'AB')
LEFT JOIN dbo.SysApplicationResourceGroup g ON g.Id = l.ResourceGroupId
WHERE r.enabled = 1 AND r.role_code IN ({placeholders})
"""


def _config(name):
    value = os.getenv(f"VISION_PLATFORM_{name}")
    if not value:
        raise HTTPException(503, "视觉服务的数据库身份校验尚未配置")
    return value


def verify_app_token(token):
    import jwt

    try:
        claims = jwt.decode(
            token,
            _config("JWT_KEY"),
            algorithms=["HS256"],
            issuer=_config("JWT_ISSUER"),
            audience=_config("JWT_AUDIENCE"),
            options={"require": ["exp", "iss", "aud", "Id", "SessionId", "AppCode", "TokenPurpose"]},
        )
    except (jwt.PyJWTError, ValueError, OverflowError, TypeError) as exc:
        raise HTTPException(401, "后台访问令牌无效或已过期") from exc
    if claims["TokenPurpose"] != "app" or claims["AppCode"] != APP:
        raise HTTPException(403, "视觉服务只接受 A 系统的后台访问令牌")
    for key in ("Id", "SessionId"):
        if not isinstance(claims[key], str) or not claims[key].strip() or len(claims[key]) > 64:
            raise HTTPException(401, "后台访问令牌中的用户或会话标识无效")
    return claims


def _csv(value):
    return [entry.strip() for entry in (value or "").split(",") if entry.strip()]


def _list(value):
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError("invalid permission list")
    return value


def _json_object(value):
    result = json.loads(value)
    if not isinstance(result, dict):
        raise ValueError("invalid authorization document")
    return result


def _resolve_permissions(row, roles):
    if row["direct_id"] is not None and row["cutover_user_id"] is None:
        if not row["direct_enabled"]:
            raise HTTPException(403, "当前账号的 A 系统授权已停用")
        keys = _list(json.loads(row["permissions_json"]))
        if row["use_legacy"]:
            keys += _csv(row["permission_keys"])
            for role in roles:
                keys += _csv(role["permission_keys"])
        return keys, bool(row["all_resources"])

    grants = []
    for role in roles:
        if not role["definition_json"]:
            continue
        grant = _json_object(role["definition_json"])
        if grant.get("Enabled", True) is not True or grant.get("UseLegacyPermissions", False) is not False:
            continue
        scope_json = role["scope_json"]
        if role["resource_group_id"]:
            if role["group_app_code"] not in (APP, "AB"):
                continue
            scope_json = role["group_scope_json"]
        scope = _json_object(scope_json) if scope_json is not None else grant
        grants.append((_list(grant.get("Permissions", [])), scope.get("AllResources") is True))
    if not grants:
        raise HTTPException(403, "当前账号没有有效的 A 系统角色授权")
    return [key for keys, _ in grants for key in keys], all(full for _, full in grants)


def read_identity(session_id, user_id):
    """Validate the central session and recompute authorization without reading credentials."""
    import pymssql

    try:
        with closing(pymssql.connect(
            server=_config("SQL_HOST"),
            port=os.getenv("VISION_PLATFORM_SQL_PORT", "1433"),
            database=_config("SQL_DATABASE"),
            user=_config("SQL_USER"),
            password=_config("SQL_PASSWORD"),
            login_timeout=3,
            timeout=5,
            as_dict=True,
            autocommit=True,
            appname="deep-vision-auth",
            encryption="require",
            read_only=True,
        )) as db, closing(db.cursor()) as cursor:
            cursor.execute(SESSION_SQL, (APP, session_id, user_id))
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(401, "后台会话已失效或账号已停用")
            assigned_roles = _csv(row["roles"])
            roles = []
            if assigned_roles:
                placeholders = ", ".join(["%s"] * len(assigned_roles))
                cursor.execute(ROLE_SQL.format(placeholders=placeholders), (APP, APP, *assigned_roles))
                roles = cursor.fetchall()
            keys, all_resources = _resolve_permissions(row, roles)
    except (pymssql.Error, OSError) as exc:
        logger.warning("Shared identity database unavailable (%s)", type(exc).__name__)
        raise HTTPException(503, "统一身份数据库暂时不可用") from exc
    except (TypeError, ValueError, KeyError) as exc:
        logger.warning("Shared authorization data could not be parsed (%s)", type(exc).__name__)
        raise HTTPException(502, "统一身份数据库的授权数据格式不正确") from exc

    # Vision routes currently operate on the entire shared dataset and model store.
    if not all_resources:
        raise HTTPException(403, "视觉平台当前仅开放给具备全范围授权的账号")
    return {
        "userId": str(row["user_id"]),
        "userName": row["user_name"],
        "roles": [role["role_code"] for role in roles],
        "permissionKeys": keys,
        "sessionExpiresAt": row["session_expires"],
    }
