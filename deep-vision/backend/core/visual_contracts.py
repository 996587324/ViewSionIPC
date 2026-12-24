"""网页调试与平台监控的统一合同：坐标均为原图左上角像素，不作为生产检测记录。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class DebugRegion(Contract):
    name: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=100)
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    expected_count: int = Field(default=1, ge=0, le=1000)
    crop_name: str = Field(default='', max_length=80)
    expected_text: str = Field(default='', max_length=100)


class SequenceItem(Contract):
    label: str = Field(min_length=1, max_length=100)
    expected_text: str = Field(default='', max_length=100)


class SequenceCheck(Contract):
    """每一项代表一个必需目标，重复类别表示需要多个；不使用安装位小框。"""
    items: list[SequenceItem] = Field(min_length=1, max_length=128)
    check_order: bool = True
    direction: Literal['left_to_right', 'right_to_left', 'top_to_bottom', 'bottom_to_top'] = 'left_to_right'
    basis: Literal['image', 'reference'] = 'image'
    min_gap_ratio: float = Field(default=.01, ge=.001, le=.2)


class InferenceCrop(Contract):
    """送入模型前真正裁剪的区域，与装配数量判定区域独立。"""
    name: str = Field(min_length=1, max_length=80)
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    expected_total: int | None = Field(default=None, ge=0, le=1000)
    sequence: SequenceCheck | None = None


class AlignmentSettings(Contract):
    enabled: bool = False
    method: Literal['similarity', 'perspective'] = 'similarity'
    primary: InferenceCrop | None = None
    auxiliaries: list[InferenceCrop] = Field(default_factory=list, max_length=4)
    # 箭头仅定义参考方向；变换由独立固定特征求解，不依据待检标签纠正。
    direction_degrees: float = Field(default=0, ge=-180, le=180)
    min_inliers: int = Field(default=10, ge=6, le=200)
    min_inlier_ratio: float = Field(default=.6, ge=.3, le=1)
    max_error: float = Field(default=3, ge=.5, le=10)
    min_scale: float = Field(default=.25, ge=.05, le=1)
    max_scale: float = Field(default=4, ge=1, le=10)


class TextVerification(Contract):
    enabled: bool = False
    min_confidence: float = Field(default=.85, ge=.5, le=1)
    rotations: list[Literal[0, 90, 180, 270]] = Field(default_factory=lambda: [0, 180], min_length=1, max_length=4)


class ImageEnhancement(Contract):
    """推理前的颜色增强，不改变原图大小、方向及坐标。"""
    enabled: bool = False
    brightness: int = Field(default=0, ge=-100, le=100)
    contrast: float = Field(default=1, ge=.5, le=2)
    gamma: float = Field(default=1, ge=.3, le=3)
    clahe_enabled: bool = False
    clahe_clip_limit: float = Field(default=2, ge=.1, le=8)
    clahe_grid_size: int = Field(default=8, ge=2, le=32)


class DebugSettings(Contract):
    model_ref: str = Field(default='', max_length=2200)
    mode: Literal['model', 'recipe'] = 'model'
    confidence: float = Field(default=.5, gt=0, le=1)
    iou: float = Field(default=.45, gt=0, le=1)
    image_width: int = Field(default=0, ge=0, le=20000)
    image_height: int = Field(default=0, ge=0, le=20000)
    geometry_mode: Literal['pixel', 'relative'] = 'pixel'
    image_enhancement: ImageEnhancement = Field(default_factory=ImageEnhancement)
    regions: list[DebugRegion] = Field(default_factory=list, max_length=128)
    defect_labels: list[str] = Field(default_factory=list, max_length=128)
    use_location: bool = False
    plan_id: str = Field(default='', max_length=100)
    inference_mode: Literal['whole', 'crop'] = 'whole'
    crops: list['InferenceCrop'] = Field(default_factory=list, max_length=16)
    label_size: Literal['small', 'medium', 'large'] = 'large'
    # 缺省使用旧规则，避免读取历史配方时改变现场判定行为。
    inspection_scene: Literal['legacy', 'assembly', 'defect', 'mixed'] = 'legacy'
    allowed_labels: list[str] = Field(default_factory=list, max_length=128)
    other_label_policy: Literal['ignore', 'review', 'ng'] = 'ignore'
    alignment: AlignmentSettings = Field(default_factory=AlignmentSettings)
    text_verification: TextVerification = Field(default_factory=TextVerification)

    @model_validator(mode='after')
    def geometry(self):
        names = [region.name.strip().casefold() for region in self.regions]
        if len(names) != len(set(names)) or any(not name for name in names):
            raise ValueError('检测区域名称须非空且唯一')
        if any(not label.strip() or len(label) > 100 for label in self.defect_labels):
            raise ValueError('缺陷类别无效')
        if any(not label.strip() or len(label) > 100 for label in self.allowed_labels) or len(set(self.allowed_labels)) != len(self.allowed_labels):
            raise ValueError('允许类别须非空、不重复且不超过100字符')
        return self


class MonitorCell(Contract):
    name: str = Field(default='', max_length=100)
    source_id: str = Field(default='', max_length=100)
    camera_device: str = Field(default='', max_length=500)
    workcell_id: str = Field(default='', max_length=100)
    inference: bool = True
    max_fps: int = Field(default=5, ge=1, le=30)
    loop_video: bool = True
    settings: DebugSettings = Field(default_factory=DebugSettings)


class DebugWorkspace(Contract):
    settings: DebugSettings = Field(default_factory=DebugSettings)
    current_frame_id: str = Field(default='', max_length=100)


class MonitorWorkspace(Contract):
    layout: Literal['1x1', '2x2', '2x3', '3x3'] = '2x2'
    cells: list[MonitorCell] = Field(default_factory=lambda: [MonitorCell() for _ in range(9)], min_length=9, max_length=9)


class WorkspaceSave(Contract):
    revision: int = Field(ge=0)
    data: dict


class DebugRun(Contract):
    frame_id: str
    settings: DebugSettings
