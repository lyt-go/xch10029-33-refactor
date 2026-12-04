"""评审采用办理路由：工作台回查、撤段、凭据开工、冲突与历史回查。

所有业务判定都在 ``app.services.adoption.AdoptionService`` 中收拢，
路由层只做参数转接与序列化。业务拒绝沿用全站约定：HTTP 200 +
``{"ok": false, "code": ..., "message": ...}``。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import AdoptionStartPayload, SegmentRevokePayload
from app.services.adoption import adoption_service

router = APIRouter(prefix="/api/adoption", tags=["评审采用办理"])


@router.get("/workbench/{ref}")
def workbench_by_ref(ref: str) -> dict:
    """工程/评审工作台：按意见编号（RV-372）或受理号（AD-618）返回关联受理。"""
    return adoption_service.workbench(ref)


@router.get("/workbench")
def workbench_query(opinion: str | None = None, acceptance_no: str | None = None,
                    ref: str | None = None) -> dict:
    target = ref or opinion or acceptance_no
    if not target:
        return {
            "ok": False,
            "code": "REF_REQUIRED",
            "message": "请通过路径或 query 提供评审意见编号（如 RV-372）或受理号（如 AD-618）。",
        }
    return adoption_service.workbench(target)


@router.get("/cases/{case_no}")
def case_detail(case_no: str) -> dict:
    """从原受理查全档：意见版本、段资格、凭据、实签、事件、冲突与可办范围。"""
    return adoption_service.case_snapshot(case_no)


@router.get("/conflicts/{case_no}")
def case_conflicts(case_no: str) -> dict:
    """原受理的事实冲突与后续可办范围（撤销与开工并发后仍可查）。"""
    return adoption_service.conflict_view(case_no)


@router.get("/opinions/{opinion_code}")
def opinion_detail(opinion_code: str) -> dict:
    """单份意见版本的采用资格判定与施工段资格。"""
    verdict = adoption_service.judge_opinion(opinion_code)
    return verdict.to_dict()


@router.post("/opinions/{opinion_code}/segments/{segment_code}/revoke")
def revoke_segment_path(opinion_code: str, segment_code: str,
                        payload: SegmentRevokePayload | None = None) -> dict:
    payload = payload or SegmentRevokePayload()
    return adoption_service.revoke_segment(
        opinion_code=opinion_code,
        segment_code=segment_code,
        segment_name=payload.segment_name,
        reason=payload.reason or payload.remark,
        operator=payload.operator or "评审席",
        revoke_time=payload.revoke_time,
    ).to_dict()


@router.post("/revoke-segment")
def revoke_segment_body(payload: SegmentRevokePayload) -> dict:
    return adoption_service.revoke_segment(
        opinion_code=payload.opinion_code,
        segment_code=payload.segment_code,
        segment_name=payload.segment_name,
        reason=payload.reason or payload.remark,
        operator=payload.operator or "评审席",
        revoke_time=payload.revoke_time,
    ).to_dict()


@router.post("/start-requests")
def start_request(payload: AdoptionStartPayload) -> dict:
    """意见采用请求：凭已确认意见 + 处置凭据申请段级实际开工。"""
    return adoption_service.start_request(payload.model_dump()).to_dict()


@router.post("/start")
def start_alias(payload: AdoptionStartPayload) -> dict:
    return adoption_service.start_request(payload.model_dump()).to_dict()


@router.post("/credentials/{credential_no}/start")
def credential_start(credential_no: str, payload: AdoptionStartPayload) -> dict:
    """工程治理使用评审采用处置凭据办理实际开工。"""
    data = payload.model_dump()
    data["credential_no"] = credential_no
    return adoption_service.start_request(data).to_dict()


@router.get("/segments")
def list_segments(case_no: str | None = None, opinion_code: str | None = None) -> dict:
    """施工段资格清单与当前实际开工班组（查“谁获得了排水段”）。"""
    return adoption_service.list_segments(case_no=case_no, opinion_code=opinion_code)


@router.get("/trace")
def trace_starts(project: str | None = None, opinion: str | None = None,
                 date: str | None = None, case_no: str | None = None,
                 crew: str | None = None) -> dict:
    """按原项目、原意见、时间回查已确认采用的旧开工依据。"""
    return adoption_service.trace_starts(
        project=project, opinion=opinion, date=date, case_no=case_no, crew=crew)


@router.get("/events/{case_no}")
def case_events(case_no: str) -> dict:
    return {"ok": True, "case_no": case_no, "events": adoption_service.events(case_no)}


@router.post("/reset")
def reset_fixture() -> dict:
    """恢复内置场景夹具（供联调与重复验证；不影响其他 18 个模块数据）。"""
    return adoption_service.reset_fixture()
