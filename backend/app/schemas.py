"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    """工作台动作请求。

    既有四个通用动作只使用 ``action``（与 ``remark``），输出口径不变；
    评审采用/凭据开工等收拢后的请求处理可携带段、班组、凭据等定位参数，
    全部为可选字段，旧调用方无需改动。
    """

    action: str
    remark: str | None = None
    # 评审采用请求的结构化定位参数（均可选）
    opinion_code: str | None = None
    acceptance_no: str | None = None
    project_code: str | None = None
    segment_code: str | None = None
    segment: str | None = None
    segment_name: str | None = None
    crew_name: str | None = None
    crew_code: str | None = None
    credential_no: str | None = None
    operator: str | None = None
    signer: str | None = None
    reason: str | None = None
    request_time: str | None = None
    params: dict[str, Any] | None = None


class SegmentRevokePayload(BaseModel):
    """评审席撤去施工段请求。"""

    opinion_code: str | None = None
    segment_code: str | None = None
    segment_name: str | None = None
    reason: str | None = None
    operator: str | None = "评审席"
    revoke_time: str | None = None
    remark: str | None = None


class AdoptionStartPayload(BaseModel):
    """工程治理凭评审采用处置凭据办理实际开工的请求。"""

    acceptance_no: str | None = None
    project_code: str | None = None
    opinion_code: str | None = None
    segment_code: str | None = None
    segment_name: str | None = None
    crew_name: str = Field(..., min_length=1)
    crew_code: str | None = None
    credential_no: str | None = None
    signer: str | None = None
    request_time: str | None = None
    remark: str | None = None
