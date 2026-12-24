"""Exchange a verified management session for a short browser-only vision session."""

import base64
import hashlib
import json
import os
import re
import secrets
import time
from datetime import timezone
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request as UpstreamRequest, build_opener

from fastapi import HTTPException, Request, Response

from core.store import connection
from core import platform_sql

PREFIX = "/vision-api"
COOKIE = "vision_platform_session"
PERMISSIONS = {
    "VisionRead", "VisionAnnotate", "VisionTrain", "VisionInfer", "VisionExport",
    "VisionReview", "VisionPublish", "VisionAdmin",
}


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _auth_source():
    source = os.getenv("VISION_PLATFORM_AUTH_SOURCE", "http").strip().lower()
    if source not in ("sql", "http"):
        raise HTTPException(503, "视觉服务的身份校验方式配置无效")
    return source


def cookie_name():
    return "vision_platform_sql_session" if _auth_source() == "sql" else COOKIE


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _verify_user(token):
    url = os.getenv("VISION_PLATFORM_USERINFO_URL")
    if not url:
        raise HTTPException(503, "视觉服务尚未配置后台认证地址")
    request = UpstreamRequest(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    try:
        with build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=5) as response:
            payload = json.loads(response.read(256 * 1024 + 1))
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise HTTPException(exc.code, "后台会话无效或无权访问") from exc
        raise HTTPException(502, "后台身份服务返回异常") from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(502, "无法验证后台会话") from exc
    if not isinstance(payload, dict):
        raise HTTPException(502, "后台身份服务返回异常")
    if payload.get("code") in (401, 403):
        raise HTTPException(payload["code"], "后台会话无效或无权访问")
    user = payload.get("data")
    if payload.get("code") != 200 or not isinstance(user, dict):
        raise HTTPException(502, "后台身份服务返回异常")
    return {key[0].lower() + key[1:]: value for key, value in user.items() if key}


def _session_claims(token):
    # The claims are used only together with verification by the trusted identity service.
    try:
        encoded = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        sid, expires = claims["SessionId"], int(claims["exp"])
        if claims["TokenPurpose"] == "app" and isinstance(sid, str) and sid and expires > time.time():
            return sid, expires
    except (KeyError, IndexError, TypeError, ValueError, OverflowError):
        pass
    raise HTTPException(401, "需要有效的后台访问令牌")


def _permissions(user):
    keys = user.get("permissionKeys") or []
    roles = user.get("roles") or []
    if not isinstance(keys, list) or not isinstance(roles, list):
        raise HTTPException(502, "后台权限数据格式不正确")
    if "*" in keys or "R_SUPER" in roles or "VisionAdmin" in keys:
        return sorted(PERMISSIONS)
    granted = {key for key in keys if isinstance(key, str) and key in PERMISSIONS}
    return sorted(granted | {"VisionRead"}) if granted else []


def create_session(request: Request, response: Response):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 16384:
        raise HTTPException(401, "请先登录管理后台")
    session_id, token_expiry = _session_claims(token)
    cookie_key = cookie_name()
    old_cookie = request.cookies.get(cookie_key, "")
    try:
        if _auth_source() == "sql":
            claims = platform_sql.verify_app_token(token)
            identity = platform_sql.read_identity(session_id, claims["Id"])
            session_expiry = identity["sessionExpiresAt"]
            if session_expiry.tzinfo is None:
                session_expiry = session_expiry.replace(tzinfo=timezone.utc)
            token_expiry = min(token_expiry, int(session_expiry.timestamp()))
        else:
            identity = _verify_user(token)
        permissions = _permissions(identity)
        if not permissions:
            raise HTTPException(403, "当前账号没有视觉训练权限")
    except HTTPException as exc:
        if exc.status_code in (401, 403) and old_cookie:
            with connection() as db:
                db.execute(
                    "DELETE FROM platform_sessions WHERE token=? AND session_id=?",
                    (_digest(old_cookie), session_id)
                )
        raise
    username = identity.get("userName")
    user_id = identity.get("userId")
    if not isinstance(username, str) or not username.strip() or user_id is None or str(user_id) in ("", "0"):
        raise HTTPException(502, "后台未返回有效的用户标识")
    expires = min(int(time.time()) + 300, token_expiry)
    with connection() as db:
        db.execute("DELETE FROM platform_sessions WHERE expires<=?", (time.time(),))
        existing = db.execute(
            "SELECT token FROM platform_sessions WHERE token=? AND session_id=? AND user_id=?",
            (_digest(old_cookie), session_id, str(user_id))
        ).fetchone()
        # Reuse the session cookie on renewal so other tabs and active sockets stay attached.
        cookie = old_cookie if existing else secrets.token_urlsafe(32)
        if old_cookie and not existing:
            db.execute("DELETE FROM platform_sessions WHERE token=?", (_digest(old_cookie),))
        db.execute(
            """INSERT INTO platform_sessions(token,session_id,user_id,username,permissions,expires)
            VALUES(?,?,?,?,?,?) ON CONFLICT(token) DO UPDATE SET
              username=excluded.username, permissions=excluded.permissions, expires=excluded.expires""",
            (_digest(cookie), session_id, str(user_id), username, json.dumps(permissions), expires)
        )
    response.set_cookie(
        cookie_key, cookie, path=PREFIX, httponly=True, samesite="strict",
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true", max_age=max(0, expires - int(time.time()))
    )
    response.headers["Cache-Control"] = "no-store"
    return {"username": username, "permissions": permissions, "expires_at": expires}


def delete_session(request: Request, response: Response):
    cookie_key = cookie_name()
    cookie = request.cookies.get(cookie_key, "")
    if cookie:
        with connection() as db:
            db.execute(
                "DELETE FROM platform_sessions WHERE session_id=(SELECT session_id FROM platform_sessions WHERE token=?)",
                (_digest(cookie),)
            )
    response.delete_cookie(cookie_key, path=PREFIX)
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


def platform_user(cookie):
    if not cookie:
        return None
    with connection() as db:
        row = db.execute(
            "SELECT session_id,user_id,username,permissions,expires FROM platform_sessions WHERE token=? AND expires>?",
            (_digest(cookie), time.time())
        ).fetchone()
    if not row:
        return None
    user = dict(row)
    if _auth_source() == "sql":
        try:
            identity = platform_sql.read_identity(user["session_id"], user["user_id"])
            user["permissions"] = _permissions(identity)
        except HTTPException as exc:
            if exc.status_code not in (401, 403):
                raise
            with connection() as db:
                db.execute("DELETE FROM platform_sessions WHERE token=?", (_digest(cookie),))
            return None
        user["username"] = identity["userName"]
    else:
        user["permissions"] = json.loads(user["permissions"])
    user["role"] = "admin" if "VisionAdmin" in user["permissions"] else "operator"
    return user


def required_permission(path, method):
    if method == "WS":
        if path.startswith("/ws/logs/"):
            return "VisionRead"
        return "VisionInfer" if path.startswith(("/ws/realtime/", "/ws/grid/", "/ws/monitor/")) else None
    if method in ("GET", "HEAD"):
        return "VisionRead"
    if path.startswith(('/visual-debug/', '/monitor/')):
        return 'VisionInfer'
    if path.startswith("/annotation/") or re.fullmatch(r"/edge/samples/[^/]+/annotation", path):
        return "VisionAnnotate"
    if path == "/train" or path.startswith(('/training/pause/', '/training/resume/')):
        return "VisionTrain"
    if path.startswith(("/stop/", "/task/")):
        # The task's actual kind is checked before mutating it.
        return "task"
    if path == "/export":
        return "VisionExport"
    if path == "/edge/datasets" or re.fullmatch(r"/edge/samples/[^/]+/review", path):
        return "VisionReview"
    if path == "/edge/releases" or re.fullmatch(
        r"/edge/(?:releases/[^/]+(?:/withdraw)?|devices/[^/]+/(?:assignment|plan-assignment|model-source)|plans/[^/]+/publish)", path
    ):
        return "VisionPublish"
    if path in ("/predict", "/predict/batch", "/video/source/test"):
        return "VisionInfer"
    if path in ("/upload/video", "/video/source/add") or path.startswith("/realtime/session/"):
        return "VisionInfer"
    if path == "/upload/dataset":
        return "VisionAnnotate"
    if path == "/models/upload" or path.startswith(("/edge/devices", "/models/", "/datasets/", "/video/source/")):
        return "VisionAdmin"
    return None
