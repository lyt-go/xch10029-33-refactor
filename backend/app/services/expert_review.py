"""专家评审领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

意见采用请求的资格判定、撤段与结果说明收拢在
``app.services.adoption.AdoptionService``；本模块只把工作台动作
分派过去，既有四个通用动作仍走基类原口径，输出文案与状态流转不变。
"""
from __future__ import annotations

from typing import Any, TYPE_CHECKING

from app.services.base import BaseModuleService
from app.services.adoption import adoption_service
from app.store import store

if TYPE_CHECKING:
    from app.schemas import ActionPayload


class ExpertReviewService(BaseModuleService):
    MODULE = "expert_review"
    ENTITY = "评审意见"
    OPERATION_TERM = "组织评审"
    ACTION_HOLD = None
    LIST_FIELDS = ["评审项目", "评审专家", "评审意见", "风险等级", "处理建议", "评审日期", "记录人", "备注说明"]
    EXTRA_FILTER_FIELDS = ["意见编号", "资格状态", "项目编号", "关联受理号", "关联凭据编号"]
    REQUIRED_FIELDS = ["评审项目", "评审专家", "评审意见"]
    STATUS_ORDER = ["待评审", "评审中", "已出具", "已采纳", "有争议"]
    ACTION_RULES = {"组织评审": "评审中", "出具意见": "已出具", "采纳建议": "已采纳", "记录争议": "有争议"}
    NEGATIVE_ACTIONS = []

    # 收拢后的评审采用办理动作（携带段定位参数时走统一判定器）
    ADOPTION_ACTIONS = {"撤销施工段", "撤去施工段", "评审撤段"}

    def run_action(
        self,
        entry_id: int,
        action: str,
        payload: "ActionPayload | None" = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action in self.ADOPTION_ACTIONS:
            return self._revoke_segment_action(entry_id, action, payload)
        return super().run_action(entry_id, action, payload)

    def _revoke_segment_action(
        self,
        entry_id: int,
        action: str,
        payload: "ActionPayload | None",
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        data = payload.model_dump() if payload is not None else {}
        params = data.get("params") or {}
        opinion_code = data.get("opinion_code") or entry.get("意见编号")
        segment_code = data.get("segment_code") or params.get("segment_code")
        segment_name = (
            data.get("segment_name")
            or data.get("segment")
            or params.get("segment_name")
            or params.get("segment")
        )
        reason = data.get("reason") or data.get("remark") or params.get("reason")
        operator = data.get("operator") or "评审席"
        verdict = adoption_service.revoke_segment(
            opinion_code=opinion_code,
            segment_code=segment_code,
            segment_name=segment_name,
            reason=reason,
            operator=operator,
            revoke_time=data.get("request_time"),
        )
        if not verdict.ok:
            return None, verdict.message
        refreshed = store.find(self.MODULE, entry_id)
        return refreshed or entry, verdict.message
