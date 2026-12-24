"""训练最佳权重的落盘和业务名称；不批量移动历史模型，避免破坏既有引用。"""
import json
import re
import unicodedata
from pathlib import Path
from core import store


def model_stem(project_name):
    """项目名称可包含中文，文件名兼容Windows/Linux且不能形成路径。"""
    name = unicodedata.normalize('NFKC', str(project_name or '')).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .')
    if name.lower().endswith('.pt'): name = name[:-3].rstrip(' .')
    name = name[:80].rstrip(' .') or '训练模型'
    reserved = {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
    if name.split('.')[0].upper() in reserved: name = '模型_' + name
    return name


def finalize_best(run_directory, project_name):
    """框架完成最终验证后改名，只清理本次任务的已知检查点，不处理曲线等证据。"""
    run = Path(run_directory).resolve()
    weights = run / 'weights'
    if weights.is_symlink() or weights.resolve().parent != run:
        raise ValueError('权重目录超出本次训练范围')
    best = weights / 'best.pt'
    if not best.is_file() or best.is_symlink(): raise RuntimeError('训练完成但未找到有效best.pt')
    target = weights / (model_stem(project_name) + '.pt')
    if target.resolve().parent != weights.resolve() or target.is_symlink():
        raise ValueError('最佳模型目标路径无效')
    if target != best:
        if target.exists() and target.name != 'last.pt' and not re.fullmatch(r'epoch\d+\.pt', target.name):
            raise FileExistsError('目标权重已存在，未覆盖已有文件')
        best.replace(target)
    for path in weights.iterdir():
        if path == target: continue
        if path.name == 'last.pt' or re.fullmatch(r'epoch\d+\.pt', path.name):
            if path.is_symlink() or path.resolve().parent != weights.resolve():
                raise ValueError('检查点路径超出本次训练范围，未清理')
            if path.is_file(): path.unlink()
    return target


def artifact_catalog():
    """一次读取已登记的训练路径/项目名，供模型中心和导出共用。"""
    records, states = {}, {}
    with store.connection() as db:
        tasks = {row['id']: store.decode(row) for row in db.execute("SELECT * FROM tasks WHERE kind='training'")}
        for task_id, task in tasks.items(): states['training_' + task_id] = task['status']
        for row in db.execute("SELECT id,metadata FROM resources WHERE kind='model_version'"):
            data = json.loads(row['metadata'])
            if not data.get('model_path'): continue
            task_id = row['id'].removeprefix('model:')
            task = tasks.get(task_id) or {}
            config = data.get('training_config') or task.get('config', {}).get('training', {})
            path = Path(data['model_path']).resolve()
            records[path.parent.parent] = {'path':path, 'title': config.get('project_name') or path.parent.parent.name,
                'task_id':task_id, 'status':task.get('status','completed'),
                'source_model':data.get('source_model') or config.get('source_model')}
    return records, states


def model_title(path, catalog=None):
    path = Path(path).resolve()
    records = catalog if catalog is not None else artifact_catalog()[0]
    record = records.get(path.parent.parent)
    return record['title'] if record and record['path'] == path else path.stem
