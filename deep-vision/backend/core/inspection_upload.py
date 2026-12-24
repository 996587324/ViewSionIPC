"""扫码绑定单件检测。网络请求在 SQLite 事务外执行。"""
import asyncio
import hashlib
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

import requests
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core import store
from core.visual_workspace import owner_key

router = APIRouter(prefix='/visual-debug/iot')
KEY = 'workbench:iot'
log = logging.getLogger(__name__)


class Config(BaseModel):
    enabled: bool = False
    scanner: Literal['camera', 'photo', 'gun'] = 'camera'
    protocol: Literal['http', 'mqtt'] = 'http'
    host: str = Field('', pattern=r'^[a-zA-Z0-9._-]*$', max_length=253)
    port: int | None = Field(None, ge=1, le=65535)
    tls: bool = False
    tenantMark: str = ''
    modelMark: str = ''
    deviceMark: str = ''
    recipe: str = ''
    token: str = Field('', max_length=2048)
    clearToken: bool = Field(False, exclude=True)
    username: str = ''
    password: str = ''
    clientId: str = ''
    successCode: str = ''
    fields: dict[str, str] = Field(default_factory=dict)

    @property
    def effective_port(self):
        if self.port is not None:
            return self.port
        if self.protocol == 'mqtt':
            return 8883 if self.tls else 1883
        return 443 if self.tls else 80


def config():
    return Config.model_validate(store.get_resource(KEY) or {})


@router.get('/config')
def read_config():
    cfg = config()
    return dict(cfg.model_dump(exclude={'password', 'token'}),
                hasToken=bool(cfg.token), hasPassword=bool(cfg.password))


@router.put('/config')
def configure(cfg: Config):
    old = config()
    cfg.token = cfg.token.strip()
    if (old.protocol == cfg.protocol and old.host == cfg.host
            and old.effective_port == cfg.effective_port and old.tls == cfg.tls):
        cfg.token = cfg.token or old.token
        cfg.password = cfg.password or old.password
    if cfg.clearToken or cfg.protocol != 'http':
        cfg.token = ''
    marks = [cfg.tenantMark, cfg.modelMark, cfg.deviceMark]
    if cfg.enabled and (not cfg.host or any(not x or not x.replace('-', '').replace('_', '').replace('.', '').isalnum() for x in marks)):
        raise HTTPException(422, '请填写主机及有效的租户、物模型和设备标识')
    if any(not k.strip() or not v.strip() for k, v in cfg.fields.items()) or len(set(cfg.fields.values())) != len(cfg.fields):
        raise HTTPException(422, '字段映射不能为空或重名')
    store.save_resource(KEY, 'inspection_upload_config', cfg.model_dump())
    return read_config()


def target(cfg):
    return json.dumps([cfg.protocol, cfg.host, cfg.effective_port, cfg.tls, cfg.tenantMark,
                       cfg.modelMark, cfg.deviceMark])


def ticket_id(ticket):
    return hashlib.sha256(ticket.encode()).hexdigest()


def prepare(owner, output):
    cfg = config()
    recipe = output['recipe']
    if not cfg.enabled or (cfg.recipe and recipe['id'] != cfg.recipe):
        return
    ai = output.get('ai_review') or {}
    if ai.get('status') == 'unresolved':
        return
    if ai.get('status') == 'error':
        output['label_checks'] = [dict(item, verdict='NG', reason='AI 复核未确认')
                                  if item['verdict'] == 'OK' else item for item in output.get('label_checks', [])]
    pending = ai.get('status') == 'pending'
    if not pending and output['verdict'] not in ('OK', 'NG'):
        return
    identity = ticket_id(ai['ticket']) if pending else uuid.uuid4().hex
    payload = dict(InspectionId=identity, timestamp=store.now(), Station=cfg.deviceMark,
                   RecipeName=recipe['name'], RecipeVersion=recipe['version'],
                   ModelName=output['model']['name'], Duration=output['duration_ms'],
                   Result=output['verdict'], checks=output.get('label_checks', []),
                   AIReview=ai.get('status', 'off'), AIReason=ai.get('reason', ''),
                   Scope=output.get('inspection_scope', {}).get('matched_group') or '整板')
    with store.connection() as db:
        db.execute("""INSERT INTO inspection_uploads(id,owner,target,payload,state,created)
                      VALUES(?,?,?,?,?,?)""", (identity, owner, target(cfg), json.dumps(payload),
                      'review' if pending else 'waiting', payload['timestamp']))
    if not pending:
        output['upload'] = dict(id=identity, scanner=cfg.scanner)


def finalize_review(owner, ticket, result):
    identity = ticket_id(ticket)
    cfg = config()
    with store.connection() as db:
        row = db.execute("SELECT * FROM inspection_uploads WHERE id=? AND owner=? AND state='review'",
                         (identity, owner)).fetchone()
        if not row:
            return
        payload = json.loads(row['payload'])
        ai = result['ai_review']
        checks = result.get('label_checks')
        if checks is None:
            checks = [dict(item, verdict='NG', reason='AI 复核未确认') if item['verdict'] == 'OK'
                      else item for item in payload['checks']]
        payload.update(Result=result['verdict'], checks=checks, AIReview=ai['status'],
                       AIReason=ai.get('reason', ''))
        db.execute("UPDATE inspection_uploads SET payload=?,state='waiting' WHERE id=?",
                   (json.dumps(payload), identity))
    result['upload'] = dict(id=identity, scanner=cfg.scanner)


def telemetry_timestamp(value):
    instant = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return instant.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def report(payload, barcode, fields):
    data = payload.copy()
    data['timestamp'] = telemetry_timestamp(data['timestamp'])
    checks = data.pop('checks')
    passed = sum(item['verdict'] == 'OK' for item in checks)
    data.update(SN=barcode, TotalCount=len(checks), OKCount=passed, NGCount=len(checks)-passed,
                NGReason='、'.join(item['label'] + ' ' + (item.get('reason') or '')
                                  for item in checks if item['verdict'] != 'OK'))
    for item in checks:
        key = base = item['label'].replace('-', '_')
        index = 1
        while key in data:
            index += 1
            key = f'{base}_{index}'
        data[key] = item['verdict']
    mapped = {fields.get(k, k): v for k, v in data.items()}
    if len(mapped) != len(data):
        raise HTTPException(422, '上传字段映射冲突')
    return {'dataList': [{'data': mapped}]}


class Scan(BaseModel):
    barcode: str = Field(min_length=1, max_length=256)


def public(row):
    return {key: row[key] for key in ('id', 'state', 'barcode', 'attempts', 'error', 'created', 'verdict')}


def lookup(db, identity, request):
    row = db.execute("SELECT * FROM inspection_uploads WHERE id=? AND owner=? AND state!='review'",
                     (identity, owner_key(request))).fetchone()
    if not row:
        raise HTTPException(404, '检测记录不存在，请重新检测')
    return row


@router.get('/records')
def records(request: Request):
    with store.connection() as db:
        return [public(row) for row in db.execute("""SELECT * FROM inspection_uploads
            WHERE owner=? AND barcode IS NOT NULL ORDER BY state='sent', created DESC LIMIT 100""",
            (owner_key(request),))]


@router.get('/attempts')
def attempts(request: Request, barcode: str):
    barcode = barcode.strip()
    if not barcode:
        raise HTTPException(422, '请输入条码')
    with store.connection() as db:
        return [dict(row) for row in db.execute(
            'SELECT * FROM inspection_upload_attempts WHERE owner=? AND barcode=? ORDER BY id DESC LIMIT 200',
            (owner_key(request), barcode))]


@router.get('/trace')
def trace(request: Request, barcode: str = '', station: str = '', start: str = '', end: str = '',
          page: int = 1, page_size: int = 10):
    if page < 1 or page_size not in (10, 20, 30):
        raise HTTPException(422, '分页参数无效')
    conditions = ['a.owner=?']
    params = [owner_key(request)]
    if barcode.strip():
        conditions.append('a.barcode LIKE ? ESCAPE \'\\\'')
        params.append('%' + barcode.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%')
    if station.strip():
        conditions.append("json_extract(u.target, '$[6]') = ?")
        params.append(station.strip())
    for value, operator in ((start, '>='), (end, '<=')):
        if value:
            try:
                parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
                if parsed.tzinfo is None:
                    raise ValueError()
                normalized = parsed.astimezone(timezone.utc).isoformat()
            except ValueError:
                raise HTTPException(422, '时间必须包含时区')
            conditions.append('a.attempted_at ' + operator + ' ?')
            params.append(normalized)
    where = ' AND '.join(conditions)
    source = ' FROM inspection_upload_attempts a JOIN inspection_uploads u ON u.id=a.upload_id WHERE ' + where
    with store.connection() as db:
        total = db.execute('SELECT count(*)' + source, params).fetchone()[0]
        rows = db.execute("SELECT a.*, json_extract(u.target, '$[6]') AS station" + source +
                          ' ORDER BY a.attempted_at DESC, a.id DESC LIMIT ? OFFSET ?',
                          (*params, page_size, (page - 1) * page_size)).fetchall()
        return {'items': [dict(row) for row in rows], 'total': total, 'page': page, 'page_size': page_size}


@router.get('/records/{identity}')
def status(identity: str, request: Request):
    with store.connection() as db:
        return public(lookup(db, identity, request))


@router.post('/records/{identity}')
def bind(identity: str, scan: Scan, request: Request):
    barcode = scan.barcode.strip()
    if not barcode or not barcode.isprintable():
        raise HTTPException(422, '条码无效')
    cfg = config()
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = lookup(db, identity, request)
        if row['barcode']:
            if row['barcode'] != barcode:
                raise HTTPException(409, '检测结果已绑定其他条码')
            return public(row)
        if not cfg.enabled or row['target'] != target(cfg):
            raise HTTPException(409, '上传已关闭或工位配置已变更，请核对配置')
        body = report(json.loads(row['payload']), barcode, cfg.fields)
        db.execute("UPDATE inspection_uploads SET barcode=?,payload=?,state='ready',verdict=? WHERE id=?",
                   (barcode, json.dumps(body, ensure_ascii=False), json.loads(row['payload'])['Result'], identity))
        return public(lookup(db, identity, request))


def send(cfg, payload, capture=None):
    topic = f'v2/{cfg.tenantMark}/{cfg.modelMark}/{cfg.deviceMark}/telemetry'
    if cfg.protocol == 'http':
        scheme = 'https' if cfg.tls else 'http'
        port = f':{cfg.port}' if cfg.port is not None else ''
        headers = {'Content-Type': 'application/json'}
        if cfg.token.strip():
            headers['Token'] = cfg.token.strip()
        address = f'{scheme}://{cfg.host}{port}/transport/{topic}'
        if capture is not None:
            capture['address'] = address
        response = requests.post(address,
                                 data=payload.encode(), timeout=(4, 10), allow_redirects=False,
                                 headers=headers)
        if capture is not None:
            capture.update(response=response.text, status_code=response.status_code)
        if not 200 <= response.status_code < 300:
            return f'HTTP {response.status_code}'
        try:
            result = response.json()
        except ValueError:
            result = None
        if isinstance(result, dict) and result.get('success') is False:
            return '平台返回失败（success=false），请检查设备标识和认证配置'
        if cfg.successCode and (not isinstance(result, dict) or str(result.get('code')) != cfg.successCode):
            return '平台业务码未通过'
        return ''
    if capture is not None:
        capture['address'] = f"{'mqtts' if cfg.tls else 'mqtt'}://{cfg.host}:{cfg.effective_port}/{topic}"
    from paho.mqtt import client as mqtt
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cfg.clientId or cfg.deviceMark,
                         reconnect_on_failure=False)
    if cfg.username:
        client.username_pw_set(cfg.username, cfg.password)
    if cfg.tls:
        client.tls_set()
    client.connect_timeout = 5
    client.connect(cfg.host, cfg.effective_port)
    client.loop_start()
    try:
        info = client.publish(topic, payload, qos=1, retain=False)
        info.wait_for_publish(timeout=10)
        return '' if info.is_published() else 'MQTT 未收到发布确认'
    finally:
        client.disconnect()
        client.loop_stop()


def dispatch():
    cfg = config()
    if not cfg.enabled:
        return False
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT * FROM inspection_uploads WHERE target=? AND due<=?
            AND state IN ('ready','retry','queued','sending') ORDER BY due,created LIMIT 1""",
            (target(cfg), time.time())).fetchone()
        if not row:
            return False
        attempt = row['attempts'] + 1
        db.execute("UPDATE inspection_uploads SET state='sending',due=?,attempts=? WHERE id=?",
                   (time.time()+90, attempt, row['id']))
    captured = {}
    attempted_at = store.now()
    payload = row['payload']
    try:
        # Older queued reports contain the original created value, possibly under a mapped key.
        body = json.loads(payload)
        data = body['dataList'][0]['data']
        for key in ('timestamp', cfg.fields.get('timestamp', 'timestamp')):
            if data.get(key) == row['created']:
                data[key] = telemetry_timestamp(row['created'])
                payload = json.dumps(body, ensure_ascii=False)
                break
        error = send(cfg, payload, captured)
    except Exception as exc:
        error = '上传失败 · ' + type(exc).__name__
    state = 'sent' if not error else 'retry' if attempt == 1 else 'queued'
    delay = 2 if attempt == 1 else min(300, 30 * 2 ** min(4, attempt-2))
    with store.connection() as db:
        db.execute('INSERT INTO inspection_upload_attempts(upload_id,owner,barcode,attempted_at,address,request,response,status_code,error) VALUES(?,?,?,?,?,?,?,?,?)',
                   (row['id'], row['owner'], row['barcode'], attempted_at, captured.get('address', ''), payload, captured.get('response'), captured.get('status_code'), error))
        db.execute("""UPDATE inspection_uploads SET state=?,error=?,due=? WHERE id=? AND attempts=?""",
                   (state, error, time.time()+delay, row['id'], attempt))
    return True


async def dispatch_loop():
    while True:
        try:
            if await asyncio.to_thread(dispatch):
                continue
        except Exception:
            log.exception('上传队列处理失败')
        await asyncio.sleep(1)
