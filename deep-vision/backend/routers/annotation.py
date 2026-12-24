"""Shared class catalog for the manual annotation workspace."""
import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from core import store

router = APIRouter(prefix='/annotation', tags=['annotation'])
RESOURCE_ID = 'annotation:classes'


class ClassUpdate(BaseModel):
    revision: int = Field(ge=0)
    classes: list[Annotated[str, Field(max_length=100)]] = Field(min_length=1, max_length=1000)

    @field_validator('classes')
    @classmethod
    def validate_names(cls, values):
        names = [name.strip() for name in values]
        if any(not name or len(name.splitlines()) != 1 for name in names):
            raise ValueError('类别名称必须为非空单行文本')
        if len(set(names)) != len(names):
            raise ValueError('类别名称不能重复')
        return names


@router.get('/classes')
def get_classes():
    return store.get_resource(RESOURCE_ID) or {'classes': None, 'revision': 0}


@router.put('/classes')
def save_classes(data: ClassUpdate, request: Request):
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT metadata FROM resources WHERE id=?', (RESOURCE_ID,)).fetchone()
        current = json.loads(row['metadata']) if row else {'revision': 0}
        if current['revision'] != data.revision:
            raise HTTPException(409, '类别已被其他页面更新，请刷新标注页后重新编辑。')
        result = {
            'classes': data.classes,
            'revision': data.revision + 1,
            'updated_at': store.now(),
            'updated_by': request.state.user['username']
        }
        db.execute('INSERT OR REPLACE INTO resources VALUES(?,?,?)',
                   (RESOURCE_ID, 'annotation_classes', json.dumps(result, ensure_ascii=False)))
    return result
