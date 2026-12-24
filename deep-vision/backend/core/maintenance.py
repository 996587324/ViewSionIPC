"""Explicit retention maintenance; defaults to a reviewable dry run."""
import argparse
import json
import shutil
from datetime import datetime, timezone, timedelta
from pathlib import Path
from core import store
from core.paths import within


def cleanup(days=7, apply=False):
    cutoff = (datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
    with store.connection() as db:
        rows = db.execute("SELECT id FROM tasks WHERE status IN ('completed','failed','cancelled') AND updated_at<?", (cutoff,)).fetchall()
    targets = []
    for row in rows:
        path = within(Path('runs/datasets')/row['id'], ('runs/datasets',), must_exist=False)
        if path.is_dir():
            targets.append(str(path))
            if apply:
                shutil.rmtree(path)
                resource = store.get_resource('dataset-version:'+row['id'])
                if resource:
                    resource['snapshot_deleted_at'] = store.now()
                    store.save_resource('dataset-version:'+row['id'], 'dataset_version', resource)
    return targets


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='清理终态任务的数据副本，保留原始数据、模型和版本记录')
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.days < 1:
        parser.error('--days must be positive')
    print(json.dumps({'apply': args.apply, 'targets': cleanup(args.days, args.apply)}, ensure_ascii=False, indent=2))
