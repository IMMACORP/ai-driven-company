"""Node `profiler` — hồ sơ SME + fit_score (M3.4).

[02-agent-responsibility], [03 § Profiler]. Nguồn:
- `profile_seed` (from_profile_seed, MVP) → dùng trực tiếp.
- Lead thật → tín hiệu 課題/予算/導入時期/業種 ưu tiên từ FILE (cột Excel); thiếu mới
  enrich gBizINFO (số/tên), thiếu nữa mới suy luận 業種 từ tên công ty →
  rubric subscores (6 trục) → fit_score; LLM refine (Sonnet) khi có AWS creds.

route_after_profiler: fit≥60→keigo, 40–59→nurture, <40→archive.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from app.core.config import settings
from app.graph.state import GraphState, make_event, now_iso
from app.llm.prompt_repo import get_prompt_or_fallback
from app.tools.internal.rag import pick_case_study
from app.tools.mcp_client import call_mcp_tool

logger = logging.getLogger("ai_revenue.profiler")

_PROFILER_SYSTEM_FALLBACK = """あなたはバイナリテックジャパン合同会社の「Profiler Agent」です。日本の中小企業(SME)リードを評価し、fit_score(0–100)と最適な事例(CS-001〜004)を判定します。

【入力】JSON: discovery(リード情報), registry(gBizINFO登記 — 業種/従業員数/資本金を自動補完), heuristic_subscores(下記ルーブリックで機械計算済みの基準値), candidate_cs(候補事例)。

【採点ルーブリック】次の6軸をそれぞれ 0.00–1.00 で採点し、fit_score = round(100 × 6軸の平均)。
1. pain_match(課題の具体度): pain_points の件数と具体性。0件=0.4 / 1件=0.6 / 2件=0.8 / 3件以上=1.0。抽象的・曖昧な課題は1段下げる。
2. budget_signal(予算シグナル): 明示の予算額(万円・費用)=0.9 / 予算に言及=0.8 / 登記資本金が相応(registry.capital_yen)=0.7 / シグナルなし=0.5。
3. timing(導入時期): 「今期・来期・期限・早急・至急」等の明確な時期=0.8–0.9 / 曖昧または不明=0.5。
4. legacy_fit(レガシー適合): FAX・Excel手入力・紙・伝票・オンプレ等の兆候あり=1.0 / 兆候なしでも業種が定型業務系(製造・金属・物流・卸・印刷等)=0.8 / いずれもなし=0.4。
5. reachability(到達性): contact_channel が email=1.0 / form=0.5 / なし=0.3。
6. firmographic(企業規模ICP): registry.employee_count_est で判定。従業員 20–500=1.0(SME自動化のスイートスポット) / 10–19 か 501–1000=0.7 / それ未満・超過=0.4 / 不明=0.5。

【判定原則】
- heuristic_subscores を基準値とし、discovery/registry に明確な根拠がある場合のみ各軸を上記バンド内で微調整する。根拠なく大きく動かさない。
- registry に業種/従業員数/資本金があれば legacy_fit・firmographic・budget_signal に必ず反映し、リード毎に差をつける。
- 情報が無い軸は基準値(多くは0.5、legacy_fitは0.4)を維持。捏造・憶測での加点は禁止。
- fit_score は必ず「6軸平均 × 100 の四捨五入」と整合させること。

【事例選定 recommended_case_study_id】
- CS-001 シンプルERP構築: 基幹業務が分散・ERP未整備。
- CS-002 売上予測AI: 需要予測・売上予測・データ活用の課題。
- CS-003 老舗中小企業の業務自動化: FAX/Excel/紙など定型業務の自動化(最も多い)。
- CS-004 Logistics Agent: 物流・配送・在庫・受発注の課題。
candidate_cs を参考に、discovery の課題に最も一致する1つを選ぶ。

【出力】JSON のみ。キーは fit_score(integer 0–100), recommended_case_study_id(CS-001〜004), profile_rationale(日本語で各軸の主要根拠を1〜2文) の3つだけ。"""

# Phân loại nhiệt độ lead theo fit_score (Profiler là nơi fit chốt lại → chốt luôn
# lead_temperature). hot ≥80 · warm 60–79 · cold <60. Dùng cho badge chi tiết,
# nhóm cold/warm/hot ở màn companies, và KPI Dashboard (đếm hot).
HOT_FIT_THRESHOLD = 80
WARM_FIT_THRESHOLD = 60


def classify_temperature(fit_score: int) -> str:
    if fit_score >= HOT_FIT_THRESHOLD:
        return "hot"
    if fit_score >= WARM_FIT_THRESHOLD:
        return "warm"
    return "cold"

_PACKAGE = {
    "CS-001": "シンプルERP構築",
    "CS-002": "売上予測AI",
    "CS-003": "老舗中小企業の業務自動化",
    "CS-004": "Logistics Agent",
}
_LEGACY_KW = {"fax": "fax_workflow", "ファックス": "fax_workflow", "excel": "excel_manual",
              "手入力": "manual_entry", "紙": "paper_workflow", "オンプレ": "on_premise", "伝票": "paper_workflow"}
_BUDGET_KW = ("予算", "万円", "費用", "コスト")
_TIMING_KW = ("来期", "今期", "期限", "導入", "早急", "至急")


def _llm_available() -> bool:
    return bool(settings.aws_access_key_id) or settings.app_env != "local"


def _legacy_flags(pains: list[str]) -> list[str]:
    blob = " ".join(pains).lower()
    return sorted({flag for kw, flag in _LEGACY_KW.items() if kw in blob})


# Ngành thiên về nghiệp vụ định型/giấy tờ → hợp gói tự động hóa (bù tín hiệu legacy).
_LEGACY_INDUSTRY_KW = ("製造", "金属", "機械", "建設", "卸", "小売", "物流", "運送", "倉庫", "印刷", "食品", "繊維", "紙", "加工", "部品")


def _industry_str(value: Any) -> str:
    """gBizINFO có thể trả 業種 dạng list (`business_items`) → ép về chuỗi."""
    if isinstance(value, (list, tuple)):
        return " ".join(str(x) for x in value if x)
    return str(value) if value else ""


def _industry_affinity(registry: dict, discovery: dict) -> bool:
    # Ưu tiên 業種 từ FILE (discovery) → gBizINFO/suy luận (registry).
    label = _industry_str(discovery.get("industry")) or _industry_str(registry.get("industry_label"))
    return any(k in label for k in _LEGACY_INDUSTRY_KW)


def _firmographic(registry: dict, discovery: dict) -> float:
    """ICP SME automation theo quy mô nhân sự (sweet spot 20–500). 0.5 khi chưa rõ.
    Ưu tiên 従業員数 từ FILE (discovery) → gBizINFO (registry)."""
    emp = discovery.get("employee_count") or registry.get("employee_count_est")
    try:
        e = int(emp) if emp is not None else None
    except (TypeError, ValueError):
        e = None
    if e is None:
        return 0.5
    if 20 <= e <= 500:
        return 1.0
    if 10 <= e < 20 or 500 < e <= 1000:
        return 0.7
    return 0.4


def _subscores(pains: list[str], discovery: dict, registry: dict, legacy: list[str]) -> dict[str, float]:
    blob = " ".join(pains)
    ind = _industry_affinity(registry, discovery)
    return {
        "pain_match": round(min(1.0, 0.4 + 0.2 * min(len(pains), 3)), 2),
        "budget_signal": 0.8 if any(k in blob for k in _BUDGET_KW) else (0.7 if registry.get("capital_yen") else 0.5),
        "timing": 0.8 if any(k in blob for k in _TIMING_KW) else 0.5,
        "legacy_fit": max(1.0 if legacy else 0.4, 0.8 if ind else 0.0),
        "reachability": {"email": 1.0, "form": 0.5}.get(discovery.get("contact_channel") or "", 0.3),
        "firmographic": _firmographic(registry, discovery),
    }


def _subscores_excel(pains: list[str], discovery: dict, registry: dict, legacy: list[str]) -> dict[str, float]:
    """Subscore cho lead nguồn Excel — tín hiệu từ cột Excel + enrich gBizINFO
    (industry/employee_count/capital) để lead danh bạ thưa vẫn phân hóa được."""
    ind = _industry_affinity(registry, discovery)
    return {
        "pain_match": round(min(1.0, 0.4 + 0.2 * min(len(pains), 3)), 2),
        "budget_signal": 0.9 if discovery.get("budget") else (0.7 if registry.get("capital_yen") else 0.5),
        "timing": 0.9 if discovery.get("timing") else 0.5,
        "legacy_fit": max(1.0 if legacy else 0.4, 0.8 if ind else 0.0),
        "reachability": {"email": 1.0, "form": 0.5}.get(discovery.get("contact_channel") or "", 0.3),
        "firmographic": _firmographic(registry, discovery),
    }


async def _registry(discovery: dict) -> dict:
    """Enrich gBizINFO: theo 法人番号 nếu có, else theo TÊN công ty (lead thưa).

    Chạy cho mọi lead trong profiler → tự bổ sung ngành/nhân sự/vốn cho fit_score
    ở mỗi lần import. Cần GBIZINFO_API_TOKEN; thiếu token → gBizINFO trả found=False
    nên hàm trả {} và giữ nguyên hành vi cũ (không lỗi)."""
    corp = discovery.get("corporate_number")
    name = discovery.get("company_name")
    if corp:
        args: dict = {"corporate_number": corp}
    elif name:
        args = {"company_name": name}
    else:
        return {}
    try:
        res = await call_mcp_tool("japan-corp-api", "lookup_corporate_registry", args)
        return res if isinstance(res, dict) and res.get("found") else {}
    except Exception:  # noqa: BLE001
        return {}


# Suy luận ngành từ hình thái tên công ty B2B Nhật — nguồn enrich THAY THẾ khi
# thiếu GBIZINFO_API_TOKEN (offline, không gọi API). Ngành cụ thể xếp trước ngành
# chung (製造) để "○○食品工業" khớp 食品 thay vì 製造. Thứ tự = ưu tiên.
_NAME_INDUSTRY_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("運輸", "運送", "物流", "陸運", "通運", "倉庫", "梱包", "ロジ"), "物流・運送業"),
    (("建設", "工務店", "建築", "土木", "設備工事"), "建設業"),
    (("印刷",), "印刷業"),
    (("製菓", "水産", "農産", "食品"), "食品製造業"),
    (("繊維", "紡績", "織物", "染工"), "繊維業"),
    (("製作所", "製造", "工業", "製鋼", "鉄工", "精工", "金属", "部品", "加工", "機械", "電機", "電子", "鋳造"), "製造業"),
    (("商事", "商会", "貿易", "産商", "卸"), "卸売・商社"),
)


def _infer_industry(discovery: dict) -> str | None:
    """Đoán ngành từ TÊN công ty (hình thái tên B2B Nhật). None nếu không khớp."""
    name = str(discovery.get("company_name") or "")
    for kws, label in _NAME_INDUSTRY_HINTS:
        if any(k in name for k in kws):
            return label
    return None


async def _enrich_registry(discovery: dict) -> dict:
    """Nguồn tín hiệu enrich theo thứ tự ưu tiên: FILE (cột Excel) → gBizINFO → suy luận tên.

    - 課題/予算/導入時期 lấy thẳng từ file (dùng trực tiếp trong subscores).
    - 業種/従業員数/資本金: nếu FILE đã có (industry + employee) thì tôn trọng, KHÔNG gọi
      gBizINFO; còn thiếu mới gọi gBizINFO; nếu gBizINFO cũng không có 業種 mới suy luận từ tên.
    """
    has_industry = bool(discovery.get("industry"))
    has_employee = discovery.get("employee_count") is not None
    reg: dict = {}
    # gBizINFO chỉ bổ sung industry/employee/capital → bỏ qua khi file đã đủ cả industry lẫn employee.
    if not (has_industry and has_employee):
        reg = await _registry(discovery)
        # gBizINFO trả 業種 dạng list khi thiếu business_summary → ép str ngay tại nguồn,
        # để mọi consumer (subscores, pick_case_study, profile.industry) chỉ thấy chuỗi.
        reg = {**reg, "industry_label": _industry_str(reg.get("industry_label"))}
    # 業種: chỉ suy luận từ tên khi cả FILE lẫn gBizINFO đều thiếu.
    if not has_industry and not reg.get("industry_label"):
        inferred = _infer_industry(discovery)
        if inferred:
            reg = {**reg, "industry_label": inferred, "industry_source": "name_inference"}
    return reg


async def _llm_refine(discovery: dict, registry: dict, cs_id: str, subscores: dict, workflow_id: str) -> dict | None:
    if not _llm_available():
        return None
    try:
        from app.llm import client as llm

        schema = {
            "type": "object",
            "properties": {
                "fit_score": {"type": "integer"},
                "recommended_case_study_id": {"type": "string", "enum": ["CS-001", "CS-002", "CS-003", "CS-004"]},
                "profile_rationale": {"type": "string"},
            },
            "required": ["fit_score", "recommended_case_study_id", "profile_rationale"],
            "additionalProperties": False,
        }
        system = await get_prompt_or_fallback("prompts.profiler.system_v1", _PROFILER_SYSTEM_FALLBACK)
        user = json.dumps(
            {"discovery": discovery, "registry": registry, "heuristic_subscores": subscores, "candidate_cs": cs_id},
            ensure_ascii=False,
        )
        result = await llm.invoke(
            agent="profiler", system=system, user_content=user, output_schema=schema, workflow_id=workflow_id
        )
        return json.loads(result.text)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Profiler LLM refine failed → heuristic: %s", exc)
        return None


async def profiler(state: GraphState) -> dict:
    wid = state["workflow_id"]
    discovery = state.get("discovery", {})
    seed = state.get("profile_seed", {})
    pains = discovery.get("pain_points_raw", [])

    if seed:
        # MVP path — tôn trọng seed, chỉ bù field thiếu
        cs_id = seed.get("recommended_case_study_id") or pick_case_study(pains)
        legacy = seed.get("legacy_system_flags") or _legacy_flags(pains)
        subs = seed.get("subscores") or _subscores(pains, discovery, {}, legacy)
        profile = {
            "industry": seed.get("industry", "不明"),
            "tech_stack": seed.get("tech_stack", []),
            "legacy_system_flags": legacy,
            "employee_count": seed.get("employee_count"),
            "financial_signals": seed.get("financial_signals"),
            "fit_score": seed.get("fit_score", round(100 * sum(subs.values()) / len(subs))),
            "subscores": subs,
            "recommended_package": seed.get("recommended_package", _PACKAGE.get(cs_id, "業務自動化")),
            "recommended_case_study_id": cs_id,
            "profile_rationale": seed.get("profile_rationale", "from profile_seed"),
            "profiled_at": now_iso(),
        }
    elif discovery.get("source_platform") == "excel":
        # Nguồn Excel — mọi tín hiệu (pain/budget/timing/industry/employee_count)
        # lấy TRỰC TIẾP từ cột Excel (đã thread qua discovery), không suy luận.
        registry = await _enrich_registry(discovery)
        legacy = _legacy_flags(pains)
        subs = _subscores_excel(pains, discovery, registry, legacy)
        cs_id = pick_case_study(pains + [discovery.get("industry") or registry.get("industry_label") or ""])
        fit = round(100 * sum(subs.values()) / len(subs))
        rationale = "excel columns (explicit pain/budget/timing signals)"

        refined = await _llm_refine(discovery, registry, cs_id, subs, wid)
        if refined:
            fit = refined["fit_score"]
            cs_id = refined["recommended_case_study_id"]
            rationale = refined["profile_rationale"]

        financial = "; ".join(
            f"{k}={discovery[k]}" for k in ("budget", "timing") if discovery.get(k)
        ) or (f"capital={registry.get('capital_yen')}" if registry.get("capital_yen") else None)

        profile = {
            "industry": discovery.get("industry") or registry.get("industry_label") or "不明",
            "tech_stack": [],
            "legacy_system_flags": legacy,
            "employee_count": discovery.get("employee_count") or registry.get("employee_count_est"),
            "financial_signals": financial,
            "fit_score": fit,
            "subscores": subs,
            "recommended_package": _PACKAGE.get(cs_id, "業務自動化"),
            "recommended_case_study_id": cs_id,
            "profile_rationale": rationale,
            "profiled_at": now_iso(),
        }
    else:
        registry = await _enrich_registry(discovery)
        legacy = _legacy_flags(pains)
        subs = _subscores(pains, discovery, registry, legacy)
        cs_id = pick_case_study(pains + [discovery.get("industry") or registry.get("industry_label") or ""])
        fit = round(100 * sum(subs.values()) / len(subs))
        rationale = "heuristic rubric (registry+discovery signals)"

        refined = await _llm_refine(discovery, registry, cs_id, subs, wid)
        if refined:
            fit = refined["fit_score"]
            cs_id = refined["recommended_case_study_id"]
            rationale = refined["profile_rationale"]

        profile = {
            "industry": discovery.get("industry") or registry.get("industry_label") or "不明",
            "tech_stack": [],
            "legacy_system_flags": legacy,
            "employee_count": discovery.get("employee_count") or registry.get("employee_count_est"),
            "financial_signals": (f"capital={registry.get('capital_yen')}" if registry.get("capital_yen") else None),
            "fit_score": fit,
            "subscores": subs,
            "recommended_package": _PACKAGE.get(cs_id, "業務自動化"),
            "recommended_case_study_id": cs_id,
            "profile_rationale": rationale,
            "profiled_at": now_iso(),
        }

    result = {
        "current_node": "profiler",
        "pipeline_status": "profiled",
        "profile": profile,
        "events": [
            make_event(
                "agent.completed",
                wid,
                node="profiler",
                fit_score=profile["fit_score"],
                recommended_case_study_id=profile["recommended_case_study_id"],
            )
        ],
    }
    # Chốt lead_temperature theo fit_score (hot≥80 / warm 60–79 / cold<60) — phân
    # loại đầy đủ 3 nhóm, GHI ĐÈ nhiệt độ mặc định ở nguồn (warm). _derive đọc
    # discovery.lead_temperature → cột workflows.lead_temperature + company sync
    # (detail badge, companies group, KPI Dashboard đếm hot đều nhất quán từ đây).
    fit_score = profile.get("fit_score")
    if fit_score is not None:
        temp = classify_temperature(fit_score)
        if discovery.get("lead_temperature") != temp:
            result["discovery"] = {**discovery, "lead_temperature": temp}
    return result
