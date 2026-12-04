"""工程治理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

实际开工不再只翻状态：新增的“凭据开工/开工申请”动作统一委托
``AdoptionService``，凭评审采用处置凭据确认实际用到的意见，完成
段级资格、排他争用判定与开工实签落账。既有四个通用动作
（批准立项/开工登记/竣工登记/验收通过）仍走基类原口径。
"""
from __future__ import annotations

from typing import Any, TYPE_CHECKING

from app.services.base import BaseModuleService
from app.services.adoption import adoption_service
from app.store import store

if TYPE_CHECKING:
    from app.schemas import ActionPayload


class EngineeringTreatService(BaseModuleService):
    MODULE = "engineering_treat"
    ENTITY = "治理工程"
    OPERATION_TERM = "批准立项"
    ACTION_HOLD = None
    LIST_FIELDS = ["关联隐患点", "工程类型", "承建单位", "工程进度", "投资金额", "监理单位", "开工日期", "备注说明"]
    EXTRA_FILTER_FIELDS = ["受理号", "关联意见编号", "项目编号", "凭据编号", "段编号", "开工单号", "开工班组"]
    REQUIRED_FIELDS = ["关联隐患点", "工程类型", "承建单位"]
    STATUS_ORDER = ["待立项", "施工中", "已竣工", "验收中", "已验收"]
    ACTION_RULES = {"批准立项": "施工中", "开工登记": "已竣工", "竣工登记": "验收中", "验收通过": "已验收"}
    NEGATIVE_ACTIONS = []

    # 收拢后的评审采用处置凭据开工动作
    ADOPTION_ACTIONS = {"凭据开工", "评审采用开工", "开工申请", "凭凭据开工"}

    def run_action(
        self,
        entry_id: int,
        action: str,
        payload: "ActionPayload | None" = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action in self.ADOPTION_ACTIONS:
            return self._credential_start_action(entry_id, action, payload)
        return super().run_action(entry_id, action, payload)

    def _credential_start_action(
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

        def pick(*keys: str) -> Any:
            for key in keys:
                if data.get(key):
                    return data[key]
                if params.get(key):
                    return params[key]
            return None

        request = {
            "acceptance_no": pick("acceptance_no") or entry.get("受理号"),
            "project_code": pick("project_code") or entry.get("项目编号"),
            "opinion_code": pick("opinion_code") or entry.get("关联意见编号"),
            "segment_code": pick("segment_code", "段编号") or entry.get("段编号"),
            "segment_name": pick("segment_name", "segment", "段名称"),
            "crew_name": pick("crew_name", "承建单位") or entry.get("承建单位"),
            "crew_code": pick("crew_code"),
            "credential_no": pick("credential_no") or entry.get("凭据编号"),
            "signer": pick("signer", "operator"),
            "request_time": pick("request_time"),
            "remark": data.get("remark"),
        }
        verdict = adoption_service.start_request(request)
        if not verdict.ok:
            return None, verdict.message
        refreshed = store.find(self.MODULE, entry_id)
        return refreshed or entry, verdict.message
