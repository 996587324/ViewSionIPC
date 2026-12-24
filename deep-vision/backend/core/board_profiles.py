"""板型按编号、装配版本与工序区分；检测默认直接使用所选配方。"""
from pydantic import BaseModel, Field, ConfigDict, model_validator
from fastapi import HTTPException


class BoardProfile(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    code: str = Field(default='', max_length=100)
    revision: str = Field(default='', max_length=100)
    operation: str = Field(default='', max_length=100)

    @model_validator(mode='after')
    def complete(self):
        if any((self.code, self.revision, self.operation)) and not all((self.code, self.revision, self.operation)):
            raise ValueError('板型编号、装配版本与检测工序须一起填写')
        return self


def confirm_board(profile, confirmation):
    expected = BoardProfile.model_validate(profile or {})
    if not expected.code:
        return None  # 旧配方保持原行为，编辑时可补齐板型资料。
    # 工作台已取消人工核对步骤，不能把选择配方伪记为人工核对通过。
    # 旧客户端仍可显式提交确认；提交了不一致的资料时继续报错。
    if confirmation is None:
        return {'status': 'not_verified', 'method': 'recipe_selection', **expected.model_dump(),
                'reason': '按所选配方检测；未人工核对或自动识别实物板型'}
    if confirmation != expected:
        raise HTTPException(422, '请核对实物板型、装配版本及检测工序，并确认后再检测；当前确认与配方不匹配')
    return {'status': 'confirmed', 'method': 'manual', **expected.model_dump(),
            'reason': '操作者已核对板型信息；本次未自动识别实物型号'}
