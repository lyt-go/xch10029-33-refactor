"""专家评审 × 工程治理：意见采用请求的统一受理、判定与结果说明。

重构目标（对应任务要求）：

1. 专家评审侧的“意见采用”与工程治理侧的“开工办理”原本各自翻状态，
   现在统一收拢到 ``AdoptionService``：所有“意见采用请求”都经过
   ``judge_*`` 判定，机器可读的 ``code`` 与面向办理人的 ``message``
   （结果说明）在同一处口径产出。
2. 工程实际开工必须出示**评审采用处置凭据**（``CZ-*``），凭据绑定
   项目、意见版本、受理号与许可段，由此确认“实际用到的意见”。
3. 工程申请只能使用**已确认有资格**的评审意见：RV-372 已采纳可办；
   RV-373 尚在审，任何情况下都不能自动替换 RV-372 或凭它补授权。
4. 段级资格独立：评审席撤去主体施工段（SG-MAIN）不影响独立排水段
   （SG-DRAIN）的资格；但一个未撤销资格的排水段只能有一个实际开工
   班组，排他性以“开工实签”在先为准。
5. 原受理（AD-618）不可变留档，凭据、实签、撤销与拒绝事件全部入账，
   可从原受理回查事实冲突、后续可办范围，以及旧开工（AD-512/RV-2501）
   的原项目、原意见与时间依据。

既有 18 个模块的通用动作（组织评审/出具意见/采纳建议/记录争议、
批准立项/开工登记/…）及其输出文案、CSV 列口径均不经由此处改写。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.adoption_ledger import AdoptionLedger, now_text
from app.store import store

# ─────────────────────────────────────────────────────────────────────
# 稳定判定码与统一结果说明（收拢口径，路由/通用动作/工作台共用）
# ─────────────────────────────────────────────────────────────────────

CODE_WORKBENCH_OK = "WORKBENCH_OK"
CODE_CASE_NOT_FOUND = "CASE_NOT_FOUND"
CODE_OPINION_NOT_FOUND = "OPINION_NOT_FOUND"
CODE_OPINION_QUALIFIED = "OPINION_QUALIFIED"
CODE_OPINION_UNDER_REVIEW = "OPINION_UNDER_REVIEW"
CODE_OPINION_NOT_CONFIRMED = "OPINION_NOT_CONFIRMED"
CODE_SEGMENT_NOT_FOUND = "SEGMENT_NOT_FOUND"
CODE_SEGMENT_REVOKED = "SEGMENT_REVOKED"
CODE_SEGMENT_ALREADY_REVOKED = "SEGMENT_ALREADY_REVOKED"
CODE_SEGMENT_UNDER_REVIEW = "SEGMENT_UNDER_REVIEW"
CODE_CREDENTIAL_REQUIRED = "CREDENTIAL_REQUIRED"
CODE_CREDENTIAL_NOT_FOUND = "CREDENTIAL_NOT_FOUND"
CODE_CREDENTIAL_OPINION_MISMATCH = "CREDENTIAL_OPINION_MISMATCH"
CODE_CREDENTIAL_SCOPE_EXCLUDED = "CREDENTIAL_SCOPE_EXCLUDED"
CODE_CREW_REQUIRED = "CREW_REQUIRED"
CODE_SEGMENT_ALREADY_STARTED = "SEGMENT_ALREADY_STARTED"
CODE_START_ALREADY_RECORDED = "START_ALREADY_RECORDED"
CODE_START_OK = "START_OK"
CODE_REVOKE_OK = "SEGMENT_REVOKED_RECORDED"
CODE_BAD_REQUEST = "BAD_REQUEST"


@dataclass
class Verdict:
    """一次意见采用请求的判定结果：``ok`` 决定办理是否成立，
    ``code`` 供程序分支，``message`` 是统一口径的结果说明。"""

    ok: bool
    code: str
    message: str
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = {"ok": self.ok, "code": self.code, "message": self.message}
        payload.update(self.detail)
        return payload


# ─────────────────────────────────────────────────────────────────────
# 场景夹具：同一工程的两个意见版本 + AD-618 待开工受理 + 历史旧开工
# ─────────────────────────────────────────────────────────────────────

PROJECT_CODE = "GC-BX-2026-0618"
PROJECT_NAME = "宝兴蜂桶寨滑坡治理工程"
HAZARD_POINT = "HP-25001"

ORIGINAL_CREW = "蜀西地质工程一队"
LATER_CREW = "川南排水工程班"

AD618 = "AD-618"
RV372 = "RV-372"
RV373 = "RV-373"
CRED_618 = "CZ-AD618-RV372"
SEG_MAIN = "SG-MAIN"
SEG_DRAIN = "SG-DRAIN"

HIST_CASE = "AD-512"
RV2501 = "RV-2501"
CRED_512 = "CZ-AD512-RV2501"
SEG_YX = "SG-YX-ALL"


def _segment(code: str, name: str, category: str, qualification: str, qcode: str, note: str) -> dict[str, Any]:
    return {
        "段编号": code,
        "段名称": name,
        "段类别": category,
        "资格": qualification,
        "资格代码": qcode,
        "资格说明": note,
        "撤销记录": None,
    }


def build_fixture() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """构造初始场景档案与种子事件。返回 (docs, seed_events)。"""
    case_618: dict[str, Any] = {
        "case_no": AD618,
        "project_code": PROJECT_CODE,
        "project_name": PROJECT_NAME,
        "hazard_point": HAZARD_POINT,
        "acceptance": {
            "受理号": AD618,
            "项目编号": PROJECT_CODE,
            "项目名称": PROJECT_NAME,
            "关联隐患点": HAZARD_POINT,
            "受理类型": "治理工程开工受理",
            "施工许可号": "XK-AD-618",
            "关联意见编号": RV372,
            "意见版本": "V1",
            "关联凭据编号": CRED_618,
            "受理班组": ORIGINAL_CREW,
            "班组编号": "CREW-SHX-01",
            "受理人": "孙工",
            "受理日期": "2026-11-20",
            "受理状态": "待开工",
            "现场实际开工": False,
            "备注": "工程工作台按已确认意见 RV-372 返回的待开工受理号；原班待命，现场未实际开工。",
        },
        "opinions": {
            RV372: {
                "意见编号": RV372,
                "项目编号": PROJECT_CODE,
                "版本": "V1（首版）",
                "工作台状态": "已采纳",
                "资格状态": "已确认",
                "资格代码": "QUALIFIED",
                "评审项目": "HP-25001宝兴蜂桶寨滑坡治理方案（第一版）",
                "评审专家": "黄教授、周研究员、吴高工",
                "评审意见": "本版方案将治理范围划分为主体施工段与独立排水段，两段工程界面独立、可分别组织实施；同意按本版意见办理受理与开工。",
                "风险等级": "高",
                "处理建议": "主体施工段实施抗滑桩与边坡防护；独立排水段实施截排水沟，可先行开工。",
                "评审日期": "2026-11-18",
                "采纳日期": "2026-11-19",
                "记录人": "张地质",
                "备注说明": "RV-372 已确认采纳，出具评审采用处置凭据 CZ-AD618-RV372，关联待开工受理 AD-618。",
                "segments": [
                    _segment(
                        SEG_MAIN, "主体施工段（抗滑桩与边坡防护）", "主体施工段",
                        "有效", "QUALIFIED", "RV-372 已确认采纳范围，随整版意见确认。",
                    ),
                    _segment(
                        SEG_DRAIN, "独立排水段（截排水沟）", "独立排水段",
                        "有效", "QUALIFIED", "独立于主体施工段单独确认资格；主体段撤段不影响本排水段。",
                    ),
                ],
            },
            RV373: {
                "意见编号": RV373,
                "项目编号": PROJECT_CODE,
                "版本": "V2（修订版）",
                "工作台状态": "评审中",
                "资格状态": "在审未确认",
                "资格代码": "UNDER_REVIEW",
                "评审项目": "HP-25001宝兴蜂桶寨滑坡治理方案（修订版）",
                "评审专家": "黄教授、张研究员（复审组）",
                "评审意见": "修订版调整了主体段与排水段的布置与工程量，复审仍在进行，尚未出具并采纳最终意见。",
                "风险等级": "",
                "处理建议": "",
                "评审日期": "",
                "采纳日期": "",
                "记录人": "李工",
                "备注说明": "RV-373 为同一工程的另一版本意见，尚在评审中；不得作为工程申请依据，不得自动替换 RV-372。",
                "segments": [
                    _segment(
                        SEG_MAIN, "主体施工段（抗滑桩与边坡防护·修订布置）", "主体施工段",
                        "在审", "UNDER_REVIEW", "RV-373 尚未评审确认，段资格未生效。",
                    ),
                    _segment(
                        SEG_DRAIN, "独立排水段（截排水沟·修订布置）", "独立排水段",
                        "在审", "UNDER_REVIEW", "RV-373 尚未评审确认，段资格未生效。",
                    ),
                ],
            },
        },
        "credentials": {
            CRED_618: {
                "凭据编号": CRED_618,
                "凭据名称": "评审采用处置凭据",
                "凭据类型": "REVIEW_ADOPTION_CREDENTIAL",
                "受理号": AD618,
                "施工许可号": "XK-AD-618",
                "项目编号": PROJECT_CODE,
                "意见编号": RV372,
                "意见版本": "V1（首版）",
                "签发对象班组": ORIGINAL_CREW,
                "签发对象班组编号": "CREW-SHX-01",
                "许可段": [SEG_MAIN, SEG_DRAIN],
                "签发时间": "2026-11-19 10:30:00",
                "签发单位": "专家评审与工程治理联办窗口",
                "签发人": "张地质",
                "状态": "有效",
                "采用说明": "本凭据确认 AD-618 工程办理实际采用 RV-372（V1）；不得替换为尚在审的 RV-373。",
                "使用记录": [],
            }
        },
        "starts": [],
    }

    case_512: dict[str, Any] = {
        "case_no": HIST_CASE,
        "project_code": "GC-YX-2026-0512",
        "project_name": "HP-25002映秀崩塌治理工程",
        "hazard_point": "HP-25002",
        "acceptance": {
            "受理号": HIST_CASE,
            "项目编号": "GC-YX-2026-0512",
            "项目名称": "HP-25002映秀崩塌治理工程",
            "关联隐患点": "HP-25002",
            "受理类型": "治理工程开工受理",
            "施工许可号": "XK-AD-512",
            "关联意见编号": RV2501,
            "意见版本": "V1",
            "关联凭据编号": CRED_512,
            "受理班组": "四川地质工程集团公司",
            "班组编号": "CREW-YX-01",
            "受理人": "马指挥",
            "受理日期": "2026-08-22",
            "受理状态": "已开工",
            "现场实际开工": True,
            "备注": "已确认采用的旧开工：原受理、凭据与开工实签均留存，可按原项目、原意见、时间回查。",
        },
        "opinions": {
            RV2501: {
                "意见编号": RV2501,
                "项目编号": "GC-YX-2026-0512",
                "版本": "V1",
                "工作台状态": "已采纳",
                "资格状态": "已确认",
                "资格代码": "QUALIFIED",
                "评审项目": "HP-25002映秀崩塌治理方案",
                "评审专家": "黄教授、周研究员、吴高工",
                "评审意见": "建议采用主动防护网+被动拦截系统",
                "风险等级": "极高",
                "处理建议": "先对HP-25002上部危岩体实施清除，再安装SNS防护网",
                "评审日期": "2026-08-05",
                "采纳日期": "2026-08-05",
                "记录人": "张地质",
                "备注说明": "历史已采纳意见，对应工程治理记录 engineering_treat id=1。",
                "segments": [
                    _segment(
                        SEG_YX, "映秀崩塌治理段（危岩体清除+主动防护网）", "主体施工段",
                        "有效", "QUALIFIED", "RV-2501 已确认采纳范围，2026-09-01 已实签开工。",
                    ),
                ],
            }
        },
        "credentials": {
            CRED_512: {
                "凭据编号": CRED_512,
                "凭据名称": "评审采用处置凭据",
                "凭据类型": "REVIEW_ADOPTION_CREDENTIAL",
                "受理号": HIST_CASE,
                "施工许可号": "XK-AD-512",
                "项目编号": "GC-YX-2026-0512",
                "意见编号": RV2501,
                "意见版本": "V1",
                "签发对象班组": "四川地质工程集团公司",
                "签发对象班组编号": "CREW-YX-01",
                "许可段": [SEG_YX],
                "签发时间": "2026-08-06 09:00:00",
                "签发单位": "专家评审与工程治理联办窗口",
                "签发人": "张地质",
                "状态": "已使用",
                "采用说明": "历史凭据：确认映秀崩塌治理实际采用 RV-2501。",
                "使用记录": [
                    {
                        "开工单号": "KG-AD512-01",
                        "段编号": SEG_YX,
                        "班组": "四川地质工程集团公司",
                        "实签时间": "2026-09-01 08:30:00",
                    }
                ],
            }
        },
        "starts": [
            {
                "开工单号": "KG-AD512-01",
                "受理号": HIST_CASE,
                "施工许可号": "XK-AD-512",
                "凭据编号": CRED_512,
                "意见编号": RV2501,
                "意见版本": "V1",
                "段编号": SEG_YX,
                "段名称": "映秀崩塌治理段（危岩体清除+主动防护网）",
                "段类别": "主体施工段",
                "班组": "四川地质工程集团公司",
                "班组编号": "CREW-YX-01",
                "实签时间": "2026-09-01 08:30:00",
                "开工日期": "2026-09-01",
                "签认人": "刘监理",
                "实签地点": "映秀镇张家坪村施工现场",
                "依据说明": "凭已确认采纳意见 RV-2501 与评审采用处置凭据 CZ-AD512-RV2501 办理实际开工。",
            }
        ],
    }

    docs = {"case:AD-618": case_618, "case:AD-512": case_512}
    events = [
        {"kind": "ACCEPTANCE_ISSUED", "ref": AD618, "created_at": "2026-11-20 09:00:00",
         "payload": {"受理号": AD618, "关联意见编号": RV372, "受理班组": ORIGINAL_CREW,
                     "受理状态": "待开工", "说明": "按 RV-372 已确认意见出具待开工受理号，现场未实际开工。"}},
        {"kind": "CREDENTIAL_ISSUED", "ref": AD618, "created_at": "2026-11-19 10:30:00",
         "payload": {"凭据编号": CRED_618, "意见编号": RV372, "受理号": AD618,
                      "许可段": [SEG_MAIN, SEG_DRAIN], "签发人": "张地质"}},
        {"kind": "ACCEPTANCE_ISSUED", "ref": HIST_CASE, "created_at": "2026-08-22 09:00:00",
         "payload": {"受理号": HIST_CASE, "关联意见编号": RV2501,
                     "受理班组": "四川地质工程集团公司", "受理状态": "已开工"}},
        {"kind": "CREDENTIAL_ISSUED", "ref": HIST_CASE, "created_at": "2026-08-06 09:00:00",
         "payload": {"凭据编号": CRED_512, "意见编号": RV2501, "受理号": HIST_CASE,
                      "许可段": [SEG_YX]}},
        {"kind": "START_CONFIRMED", "ref": HIST_CASE, "created_at": "2026-09-01 08:30:00",
         "payload": {"开工单号": "KG-AD512-01", "凭据编号": CRED_512, "意见编号": RV2501,
                      "段编号": SEG_YX, "班组": "四川地质工程集团公司", "签认人": "刘监理"}},
    ]
    return docs, events


class AdoptionService:
    """意见采用请求的统一办理器：判定、落账、回查、结果说明都在这里收拢。"""

    def __init__(self) -> None:
        self.ledger = AdoptionLedger(store.path)
        self.bootstrap()

    # ── 夹具与重置 ────────────────────────────────────────────────────
    def bootstrap(self) -> None:
        if not self.ledger.all_docs():
            docs, events = build_fixture()
            self.ledger.reset_docs(docs)
            for event in events:
                self.ledger.add_event(
                    event["kind"], event["payload"], ref=event["ref"],
                    created_at=event["created_at"],
                )

    def reset_fixture(self) -> dict[str, Any]:
        docs, events = build_fixture()
        self.ledger.reset_docs(docs)
        for event in events:
            self.ledger.add_event(
                event["kind"], event["payload"], ref=event["ref"],
                created_at=event["created_at"],
            )
        return Verdict(True, "FIXTURE_RESET", "评审采用场景已恢复为初始夹具状态（AD-618 待开工、两段均有效）。").to_dict()

    # ── 定位档案 ──────────────────────────────────────────────────────
    def _all_cases(self) -> list[dict[str, Any]]:
        return [doc for key, doc in self.ledger.all_docs().items() if key.startswith("case:")]

    def _find_case_by_ref(self, ref: str) -> dict[str, Any] | None:
        ref = (ref or "").strip()
        if not ref:
            return None
        for case in self._all_cases():
            if case["case_no"] == ref or case["acceptance"].get("受理号") == ref:
                return case
            if ref in case.get("opinions", {}):
                return case
            if ref == case.get("project_code") or ref == case.get("project_name") or ref == case.get("hazard_point"):
                return case
        return None

    def _find_case(self, *, acceptance_no: str | None = None, project_code: str | None = None,
                   opinion_code: str | None = None) -> dict[str, Any] | None:
        if acceptance_no:
            return self._find_case_by_ref(acceptance_no)
        if opinion_code:
            return self._find_case_by_ref(opinion_code)
        if project_code:
            return self._find_case_by_ref(project_code)
        return None

    @staticmethod
    def _find_opinion(case: dict[str, Any], code: str | None) -> tuple[str | None, dict[str, Any] | None]:
        opinions = case.get("opinions", {})
        if code and code in opinions:
            return code, opinions[code]
        if code:
            for ocode, opinion in opinions.items():
                if code.casefold() == ocode.casefold():
                    return ocode, opinion
        bound = case["acceptance"].get("关联意见编号")
        if bound in opinions:
            return bound, opinions[bound]
        return None, None

    @staticmethod
    def _find_segment(opinion: dict[str, Any], *, segment_code: str | None = None,
                      segment_name: str | None = None) -> dict[str, Any] | None:
        segments = opinion.get("segments", [])
        if segment_code:
            for seg in segments:
                if seg["段编号"] == segment_code or seg["段编号"].casefold() == segment_code.casefold():
                    return seg
        if segment_name:
            keyword = segment_name.strip()
            for seg in segments:
                if keyword in seg["段名称"] or keyword in seg.get("段类别", "") or seg["段名称"] in keyword:
                    return seg
            # 口语别名：排水段 / 主体段
            if "排水" in keyword:
                for seg in segments:
                    if seg.get("段类别") == "独立排水段" or "排水" in seg["段名称"]:
                        return seg
            if "主体" in keyword or "主施工段" in keyword:
                for seg in segments:
                    if seg.get("段类别") == "主体施工段":
                        return seg
        return None

    # ── 判定核心：意见资格（收拢口径） ───────────────────────────────
    def judge_opinion(self, opinion_code: str, opinion: dict[str, Any] | None = None,
                      case: dict[str, Any] | None = None) -> Verdict:
        if opinion is None:
            located = self._find_case_by_ref(opinion_code)
            if located is None:
                return Verdict(False, CODE_OPINION_NOT_FOUND, f"评审意见 {opinion_code} 不存在，无法进行采用资格判定。")
            code, opinion = self._find_opinion(located, opinion_code)
            case = located
            opinion_code = code or opinion_code
        qualified = opinion.get("资格代码") == "QUALIFIED" or opinion.get("资格状态") == "已确认"
        if qualified and opinion.get("工作台状态") == "已采纳":
            return Verdict(
                True, CODE_OPINION_QUALIFIED,
                f"评审意见 {opinion_code}（{opinion.get('版本', '')}）已采纳并确认具备采用资格，可作为工程申请与实际开工依据。",
                {"opinion_code": opinion_code, "opinion": opinion},
            )
        status = opinion.get("工作台状态") or opinion.get("资格状态") or "未知"
        alternative = ""
        if case is not None:
            others = [
                ocode for ocode, o in case.get("opinions", {}).items()
                if ocode != opinion_code and o.get("资格代码") != "QUALIFIED"
            ]
            if others:
                alternative = f"同一工程另有在审版本 {'、'.join(others)}；"
        return Verdict(
            False, CODE_OPINION_UNDER_REVIEW,
            f"评审意见 {opinion_code}（{opinion.get('版本', '')}）当前为「{status}」，"
            f"未取得已确认资格。工程申请只能使用已经确认有资格的评审意见，"
            f"{alternative}不能自动换成另一份在审意见，也不能凭其补授权办理开工。",
            {"opinion_code": opinion_code, "opinion": opinion},
        )

    # ── 工作台：按意见编号返回待开工受理号 ───────────────────────────
    def workbench(self, ref: str) -> dict[str, Any]:
        case = self._find_case_by_ref(ref)
        if case is None:
            return Verdict(
                False, CODE_CASE_NOT_FOUND,
                f"工作台未找到与「{ref}」关联的评审意见或受理号；请使用 RV-372 / AD-618 等已登记编号。",
                {"ref": ref},
            ).to_dict()
        acceptance = case["acceptance"]
        opinion_code = acceptance.get("关联意见编号")
        opinion = case["opinions"].get(opinion_code, {})
        snapshot = self.case_snapshot(case["case_no"], _case=case)
        started = bool(case.get("starts")) or acceptance.get("现场实际开工")
        if ref in case.get("opinions", {}) and ref != opinion_code:
            # 按在审版本号查工作台：仍返回其所属工程的正式受理，但明确该版本不可用
            target_code = ref
            target_opinion = case["opinions"][ref]
            judge = self.judge_opinion(ref, target_opinion, case)
            message = (
                f"工作台按 {ref} 定位到同一工程受理号 {acceptance['受理号']}；"
                f"但 {judge.message}"
            )
            return Verdict(
                judge.ok, judge.code, message,
                {"ref": ref, "case_no": case["case_no"], "acceptance": acceptance,
                 "opinion": target_opinion, "bound_opinion": opinion_code,
                 "segments": snapshot["segments"], "snapshot": snapshot},
            ).to_dict()
        message = (
            f"工程工作台按已确认意见 {opinion_code} 返回待开工受理号 {acceptance['受理号']}："
            f"受理状态「{acceptance['受理状态']}」，"
            f"现场{'已有实际开工实签' if started else '未实际开工'}。"
        )
        return Verdict(
            True, CODE_WORKBENCH_OK, message,
            {"ref": ref, "case_no": case["case_no"], "acceptance": acceptance,
             "opinion": opinion, "credential": case["credentials"].get(acceptance.get("关联凭据编号", "")),
             "segments": snapshot["segments"], "fact_conflicts": snapshot["fact_conflicts"],
             "remaining_scope": snapshot["remaining_scope"],
             "related_engineering": self._related_engineering(case)},
        ).to_dict()

    def _related_engineering(self, case: dict[str, Any]) -> list[dict[str, Any]]:
        codes = {case["case_no"], case.get("project_code", ""), case.get("hazard_point", "")}
        codes.update(case.get("opinions", {}).keys())
        rows = []
        for row in store.rows("engineering_treat"):
            links = {
                str(row.get("受理号", "")), str(row.get("项目编号", "")),
                str(row.get("关联意见编号", "")), str(row.get("关联隐患点", "")),
            }
            if codes & links:
                rows.append(row)
        return rows

    # ── 档案快照：冲突事实 + 后续可办范围 ─────────────────────────────
    def case_snapshot(self, case_no: str, *, _case: dict[str, Any] | None = None) -> dict[str, Any]:
        case = _case or self._find_case_by_ref(case_no)
        if case is None:
            return {"ok": False, "code": CODE_CASE_NOT_FOUND, "message": f"受理号 {case_no} 不存在。"}
        acceptance = case["acceptance"]
        bound_code = acceptance.get("关联意见编号")
        bound_opinion = case["opinions"].get(bound_code, {})

        holder_by_segment: dict[str, dict[str, Any]] = {}
        for start in case.get("starts", []):
            holder_by_segment.setdefault(start["段编号"], start)

        segments_view: list[dict[str, Any]] = []
        canonical_segments = bound_opinion.get("segments", [])
        for seg in canonical_segments:
            holder = holder_by_segment.get(seg["段编号"])
            revoked = seg.get("资格代码") == "REVOKED"
            segments_view.append({
                **seg,
                "当前开工班组": holder["班组"] if holder else None,
                "开工单号": holder["开工单号"] if holder else None,
                "实签时间": holder["实签时间"] if holder else None,
                "已实签": bool(holder),
                "可开工": bool(seg.get("资格代码") == "QUALIFIED" and not holder),
            })

        fact_conflicts = self._build_conflicts(case, segments_view, holder_by_segment)
        remaining = self._build_remaining_scope(case, segments_view)

        return {
            "ok": True,
            "code": "CASE_SNAPSHOT",
            "case_no": case["case_no"],
            "project_code": case.get("project_code"),
            "project_name": case.get("project_name"),
            "acceptance": acceptance,
            "opinions": case.get("opinions", {}),
            "credentials": case.get("credentials", {}),
            "starts": case.get("starts", []),
            "segments": segments_view,
            "fact_conflicts": fact_conflicts,
            "remaining_scope": remaining,
            "events": self.ledger.list_events(case["case_no"]),
        }

    def conflict_view(self, case_no: str) -> dict[str, Any]:
        snap = self.case_snapshot(case_no)
        if not snap.get("ok", True):
            return snap
        return Verdict(
            True, "CONFLICT_VIEW_OK",
            f"从原受理 {case_no} 可查事实冲突 {len(snap['fact_conflicts'])} 项、"
            f"后续可开工段 {len(snap['remaining_scope']['startable_segments'])} 个。",
            {"case_no": case_no, "fact_conflicts": snap["fact_conflicts"],
             "remaining_scope": snap["remaining_scope"], "segments": snap["segments"]},
        ).to_dict()

    def _build_conflicts(self, case: dict[str, Any], segments_view: list[dict[str, Any]],
                        holder_by_segment: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        conflicts: list[dict[str, Any]] = []
        acceptance_crew = case["acceptance"].get("受理班组")
        for seg in segments_view:
            code = seg["段编号"]
            if seg.get("资格代码") == "REVOKED":
                revoke = seg.get("撤销记录") or {}
                holder = holder_by_segment.get(code)
                if holder:
                    conflicts.append({
                        "type": "REVOKE_AFTER_START",
                        "severity": "事实冲突",
                        "segment_code": code, "segment_name": seg["段名称"],
                        "fact": f"该段已于 {holder['实签时间']} 由「{holder['班组']}」实签开工（{holder['开工单号']}），"
                                f"评审席后于 {revoke.get('撤销时间')} 撤去该段评审资格。",
                        "impact": "已形成的开工实签作为历史事实保留可查；撤销后不得再新增该段授权或重复开工。",
                        "撤销记录": revoke, "开工实签": holder,
                    })
                else:
                    conflicts.append({
                        "type": "SEGMENT_REVOKED_PENDING",
                        "severity": "资格冲突",
                        "segment_code": code, "segment_name": seg["段名称"],
                        "fact": f"评审席已撤去 {seg['段名称']}（{code}）：{revoke.get('原因', seg.get('资格说明'))}；"
                                f"原受理 {case['case_no']} 仍按 {case['acceptance'].get('关联意见编号')} 的原范围登记。",
                        "impact": "该段资格终止，任何班组均不能凭原受理或原凭据办理该段实际开工。",
                        "撤销记录": revoke,
                    })
            holder = holder_by_segment.get(code)
            if holder and holder.get("班组") != acceptance_crew:
                conflicts.append({
                    "type": "PERMIT_CONTENTION_RESOLVED",
                    "severity": "许可争用",
                    "segment_code": code, "segment_name": seg["段名称"],
                    "fact": f"原受理 {case['case_no']} 登记班组为「{acceptance_crew}」（实际开工前等待，无实签）；"
                            f"「{holder['班组']}」于 {holder['实签时间']} 先完成该段开工实签（{holder['开工单号']}）。",
                    "rule": "没有撤销资格的一个排水段只能有一个实际开工班组；同一施工许可下以先完成开工实签者取得该段。",
                    "resolution": f"排水段（{code}）由「{holder['班组']}」取得实际开工权。",
                    "acceptance_crew": acceptance_crew,
                    "actual_crew": holder["班组"], "start": holder,
                })
        # 在审版本被拒事件也是冲突事实的一部分
        for event in self.ledger.list_events(case["case_no"]):
            if event.get("kind") == "START_REQUEST_REJECTED":
                payload = event.get("payload", {})
                if payload.get("code") == CODE_OPINION_UNDER_REVIEW:
                    conflicts.append({
                        "type": "UNDER_REVIEW_OPINION_REJECTED",
                        "severity": "授权冲突",
                        "opinion_code": payload.get("opinion_code"),
                        "fact": f"有申请试图凭尚在审的 {payload.get('opinion_code')} 办理开工/补授权，已被判定拒绝。",
                        "impact": "在审意见不产生资格，系统不会自动替换已确认的 RV-372。",
                        "event_id": event.get("id"), "created_at": event.get("created_at"),
                    })
        return conflicts

    def _build_remaining_scope(self, case: dict[str, Any], segments_view: list[dict[str, Any]]) -> dict[str, Any]:
        startable = [
            {"段编号": s["段编号"], "段名称": s["段名称"], "段类别": s.get("段类别")}
            for s in segments_view if s.get("可开工")
        ]
        blocked = [
            {"段编号": s["段编号"], "段名称": s["段名称"],
             "原因": ("已撤销评审资格：" + (s.get("撤销记录") or {}).get("原因", s.get("资格说明", ""))
                      if s.get("资格代码") == "REVOKED"
                      else f"已由「{s.get('当前开工班组')}」实签（{s.get('开工单号')}），不可重复开工")}
            for s in segments_view if not s.get("可开工")
        ]
        actions = [
            "查询原受理 " + case["case_no"] + "、评审采用处置凭据与开工实签",
            "按原项目、原意见编号与时间回查已确认采用的旧开工依据",
            "对已实签段落在既有工程治理动作中登记进度、竣工与验收",
        ]
        if startable:
            actions.insert(0, "可凭有效处置凭据对仍具资格且未实签的段提出开工请求")
        message = (
            f"AD-{case['case_no'].split('-')[-1]} 后续可办范围："
            + ("；".join(f"{s['段名称']}仍具资格且未开工，可办理" for s in startable) or "当前无新增可开工段")
            + "；"
            + ("；".join(f"{b['段名称']}不可办（{b['原因']}）" for b in blocked) or "无受限段")
            + "。原受理与全部实签、撤销记录均可回查。"
        )
        return {"startable_segments": startable, "blocked_segments": blocked,
                "available_actions": actions, "message": message}

    # ── 评审席撤段 ────────────────────────────────────────────────────
    def revoke_segment(self, opinion_code: str | None, segment_code: str | None = None,
                       segment_name: str | None = None, reason: str | None = None,
                       operator: str = "评审席", revoke_time: str | None = None) -> Verdict:
        case = self._find_case(opinion_code=opinion_code)
        if case is None:
            return Verdict(False, CODE_CASE_NOT_FOUND,
                           f"找不到意见 {opinion_code} 所属工程受理档案，无法撤段。")
        ocode, opinion = self._find_opinion(case, opinion_code)
        if opinion is None:
            return Verdict(False, CODE_OPINION_NOT_FOUND, f"意见 {opinion_code} 不存在。")
        seg = self._find_segment(opinion, segment_code=segment_code, segment_name=segment_name)
        if seg is None:
            return Verdict(False, CODE_SEGMENT_NOT_FOUND,
                           f"意见 {ocode} 下找不到施工段（code={segment_code}，name={segment_name}）。")
        ts = revoke_time or now_text()
        reason_text = (reason or "").strip() or "评审席复核决定撤去该施工段，该段评审资格终止，不得据此办理开工。"

        with self.ledger.transact_case(case["case_no"]) as tx:
            live_case = tx.case  # type: ignore[assignment]
            live_opinion = live_case["opinions"][ocode]
            live_seg = self._find_segment(live_opinion, segment_code=seg["段编号"])
            assert live_seg is not None
            if live_seg.get("资格代码") == "REVOKED":
                revoke = live_seg.get("撤销记录") or {}
                verdict = Verdict(
                    True, CODE_SEGMENT_ALREADY_REVOKED,
                    f"{live_seg['段名称']}（{live_seg['段编号']}）已于 {revoke.get('撤销时间')} 被评审席撤去"
                    f"（原因：{revoke.get('原因')}），无需重复撤销；该段仍不可办理。",
                    {"case_no": live_case["case_no"], "opinion_code": ocode, "segment": live_seg,
                     "snapshot": self.case_snapshot(live_case["case_no"], _case=live_case)},
                )
            else:
                live_seg["资格"] = "已撤销"
                live_seg["资格代码"] = "REVOKED"
                live_seg["资格说明"] = "评审席已撤去该施工段，资格终止。"
                live_seg["撤销记录"] = {"撤销时间": ts, "操作人": operator, "原因": reason_text}
                tx.add_event("SEGMENT_REVOKED", {
                    "opinion_code": ocode, "segment_code": live_seg["段编号"],
                    "segment_name": live_seg["段名称"], "operator": operator,
                    "reason": reason_text, "revoke_time": ts,
                }, created_at=ts)
                other_qualified = [
                    s["段名称"] for s in live_opinion.get("segments", [])
                    if s["段编号"] != live_seg["段编号"] and s.get("资格代码") == "QUALIFIED"
                ]
                verdict = Verdict(
                    True, CODE_REVOKE_OK,
                    f"评审席已撤去意见 {ocode} 下的{live_seg['段名称']}（{live_seg['段编号']}）：{reason_text}"
                    f"该段自 {ts} 起不再具备开工资格，无法办理开工；"
                    + (f"同意见下{'、'.join(other_qualified)}资格保持有效、不受影响。"
                       if other_qualified else "同意见下已无其他有效段。"),
                    {"case_no": live_case["case_no"], "opinion_code": ocode, "segment": live_seg,
                     "unaffected_segments": other_qualified,
                     "snapshot": self.case_snapshot(live_case["case_no"], _case=live_case)},
                )
        self._sync_review_row(ocode, case["case_no"])
        return verdict

    def _sync_review_row(self, opinion_code: str, case_no: str) -> None:
        """把段资格摘要回写到专家评审列表行的扩展键（不进 LIST_FIELDS/CSV 列）。"""
        case = self._find_case_by_ref(case_no)
        if case is None:
            return
        opinion = case.get("opinions", {}).get(opinion_code)
        if opinion is None:
            return
        with store.edit("expert_review"):
            for row in store.rows("expert_review"):
                if row.get("意见编号") == opinion_code:
                    row["段资格"] = [
                        {"段编号": s["段编号"], "段名称": s["段名称"], "资格": s["资格"],
                         "资格代码": s["资格代码"], "撤销记录": s.get("撤销记录")}
                        for s in opinion.get("segments", [])
                    ]
                    row["关联受理号"] = case_no

    # ── 意见采用请求 → 凭据办理实际开工（核心请求处理） ───────────────
    def start_request(self, req: dict[str, Any]) -> Verdict:
        acceptance_no = (req.get("acceptance_no") or "").strip() or None
        project_code = (req.get("project_code") or "").strip() or None
        opinion_code = (req.get("opinion_code") or "").strip() or None
        segment_code = (req.get("segment_code") or "").strip() or None
        segment_name = (req.get("segment_name") or "").strip() or None
        crew_name = (req.get("crew_name") or "").strip()
        crew_code = (req.get("crew_code") or "").strip() or None
        credential_no = (req.get("credential_no") or "").strip() or None
        signer = (req.get("signer") or "").strip() or None
        request_time = (req.get("request_time") or "").strip() or None
        remark = (req.get("remark") or "").strip() or None

        # 仅给处置凭据时，由凭据本身定位受理与实际采用的意见版本
        if not (acceptance_no or project_code or opinion_code) and credential_no:
            for known_case in self._all_cases():
                cred = known_case.get("credentials", {}).get(credential_no)
                if cred is not None:
                    acceptance_no = cred.get("受理号")
                    opinion_code = cred.get("意见编号")
                    project_code = cred.get("项目编号")
                    break

        case = self._find_case(acceptance_no=acceptance_no, project_code=project_code,
                               opinion_code=opinion_code)
        if case is None:
            return Verdict(False, CODE_CASE_NOT_FOUND,
                           f"采用请求无法定位工程受理档案（受理={acceptance_no}，项目={project_code}，意见={opinion_code}）。")
        case_no = case["case_no"]

        if not crew_name:
            return Verdict(False, CODE_CREW_REQUIRED,
                           "开工请求必须指明实际开工班组（crew_name）；一个施工段的实际开工班组以开工实签为准。",
                           {"case_no": case_no})

        # 受理未显式给意见时，使用原受理绑定的已确认意见；显式给了（如 RV-373）则走资格判定。
        ocode, opinion = self._find_opinion(case, opinion_code)
        if opinion is None:
            return Verdict(False, CODE_OPINION_NOT_FOUND,
                           f"受理 {case_no} 关联工程下找不到意见 {opinion_code}。", {"case_no": case_no})

        # 1) 意见资格判定：在审版本一律拒绝，且不自动替换
        opinion_verdict = self.judge_opinion(ocode, opinion, case)
        if not opinion_verdict.ok:
            self._log_rejection(case_no, "START_REQUEST_REJECTED", {
                "code": opinion_verdict.code, "opinion_code": ocode,
                "crew_name": crew_name, "segment_code": segment_code,
                "segment_name": segment_name, "message": opinion_verdict.message,
                "request": {k: v for k, v in req.items() if v},
            })
            return Verdict(False, opinion_verdict.code, opinion_verdict.message,
                           {"case_no": case_no, "opinion_code": ocode})

        # 2) 段定位与段资格
        seg = self._find_segment(opinion, segment_code=segment_code, segment_name=segment_name)
        if seg is None:
            return Verdict(False, CODE_SEGMENT_NOT_FOUND,
                           f"意见 {ocode} 下找不到请求的施工段（code={segment_code}，name={segment_name}）。",
                           {"case_no": case_no, "opinion_code": ocode})
        if seg.get("资格代码") == "REVOKED":
            revoke = seg.get("撤销记录") or {}
            msg = (f"施工段「{seg['段名称']}」（{seg['段编号']}）已被评审席撤去："
                   f"{revoke.get('原因', seg.get('资格说明', ''))}（撤销时间 {revoke.get('撤销时间')}，"
                   f"操作人 {revoke.get('操作人', '评审席')}）。该段资格已终止，无法办理开工。")
            self._log_rejection(case_no, "START_REQUEST_REJECTED", {
                "code": CODE_SEGMENT_REVOKED, "opinion_code": ocode,
                "segment_code": seg["段编号"], "crew_name": crew_name, "message": msg})
            return Verdict(False, CODE_SEGMENT_REVOKED, msg,
                           {"case_no": case_no, "opinion_code": ocode, "segment": seg})
        if seg.get("资格代码") != "QUALIFIED":
            msg = f"施工段「{seg['段名称']}」在意见 {ocode} 下尚未取得有效资格（{seg.get('资格状态', seg.get('资格'))}），不能办理开工。"
            return Verdict(False, CODE_SEGMENT_UNDER_REVIEW, msg, {"case_no": case_no, "segment": seg})

        # 3) 处置凭据核验：工程治理凭凭据确认实际用到的意见
        cred = None
        if credential_no:
            cred = case.get("credentials", {}).get(credential_no)
            if cred is None:
                return Verdict(False, CODE_CREDENTIAL_NOT_FOUND,
                               f"评审采用处置凭据 {credential_no} 不存在；实际开工必须使用联办窗口签发的有效凭据。",
                               {"case_no": case_no})
        else:
            bound_cred_no = case["acceptance"].get("关联凭据编号")
            cred = case.get("credentials", {}).get(bound_cred_no or "")
            credential_no = bound_cred_no
            if cred is None:
                return Verdict(False, CODE_CREDENTIAL_REQUIRED,
                               f"受理 {case_no} 没有关联的评审采用处置凭据；工程治理须凭处置凭据确认实际采用的意见后才能办理实际开工。",
                               {"case_no": case_no})
        if cred.get("状态") not in ("有效", "已使用"):
            return Verdict(False, CODE_CREDENTIAL_REQUIRED,
                           f"处置凭据 {credential_no} 状态为「{cred.get('状态')}」，不能用于办理开工。")
        if cred.get("意见编号") != ocode:
            msg = (f"处置凭据 {credential_no} 确认实际采用的意见是 {cred.get('意见编号')}"
                   f"（{cred.get('意见版本')}），与开工请求引用的 {ocode} 不一致；"
                   f"只能按凭据确认的意见办理，不能凭另一份（含在审 RV-373）补授权。")
            self._log_rejection(case_no, "START_REQUEST_REJECTED", {
                "code": CODE_CREDENTIAL_OPINION_MISMATCH, "credential_no": credential_no,
                "credential_opinion": cred.get("意见编号"), "request_opinion": ocode,
                "crew_name": crew_name, "message": msg})
            return Verdict(False, CODE_CREDENTIAL_OPINION_MISMATCH, msg, {"case_no": case_no})
        if seg["段编号"] not in cred.get("许可段", []):
            return Verdict(False, CODE_CREDENTIAL_SCOPE_EXCLUDED,
                           f"处置凭据 {credential_no} 的许可段为 {'、'.join(cred.get('许可段', []))}，"
                           f"不包含 {seg['段名称']}（{seg['段编号']}）。", {"case_no": case_no})

        # 4) 排他规则：同一未撤销资格段只能有一个实际开工班组（实签在先）
        existing = next((s for s in case.get("starts", []) if s["段编号"] == seg["段编号"]), None)
        if existing is not None:
            if existing.get("班组") == crew_name:
                return Verdict(True, CODE_START_ALREADY_RECORDED,
                               f"「{crew_name}」已凭 {existing['凭据编号']} 于 {existing['实签时间']} 完成"
                               f"「{seg['段名称']}」开工实签（{existing['开工单号']}），请求按既有实签回读。",
                               {"case_no": case_no, "start": existing, "segment": seg})
            msg = (f"施工段「{seg['段名称']}」已有实际开工班组「{existing['班组']}」："
                   f"其于 {existing['实签时间']} 凭处置凭据 {existing['凭据编号']}（意见 {existing['意见编号']}）"
                   f"完成开工实签（开工单号 {existing['开工单号']}）。"
                   f"没有撤销资格的一个排水段只能有一个实际开工班组，"
                   f"不能再为「{crew_name}」重复授权或凭尚在审意见补授权。")
            self._log_rejection(case_no, "START_REQUEST_REJECTED", {
                "code": CODE_SEGMENT_ALREADY_STARTED, "segment_code": seg["段编号"],
                "holder": existing["班组"], "request_crew": crew_name, "message": msg})
            return Verdict(False, CODE_SEGMENT_ALREADY_STARTED, msg,
                           {"case_no": case_no, "segment": seg, "existing_start": existing})

        # 5) 判定通过：原子落账开工实签 + 凭据使用记录 + 事件。
        #    事务内基于加锁后的最新档案二次判定段资格与排他性，
        #    使“撤段与确认开工同时操作”按提交顺序得到一致结果。
        signed_at = request_time or now_text()
        case_code = case_no.replace("-", "")
        start_no = f"KG-{case_code}-{len(case.get('starts', [])) + 1:02d}"
        start_record = {
            "开工单号": start_no,
            "受理号": case_no,
            "施工许可号": case["acceptance"].get("施工许可号", ""),
            "凭据编号": credential_no,
            "意见编号": ocode,
            "意见版本": opinion.get("版本", ""),
            "段编号": seg["段编号"],
            "段名称": seg["段名称"],
            "段类别": seg.get("段类别", ""),
            "班组": crew_name,
            "班组编号": crew_code or f"CREW-{len(case.get('starts', [])) + 1:02d}",
            "实签时间": signed_at,
            "开工日期": signed_at[:10],
            "签认人": signer or "工程治理开工核验窗口",
            "实签地点": case.get("project_name", ""),
            "依据说明": f"凭已确认采纳意见 {ocode} 与评审采用处置凭据 {credential_no} 办理实际开工。",
            "请求备注": remark,
        }
        with self.ledger.transact_case(case_no) as tx:
            live = tx.case  # type: ignore[assignment]
            live_opinion = live.get("opinions", {}).get(ocode) or opinion
            live_seg = self._find_segment(live_opinion, segment_code=seg["段编号"]) or seg
            if live_seg.get("资格代码") == "REVOKED":
                revoke = live_seg.get("撤销记录") or {}
                msg = (f"并发判定：施工段「{live_seg['段名称']}」（{live_seg['段编号']}）"
                       f"已被评审席撤去（{revoke.get('原因', '资格终止')}，"
                       f"撤销时间 {revoke.get('撤销时间')}），本次开工请求不予办理。")
                tx.add_event("START_REQUEST_REJECTED", {
                    "code": CODE_SEGMENT_REVOKED, "opinion_code": ocode,
                    "segment_code": live_seg["段编号"], "crew_name": crew_name, "message": msg,
                })
                return Verdict(False, CODE_SEGMENT_REVOKED, msg,
                               {"case_no": case_no, "segment": live_seg})
            # 事务内二次确认排他（并发请求由 BEGIN IMMEDIATE 串行化）
            if any(s["段编号"] == seg["段编号"] for s in live.get("starts", [])):
                holder = next(s for s in live["starts"] if s["段编号"] == seg["段编号"])
                msg = (f"并发判定：{seg['段名称']} 已由「{holder['班组']}」"
                       f"实签（{holder['开工单号']}），本次请求不予办理。")
                tx.add_event("START_REQUEST_REJECTED", {
                    "code": CODE_SEGMENT_ALREADY_STARTED, "segment_code": seg["段编号"],
                    "holder": holder["班组"], "request_crew": crew_name, "message": msg})
                return Verdict(False, CODE_SEGMENT_ALREADY_STARTED, msg,
                               {"case_no": case_no, "existing_start": holder})
            live.setdefault("starts", []).append(start_record)
            live_cred = live["credentials"][credential_no]
            live_cred.setdefault("使用记录", []).append({
                "开工单号": start_no, "段编号": seg["段编号"],
                "班组": crew_name, "实签时间": signed_at,
            })
            tx.add_event("START_CONFIRMED", {
                "开工单号": start_no, "凭据编号": credential_no, "意见编号": ocode,
                "段编号": seg["段编号"], "段名称": seg["段名称"], "班组": crew_name,
                "签认人": start_record["签认人"], "实签时间": signed_at,
                "受理号": case_no,
            }, created_at=signed_at)
            snapshot = self.case_snapshot(case_no, _case=live)

        engineering_row = self._sync_start_engineering(case, start_record)
        message = (
            f"已凭评审采用处置凭据 {credential_no} 确认实际采用意见 {ocode}（{opinion.get('版本', '')}），"
            f"为「{crew_name}」办理{seg['段名称']}（{seg['段编号']}）实际开工；"
            f"开工实签 {start_no}（{signed_at}）。该段实际开工班组唯一确定为「{crew_name}」。"
        )
        return Verdict(True, CODE_START_OK, message, {
            "case_no": case_no, "start": start_record, "segment": seg,
            "credential": cred, "engineering_row_id": engineering_row.get("id") if engineering_row else None,
            "snapshot": snapshot,
        })

    def _log_rejection(self, case_no: str, kind: str, payload: dict[str, Any]) -> None:
        try:
            with self.ledger.transact_case(case_no) as tx:
                tx.add_event(kind, payload)
        except KeyError:
            self.ledger.add_event(kind, payload, ref=case_no)

    def _sync_start_engineering(self, case: dict[str, Any], start: dict[str, Any]) -> dict[str, Any] | None:
        """把段级开工同步为工程治理列表记录（沿用原 LIST_FIELDS 列，不改 CSV 口径）。"""
        with store.edit("engineering_treat"):
            rows = store.rows("engineering_treat")
            existing = next((r for r in rows if r.get("开工单号") == start["开工单号"]), None)
            if existing is not None:
                return existing
            rid = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            row = {
                "id": rid,
                "status": "施工中",
                "pending": True,
                "abnormal": False,
                "关联隐患点": case.get("hazard_point", ""),
                "工程类型": start["段名称"],
                "承建单位": start["班组"],
                "工程进度": "0%",
                "投资金额": 0.0,
                "监理单位": "四川省地质环境监测总站",
                "开工日期": start["开工日期"],
                "备注说明": (f"凭评审采用处置凭据 {start['凭据编号']}（采用意见 {start['意见编号']}）"
                          f"办理{start['段名称']}实际开工；开工实签 {start['开工单号']}；关联受理 {start['受理号']}。"),
                # 关联扩展键（不进入 LIST_FIELDS / CSV 表头）
                "受理号": start["受理号"],
                "项目编号": case.get("project_code", ""),
                "关联意见编号": start["意见编号"],
                "凭据编号": start["凭据编号"],
                "段编号": start["段编号"],
                "段名称": start["段名称"],
                "开工单号": start["开工单号"],
                "开工班组": start["班组"],
                "实签时间": start["实签时间"],
            }
            rows.append(row)
            # 原受理工程行回写关联开工单
            for r in rows:
                if r.get("受理号") == start["受理号"] and r.get("id") != rid:
                    links = r.setdefault("关联开工单", [])
                    if start["开工单号"] not in links:
                        links.append(start["开工单号"])
            return row

    # ── 段清单（谁获得了排水段） ─────────────────────────────────────
    def list_segments(self, *, case_no: str | None = None, opinion_code: str | None = None) -> dict[str, Any]:
        cases = self._all_cases()
        if case_no:
            cases = [c for c in cases if c["case_no"] == case_no or c["acceptance"].get("受理号") == case_no]
        if opinion_code:
            cases = [c for c in cases if opinion_code in c.get("opinions", {})]
        result = []
        for case in cases:
            snap = self.case_snapshot(case["case_no"], _case=case)
            for seg in snap["segments"]:
                result.append({
                    "case_no": case["case_no"],
                    "project_name": case.get("project_name"),
                    "opinion_code": case["acceptance"].get("关联意见编号"),
                    **seg,
                })
        return Verdict(True, "SEGMENT_LIST_OK",
                       f"共返回 {len(result)} 个施工段资格与实际开工归属。",
                       {"segments": result, "total": len(result)}).to_dict()

    # ── 回查：原项目、原意见、时间 ────────────────────────────────────
    def trace_starts(self, *, project: str | None = None, opinion: str | None = None,
                     date: str | None = None, case_no: str | None = None,
                     crew: str | None = None) -> dict[str, Any]:
        project = (project or "").strip() or None
        opinion = (opinion or "").strip() or None
        date = (date or "").strip() or None
        case_no = (case_no or "").strip() or None
        crew = (crew or "").strip() or None

        matches: list[dict[str, Any]] = []
        for case in self._all_cases():
            acc = case["acceptance"]
            hay_project = " ".join(str(x) for x in [
                case.get("project_code"), case.get("project_name"), case.get("hazard_point"),
                acc.get("项目编号"), acc.get("项目名称"), acc.get("关联隐患点"),
            ])
            for start in case.get("starts", []):
                if case_no and case["case_no"] != case_no and start.get("受理号") != case_no:
                    continue
                if project and project not in hay_project and project not in str(start.get("实签地点", "")):
                    continue
                if opinion and start.get("意见编号", "").casefold() != opinion.casefold() \
                        and opinion not in acc.get("关联意见编号", ""):
                    continue
                if date and not str(start.get("实签时间", "")).startswith(date) \
                        and not str(start.get("开工日期", "")).startswith(date):
                    continue
                if crew and crew not in start.get("班组", ""):
                    continue
                opinion_doc = case["opinions"].get(start["意见编号"], {})
                cred = case.get("credentials", {}).get(start.get("凭据编号", ""), {})
                engineering_row = next(
                    (r for r in store.rows("engineering_treat")
                     if r.get("开工单号") == start["开工单号"]
                     or (r.get("开工日期") == start.get("开工日期")
                         and r.get("承建单位") == start.get("班组")
                         and r.get("关联隐患点") == case.get("hazard_point"))),
                    None,
                )
                matches.append({
                    "case_no": case["case_no"],
                    "原受理": acc,
                    "原意见": {"意见编号": start["意见编号"], "版本": start.get("意见版本"),
                            "工作台状态": opinion_doc.get("工作台状态"),
                            "资格状态": opinion_doc.get("资格状态"),
                            "评审项目": opinion_doc.get("评审项目"),
                            "评审日期": opinion_doc.get("评审日期")},
                    "处置凭据": cred,
                    "开工实签": start,
                    "工程列表记录": engineering_row,
                    "依据说明": (
                        f"旧开工原依据：{acc.get('受理号')} 原受理（{acc.get('受理日期')}，"
                        f"班组「{acc.get('受理班组')}」）→ 已确认采纳意见 {start['意见编号']}"
                        f"（{opinion_doc.get('评审日期', '')} 评审）→ 评审采用处置凭据 {start['凭据编号']}"
                        f" → 开工实签 {start['开工单号']}（{start['实签时间']}，"
                        f"「{start['班组']}」，签认 {start.get('签认人')}）"
                        + (f" → 工程治理记录 engineering_treat-{engineering_row['id']}" if engineering_row else "")
                        + "。"
                    ),
                })
        if not matches:
            return Verdict(False, "TRACE_EMPTY",
                           "未按原项目/原意见/时间查到已确认采用的旧开工记录；请放宽或核对编号与日期。",
                           {"filters": {"project": project, "opinion": opinion, "date": date,
                                        "case_no": case_no, "crew": crew}, "items": []}).to_dict()
        return Verdict(True, "TRACE_OK",
                       f"按原项目、原意见与时间回查到 {len(matches)} 条已确认采用的开工依据，原受理与开工实签均可查。",
                       {"filters": {"project": project, "opinion": opinion, "date": date,
                                   "case_no": case_no, "crew": crew},
                        "total": len(matches), "items": matches}).to_dict()

    def events(self, case_no: str) -> list[dict[str, Any]]:
        return self.ledger.list_events(case_no)


# 单例：路由与两个领域服务共用同一判定器，保证口径收拢。
adoption_service = AdoptionService()
