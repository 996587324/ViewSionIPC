"""Durable single-host task queue. SQLite transactions serialize task claims."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connection():
    path = Path(os.getenv("DATABASE_PATH", "state/platform.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks (
          id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL,
          progress REAL NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          payload TEXT NOT NULL, results TEXT, owner TEXT, worker TEXT);
        CREATE INDEX IF NOT EXISTS task_queue ON tasks(status, created_at);
        CREATE TABLE IF NOT EXISTS inspection_uploads (
          id TEXT PRIMARY KEY, owner TEXT NOT NULL, target TEXT NOT NULL, payload TEXT NOT NULL,
          state TEXT NOT NULL, barcode TEXT, verdict TEXT, attempts INTEGER NOT NULL DEFAULT 0,
          due REAL NOT NULL DEFAULT 0, error TEXT DEFAULT '', created TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS upload_due ON inspection_uploads(state,due);
        CREATE INDEX IF NOT EXISTS upload_history ON inspection_uploads(owner,created);
        CREATE TABLE IF NOT EXISTS inspection_upload_attempts (
          id INTEGER PRIMARY KEY, upload_id TEXT NOT NULL, owner TEXT NOT NULL, barcode TEXT NOT NULL,
          attempted_at TEXT NOT NULL, address TEXT NOT NULL, request TEXT NOT NULL,
          response TEXT, status_code INTEGER, error TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS upload_attempt_barcode ON inspection_upload_attempts(owner,barcode,attempted_at);
        CREATE TABLE IF NOT EXISTS workers (id TEXT PRIMARY KEY, heartbeat TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users (
          username TEXT PRIMARY KEY, password TEXT NOT NULL, role TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY, username TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS platform_sessions (
          token TEXT PRIMARY KEY, session_id TEXT NOT NULL, user_id TEXT NOT NULL,
          username TEXT NOT NULL, permissions TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS audit (
          id INTEGER PRIMARY KEY, timestamp TEXT, actor TEXT, action TEXT,
          resource TEXT, status INTEGER, request_id TEXT);
        CREATE TABLE IF NOT EXISTS resources (
          id TEXT PRIMARY KEY, kind TEXT NOT NULL, metadata TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS edge_devices (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, product TEXT NOT NULL, station TEXT NOT NULL,
          token_hash TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 1,
          desired_release TEXT, active_release TEXT, last_seen TEXT, report TEXT NOT NULL DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS edge_device_deletions (
          device_id TEXT PRIMARY KEY, deleted_at TEXT NOT NULL, deleted_by TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS edge_model_delivery_requests (
          device_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, requested_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS edge_releases (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, version TEXT NOT NULL,
          manifest TEXT NOT NULL, path TEXT NOT NULL, created_at TEXT NOT NULL, owner TEXT NOT NULL,
          UNIQUE(name,version));
        CREATE TABLE IF NOT EXISTS edge_release_withdrawals (
          release_id TEXT PRIMARY KEY, withdrawn_at TEXT NOT NULL, withdrawn_by TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS edge_plans (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, product TEXT NOT NULL, station TEXT NOT NULL,
          spec TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'draft', version TEXT, release_id TEXT,
          package TEXT, draft_by TEXT NOT NULL, created_at TEXT NOT NULL, published_at TEXT,
          published_by TEXT, note TEXT, UNIQUE(product,station,name,version));
        CREATE TABLE IF NOT EXISTS edge_plan_deployments (
          id TEXT PRIMARY KEY, device_id TEXT NOT NULL, plan_id TEXT NOT NULL, state TEXT NOT NULL,
          created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, message TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS edge_plan_device_state (
          device_id TEXT PRIMARY KEY, desired_id TEXT, active_id TEXT);
        CREATE TABLE IF NOT EXISTS edge_plan_events (
          id INTEGER PRIMARY KEY, deployment_id TEXT NOT NULL, state TEXT NOT NULL,
          message TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS edge_plan_events_deployment ON edge_plan_events(deployment_id,id);
        CREATE TABLE IF NOT EXISTS edge_samples (
          id TEXT PRIMARY KEY, device_id TEXT NOT NULL, record_id TEXT NOT NULL,
          sha256 TEXT NOT NULL, path TEXT NOT NULL, metadata TEXT NOT NULL,
          created_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
          status TEXT NOT NULL DEFAULT 'pending', labels TEXT NOT NULL DEFAULT '[]',
          classes TEXT NOT NULL DEFAULT '[]', reason TEXT NOT NULL DEFAULT '',
          editor TEXT, reviewer TEXT, review_note TEXT NOT NULL DEFAULT '',
          UNIQUE(device_id,record_id));
        CREATE TABLE IF NOT EXISTS edge_annotations (
          sample_id TEXT NOT NULL, revision INTEGER NOT NULL, snapshot TEXT NOT NULL,
          created_at TEXT NOT NULL, PRIMARY KEY(sample_id,revision));
        """)
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def decode(row):
    if not row:
        return None
    task = dict(row)
    task["task_id"] = task.pop("id")
    task["config"] = json.loads(task.pop("payload"))
    task["results"] = json.loads(task["results"]) if task["results"] else None
    return task


def create_task(task_id, kind, payload, owner=None, *, db=None):
    # 可复用调用方事务，使训练入队和工位目标绑定同时提交，worker 不会抢到半配置任务。
    if db is None:
        with connection() as transaction:
            transaction.execute('BEGIN IMMEDIATE')
            return create_task(task_id, kind, payload, owner, db=transaction)
    stamp = now()
    if db.execute("SELECT count(*) FROM tasks WHERE status IN ('pending','running','cancelling')").fetchone()[0] >= int(os.getenv('MAX_QUEUED_TASKS', '100')):
        from fastapi import HTTPException
        raise HTTPException(429, '任务队列已满，请等待已有任务完成')
    db.execute("INSERT INTO tasks(id,kind,status,created_at,updated_at,payload,owner) VALUES(?,?,?,?,?,?,?)",
               (task_id, kind, "pending", stamp, stamp, json.dumps(payload), owner))
    return decode(db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone())


def get_task(task_id):
    with connection() as db:
        return decode(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())


def list_tasks(limit=200):
    with connection() as db:
        return [decode(r) for r in db.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))]


def update_task(task_id, status, progress=0, message="", results=None):
    with connection() as db:
        # Cancellation wins over a worker finishing concurrently.
        db.execute("""UPDATE tasks SET status=?, progress=?, message=?, updated_at=?,
                      results=COALESCE(?,results) WHERE id=? AND status NOT IN ('cancelled','completed','failed','paused')
                      AND (status!='pausing' OR ?!='running')
                      AND (status!='cancelling' OR ?='cancelled')""",
                   (status, progress, message, now(), json.dumps(results) if results is not None else None, task_id, status, status))


def cancel(task_id):
    with connection() as db:
        db.execute("""UPDATE tasks SET status=CASE WHEN status IN ('pending','paused') THEN 'cancelled' ELSE 'cancelling' END,
                      message='取消请求已提交',updated_at=? WHERE id=? AND status IN ('pending','running','pausing','paused')""", (now(), task_id))
    return get_task(task_id)


def claim(worker):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT id FROM tasks WHERE status='pending' ORDER BY created_at LIMIT 1").fetchone()
        if not row:
            return None
        db.execute("UPDATE tasks SET status='running',worker=?,updated_at=? WHERE id=?", (worker, now(), row[0]))
        return decode(db.execute("SELECT * FROM tasks WHERE id=?", (row[0],)).fetchone())


def heartbeat(worker):
    with connection() as db:
        db.execute("INSERT OR REPLACE INTO workers VALUES(?,?)", (worker, now()))


def recover_stale(seconds=120):
    with connection() as db:
        db.execute("""UPDATE tasks SET status='failed',message='工作进程心跳中断，请确认资源后重新提交',updated_at=?
          WHERE status IN ('running','pausing','cancelling') AND worker NOT IN
          (SELECT id FROM workers WHERE julianday('now')-julianday(heartbeat) < ?/86400.0)""", (now(), seconds))


def save_resource(resource_id, kind, metadata):
    with connection() as db:
        db.execute("INSERT OR REPLACE INTO resources VALUES(?,?,?)", (resource_id, kind, json.dumps(metadata)))


def get_resource(resource_id):
    with connection() as db:
        row = db.execute("SELECT metadata FROM resources WHERE id=?", (resource_id,)).fetchone()
        return json.loads(row[0]) if row else None


def import_legacy_statuses(directory="temp/training_status"):
    """Import old status files without claiming their unowned operating-system processes."""
    import logging
    import re
    for path in Path(directory).glob('*.json'):
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', path.stem):
            continue
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            status = data.get('status', 'failed')
            message = data.get('message', '')
            if status not in ('completed', 'failed', 'cancelled'):
                status, message = 'failed', '升级前的任务进程无法确认，请检查旧进程后重新提交'
            stamp = data.get('created_at') or datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            with connection() as db:
                db.execute("""INSERT OR IGNORE INTO tasks(id,kind,status,progress,message,created_at,updated_at,payload,results)
                              VALUES(?,?,?,?,?,?,?,?,?)""",
                           (path.stem, 'training', status, float(data.get('progress', 0)), message, stamp,
                            data.get('updated_at') or stamp, json.dumps({'training': {}, 'legacy': True}),
                            json.dumps(data.get('results'))))
        except (ValueError, OSError, TypeError):
            logging.getLogger(__name__).warning('Skipping invalid legacy status: %s', path.name)
