"""视觉接口权限目录；由独立身份系统统一执行。"""
import re

def required_permission(path, method):
    if path.startswith('/visual-debug/iot/'):
        return 'VisionAdmin' if path.rstrip('/').endswith('/config') else 'VisionInfer'
    if path.startswith('/agents/provider'):
        return 'VisionAdmin'
    if path.startswith('/agents/') and method not in ('GET', 'HEAD'):
        if '/candidates/' in path:
            return 'VisionReview'
        return 'VisionTrain' if path.startswith('/agents/reports/') else 'VisionAnnotate'
    if method == "WS":
        if path.startswith("/ws/logs/"):
            return "VisionRead"
        return "VisionInfer" if path.startswith(("/ws/realtime/", "/ws/grid/", "/ws/monitor/")) else None
    if method in ("GET", "HEAD"):
        return "VisionRead"
    if path.startswith('/visual-debug/recipes'):
        return 'VisionPublish' if path.endswith(('/publish', '/stop')) else 'VisionAdmin'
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


# 工作台复用模型、配方、图片预处理及扫码接口。其余业务默认拒绝技术员。
WORKBENCH = {
    'GET': r'/visual-debug/(models|recipes|image-policy|frames/[^/]+/preview|photo/review-target|iot/records(?:/[^/]+)?)',
    'POST': r'/visual-debug/(frames|photo(?:/review)?|iot/records/[^/]+)',
}
ROUTES = {
    'User': ('/system/users', '/auth/users'), 'Role': ('/system/roles',), 'Menu': ('/system/menus',),
    'VisionBarcodeTrace': ('/visual-debug/iot/trace', '/visual-debug/iot/attempts'),
    'VisionTraining': ('/train', '/training', '/stop', '/agents/reports'),
    'VisionAnnotation': ('/annotation',), 'VisionDatasets': ('/upload/dataset', '/datasets'),
    'VisionMonitor': ('/monitor', '/ws/monitor'), 'VisionModels': ('/models/upload', '/export'),
    'VisionPlans': ('/edge/plans',), 'VisionWorkcells': ('/edge/devices', '/edge/releases', '/edge/samples'),
    'VisionInference': ('/visual-debug/run', '/visual-debug/workspace', '/visual-debug/compare-enhancement',
                        '/predict', '/ws/realtime', '/ws/grid'),
}


def account_allowed(user, path, method):
    path = path.rstrip('/')
    roles = user.get('roles', [])
    if 'technician' in roles and not (path in ('/navigation', '/auth/me', '/auth/logout', '/auth/password')
                                     or path.startswith('/profile/')):
        if not re.fullmatch(WORKBENCH.get(method, '(?!)'), path):
            return False
    if 'engineer' in roles and method not in ('GET', 'HEAD'):
        if path == '/auth/users' or path.startswith(('/system/roles', '/system/menus')):
            return False
    limits = set(user.get('restrictions', []))
    for key in limits & ROUTES.keys():
        if any(path == prefix or path.startswith(prefix + '/') for prefix in ROUTES[key]):
            return False
    for key, verb, pattern in (
        ('recipeSave', 'POST', '/visual-debug/recipes'),
        ('recipeSave', 'PUT', '/visual-debug/recipes/[^/]+'),
        ('recipePublish', 'POST', '/visual-debug/recipes/[^/]+/publish'),
        ('recipeStop', 'POST', '/visual-debug/recipes/[^/]+/stop'),
        ('provider', 'PUT', '/agents/provider'),
        ('modelUpload', 'POST', '/models/upload'),
        ('rotate', 'POST', '/edge/devices/[^/]+/credential'),
        ('toggle', 'POST', '/edge/devices/[^/]+/enabled'),
        ('deleteDevice', 'DELETE', '/edge/devices/[^/]+'),
        ('withdraw', 'POST', '/edge/releases/[^/]+/withdraw'),
        ('deleteRelease', 'DELETE', '/edge/releases/[^/]+'),
        ('freeze', 'POST', '/edge/datasets'),
        ('assign', 'POST', '/edge/devices/[^/]+/assignment'),
        ('workspace', 'PUT', '/visual-debug/workspace'),
        ('compare', 'POST', '/visual-debug/compare-enhancement'),
        ('roleSave', 'POST', '/system/roles'),
        ('roleSave', 'PUT', '/system/roles/[^/]+'),
        ('roleDelete', 'DELETE', '/system/roles/[^/]+'),
        ('menuSave', 'PUT', '/system/menus/[^/]+'),
        ('detect', 'POST', '/visual-debug/photo(/review)?'),
        ('bind', 'POST', '/visual-debug/iot/records/[^/]+'),
        ('history', 'GET', '/visual-debug/iot/records'),
        ('config', 'PUT', '/visual-debug/iot/config'),
        ('train', 'POST', '/train'), ('stop', 'POST', '/stop/[^/]+'),
        ('pause', 'POST', '/training/(pause|resume)/[^/]+'),
        ('export', 'POST', '/export'), ('modelDelete', 'DELETE', '/models/.*'),
        ('datasetDelete', 'DELETE', '/datasets/.*'),
        ('trace', 'GET', '/visual-debug/iot/(trace|attempts)'),
        ('userCreate', 'POST', '/system/users|/auth/users'),
        ('userEdit', 'PUT', '/system/users/[^/]+'),
        ('userDelete', 'DELETE', '/system/users/[^/]+'),
        ('grant', 'PUT', '/system/users/[^/]+/access'),
    ):
        if 'btn:' + key in limits and method == verb and re.fullmatch(pattern, path):
            return False
    return True
