"""Immutable workcell recipe versions and the independent deployment lifecycle."""
import base64
import binascii
import hashlib
import io
import json
import sqlite3
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator

from core import store
from core.paths import within
from routers.edge import admin, device_id, device_row, encode, release_row, row_or_404

router = APIRouter(prefix="/edge", tags=["vision-plans"])


class Region(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=100)
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    expected_count: int = Field(ge=0, le=100)


class PlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: str = Field(min_length=1, max_length=100)
    image_width: int = Field(ge=32, le=8192)
    image_height: int = Field(ge=32, le=8192)
    confidence: float = Field(gt=0, le=1)
    iou_threshold: float = Field(gt=0, le=1)
    use_location: bool = False
    reference_x: float = Field(ge=0)
    reference_y: float = Field(ge=0)
    match_threshold: float = Field(gt=0, le=1)
    angle_range: float = Field(ge=0, le=30)
    template_base64: str = Field(default="", max_length=2_796_204)
    regions: list[Region] = Field(min_length=1, max_length=128)
    defect_labels: list[str] = Field(default_factory=list, max_length=128)

    @model_validator(mode="after")
    def validate_geometry(self):
        if not self.name.strip() or self.reference_x >= self.image_width or self.reference_y >= self.image_height:
            raise ValueError("方案名称或定位基准无效")
        if any(not label.strip() or len(label) > 100 for label in self.defect_labels):
            raise ValueError("缺陷类别不能为空或超过 100 个字符")
        names = set()
        for region in self.regions:
            name = region.name.strip().casefold()
            if not name or name in names or not region.label.strip():
                raise ValueError("安装位名称必须唯一，且必须配置检测类别")
            names.add(name)
            if region.x + region.width > self.image_width or region.y + region.height > self.image_height:
                raise ValueError("安装位超出图像范围")
        if bool(self.template_base64) != self.use_location:
            raise ValueError("启用定位时必须提供模板")
        if self.use_location:
            try:
                data = base64.b64decode(self.template_base64, validate=True)
                if len(data) > 2 * 1024**2:
                    raise ValueError("定位模板超过 2 MiB")
                with Image.open(io.BytesIO(data)) as image:
                    if image.format != "PNG" or not (1 <= image.width <= self.image_width and 1 <= image.height <= self.image_height):
                        raise ValueError("定位模板必须是尺寸匹配的 PNG")
                    image.verify()
            except (OSError, binascii.Error, Image.DecompressionBombError) as exc:
                raise ValueError("定位模板不是有效的 PNG") from exc
        return self


class Publish(BaseModel):
    release_id: str
    version: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    note: str = Field(min_length=1, max_length=1000)


class Assignment(BaseModel):
    plan_id: str


class Stage(BaseModel):
    state: Literal["downloaded", "validated", "failed"]
    message: str = Field(default="", max_length=500)


def _plan(db, plan_id):
    row = row_or_404(db.execute("SELECT * FROM edge_plans WHERE id=?", (plan_id,)).fetchone())
    if json.loads(row['spec']).get('contract') == 'web-inspection-recipe-v2':
        raise HTTPException(409, '此版本为网页裁剪配方，请通过配方接口操作；当前上位机不支持此合同')
    return row


def _deployment(db, deployment_id, identity):
    row = db.execute("SELECT * FROM edge_plan_deployments WHERE id=? AND device_id=?", (deployment_id, identity)).fetchone()
    if row is None:
        raise HTTPException(404, "未找到本工位的下发任务")
    return row


def _pointer(db, identity):
    return db.execute("SELECT * FROM edge_plan_device_state WHERE device_id=?", (identity,)).fetchone()


def _event(db, deployment_id, state, message):
    stamp = store.now()
    db.execute("UPDATE edge_plan_deployments SET state=?,message=?,updated_at=? WHERE id=?", (state, message, stamp, deployment_id))
    db.execute("INSERT INTO edge_plan_events(deployment_id,state,message,created_at) VALUES(?,?,?,?)", (deployment_id, state, message, stamp))


def current_deployment(db, identity):
    pointer = _pointer(db, identity)
    if not pointer or not pointer["desired_id"]:
        return None
    task = _deployment(db, pointer["desired_id"], identity)
    plan = _plan(db, task["plan_id"])
    return {**dict(task), "name": plan["name"], "version": plan["version"],
            "product": plan["product"], "station": plan["station"]}


def confirm_active(db, identity, deployment_id, active_release):
    """The active pointer records what the station actually runs, independently of its next assignment."""
    pointer = _pointer(db, identity)
    if deployment_id is None and (not pointer or not pointer["active_id"]):
        return
    if deployment_id is not None:
        task = _deployment(db, deployment_id, identity)
        if task["state"] not in ("validated", "active"):
            raise HTTPException(409, "方案未经工位试跑，不能标记启用")
        if _plan(db, task["plan_id"])["release_id"] != active_release:
            raise HTTPException(409, "实际模型与已试跑的方案不一致")
        if task["state"] != "active":
            _event(db, deployment_id, "active", "工位已确认实际启用")
    db.execute("UPDATE edge_plan_device_state SET active_id=? WHERE device_id=?", (deployment_id, identity))


@router.post("/device/plans/drafts", status_code=201)
def upload_draft(data: PlanDraft, request: Request):
    identity = device_id(request)
    with store.connection() as db:
        device = row_or_404(db.execute("SELECT product,station FROM edge_devices WHERE id=?", (identity,)).fetchone())
        plan_id = uuid.uuid4().hex
        db.execute("""INSERT INTO edge_plans(id,name,product,station,spec,draft_by,created_at)
                      VALUES(?,?,?,?,?,?,?)""",
                   (plan_id, data.name.strip(), device["product"], device["station"], encode(data.model_dump()), identity, store.now()))
    return {"id": plan_id}


@router.get("/plans")
def plans():
    with store.connection() as db:
        return [dict(row) for row in db.execute("""SELECT id,name,product,station,state,version,release_id,
                   draft_by,created_at,published_at,published_by,note FROM edge_plans
                   WHERE COALESCE(json_extract(spec,'$.contract'),'') <> 'web-inspection-recipe-v2'
                   ORDER BY created_at DESC""")]


@router.get("/plans/{plan_id}")
def plan_detail(plan_id: str):
    with store.connection() as db:
        row = _plan(db, plan_id)
        spec = json.loads(row["spec"])
        template = spec.pop("template_base64", "")
        return {**{k: row[k] for k in row.keys() if k not in ("spec", "package")},
                "spec": spec, "has_template": bool(template)}


@router.get("/plans/{plan_id}/template")
def plan_template(plan_id: str):
    with store.connection() as db:
        template = json.loads(_plan(db, plan_id)["spec"])["template_base64"]
    if not template:
        raise HTTPException(404, "此方案未配置定位模板")
    return Response(base64.b64decode(template), media_type="image/png")


@router.post("/plans/{plan_id}/publish")
def publish(plan_id: str, data: Publish, request: Request):
    admin(request, "VisionPublish")
    try:
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            plan = _plan(db, plan_id)
            if plan["state"] != "draft":
                raise HTTPException(409, "已发布方案不能覆盖")
            model = json.loads(release_row(db, data.release_id, require_available=True)["manifest"])
            if (model["product"], model["station"]) != (plan["product"], plan["station"]):
                raise HTTPException(409, "模型的产品或工位与方案不一致")
            spec = json.loads(plan["spec"])
            labels = {r["label"].casefold() for r in spec["regions"]} | {
                label.casefold() for label in spec.get("defect_labels", [])}
            if not labels.issubset({label.casefold() for label in model["labels"]}):
                raise HTTPException(422, "模型类别与方案安装位或缺陷规则不一致")
            package = encode({"contract": "inspection-plan-v1", "id": plan_id, "name": plan["name"],
                              "version": data.version, "product": plan["product"], "station": plan["station"],
                              "spec": spec, "model": model})
            db.execute("""UPDATE edge_plans SET state='published',version=?,release_id=?,package=?,
                          published_at=?,published_by=?,note=? WHERE id=?""",
                       (data.version, data.release_id, package, store.now(), request.state.user["username"], data.note, plan_id))
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "同产品、工位、方案名称与版本已存在") from exc
    return {"id": plan_id, "version": data.version}


@router.post("/devices/{identity}/plan-assignment", status_code=201)
def assign_plan(identity: str, data: Assignment, request: Request):
    admin(request, "VisionPublish")
    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        device = device_row(db, identity)
        db.execute('DELETE FROM edge_model_delivery_requests WHERE device_id=?', (identity,))
        plan = _plan(db, data.plan_id)
        if not device["enabled"] or plan["state"] != "published" or (plan["product"], plan["station"]) != (device["product"], device["station"]):
            raise HTTPException(409, "目标工位未启用，或方案未发布、产品或工位不匹配")
        release_row(db, plan["release_id"], require_available=True)
        previous = current_deployment(db, identity)
        if previous and previous["plan_id"] == data.plan_id and previous["state"] != "failed":
            return {"id": previous["id"]}
        deployment_id = uuid.uuid4().hex
        stamp = store.now()
        db.execute("""INSERT INTO edge_plan_deployments(id,device_id,plan_id,state,created_by,created_at,updated_at)
                      VALUES(?,?,?,'pending',?,?,?)""",
                   (deployment_id, identity, data.plan_id, request.state.user["username"], stamp, stamp))
        db.execute("""INSERT INTO edge_plan_device_state(device_id,desired_id) VALUES(?,?)
                      ON CONFLICT(device_id) DO UPDATE SET desired_id=excluded.desired_id""", (identity, deployment_id))
        _event(db, deployment_id, "pending", "等待工位下载")
    return {"id": deployment_id}


@router.get("/plan-deployments")
def deployments():
    with store.connection() as db:
        return [dict(row) for row in db.execute("""SELECT d.*,p.name,p.version,p.product,p.station,p.release_id,
                   e.name AS device_name,
                   EXISTS(SELECT 1 FROM edge_device_deletions WHERE device_id=e.id) AS device_deleted,
                   COALESCE(s.desired_id=d.id,0) AS is_desired,
                   COALESCE(s.active_id=d.id,0) AS is_active
                   FROM edge_plan_deployments d JOIN edge_plans p ON p.id=d.plan_id
                   JOIN edge_devices e ON e.id=d.device_id LEFT JOIN edge_plan_device_state s ON s.device_id=d.device_id
                   ORDER BY d.created_at DESC LIMIT 250""")]


@router.get("/plan-deployments/{deployment_id}/events")
def deployment_events(deployment_id: str):
    with store.connection() as db:
        return [dict(row) for row in db.execute("SELECT state,message,created_at FROM edge_plan_events WHERE deployment_id=? ORDER BY id", (deployment_id,))]


def _desired(db, identity, deployment_id):
    task = _deployment(db, deployment_id, identity)
    pointer = _pointer(db, identity)
    if not pointer or pointer["desired_id"] != deployment_id:
        raise HTTPException(409, "工位分配已变化，请同步后再试")
    return task


@router.get("/device/plan-deployments/{deployment_id}/package")
def download_plan(deployment_id: str, request: Request):
    with store.connection() as db:
        task = _desired(db, device_id(request), deployment_id)
        plan = _plan(db, task["plan_id"])
        release_row(db, plan["release_id"], require_available=True)
        package = plan["package"]
        return {"package": package, "sha256": hashlib.sha256(package.encode()).hexdigest()}


@router.get("/device/plan-deployments/{deployment_id}/model")
def download_plan_model(deployment_id: str, request: Request):
    with store.connection() as db:
        task = _desired(db, device_id(request), deployment_id)
        model = release_row(db, _plan(db, task["plan_id"])["release_id"], require_available=True)
        return FileResponse(within(model["path"], ("edge/releases",)), filename="model.onnx")


@router.post("/device/plan-deployments/{deployment_id}/stage")
def report_stage(deployment_id: str, data: Stage, request: Request):
    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        task = _desired(db, device_id(request), deployment_id)
        state = task["state"]
        if state == "active" and data.state == "failed":
            pointer = _pointer(db, task["device_id"])
            if pointer and pointer["active_id"] == deployment_id:
                db.execute("INSERT INTO edge_plan_events(deployment_id,state,message,created_at) VALUES(?,?,?,?)",
                           (deployment_id, "failed", data.message, store.now()))
                return {"state": state}
        elif state == "active" or (state == "validated" and data.state in ("downloaded", "validated")):
            return {"state": state}
        if state == data.state:
            return {"state": state}
        if data.state == "validated" and state != "downloaded":
            raise HTTPException(409, "必须先完成下载校验")
        _event(db, deployment_id, data.state, data.message)
    return {"state": data.state}
