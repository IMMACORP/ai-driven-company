"""Đánh giá candidate theo bộ tiêu chí quản lý được ([12-criteria-scan]).

Thuần hàm (không I/O) — nhận `config` (JSONB profile từ criteria_repo) đã nạp sẵn.
Bọc lại logic prefilter 2 tầng đang có nhưng lấy keyword/ngưỡng từ config thay vì hardcode,
nên khi config = seed `icp_default` thì hành vi KHÔNG đổi so với bản hardcode cũ.
"""

from __future__ import annotations

from typing import Any


def _domain(config: dict[str, Any]) -> dict[str, Any]:
    return config.get("domain") or {}


def _exclude_name_keywords(config: dict[str, Any]) -> list[str]:
    return list(_domain(config).get("exclude_name_keywords") or [])


def _icp_industries(config: dict[str, Any]) -> list[str]:
    return list(_domain(config).get("industries") or [])


def tier1(lead: dict[str, Any], config: dict[str, Any]) -> tuple[bool, str | None]:
    """Tầng 1 — tất định trên dữ liệu directory/Excel. Trả (passed, reject_reason)."""
    name = lead.get("company_name", "") or ""
    kind = lead.get("kind")
    if kind and kind != "株式会社":
        return False, "kind_not_kk"
    for kw in _exclude_name_keywords(config):
        if kw and kw in name:
            return False, f"excluded_industry:{kw}"
    return True, None


def tier2(lead: dict[str, Any], config: dict[str, Any], *, contact_channel: str | None) -> tuple[bool, str | None]:
    """Tầng 2 — sau contact discovery: kênh tiếp cận + ngành khớp ICP."""
    if contact_channel == "none":
        return False, "no_contact_channel"
    industry = (lead.get("industry") or "") + " " + (lead.get("notes") or "")
    icp = _icp_industries(config)
    # Có tín hiệu ngành mà không khớp ICP → loại; không có tín hiệu → cho qua (Profiler chấm).
    if industry.strip() and icp and not any(kw in industry for kw in icp):
        return False, "industry_out_of_icp"
    return True, None


# ── Các trục dùng cho scoring/lọc sau enrich (size/founding/painpoint) ──
# Phase 1 dùng để chấm điểm phụ; chưa dùng làm hard-gate để không đổi hành vi seed.

def size_ok(employee_count: int | None, config: dict[str, Any]) -> bool | None:
    """None khi chưa biết quy mô; else True/False theo [min,max] của company_size."""
    if employee_count is None:
        return None
    cs = config.get("company_size") or {}
    lo, hi = cs.get("employee_min"), cs.get("employee_max")
    if lo is not None and employee_count < lo:
        return False
    if hi is not None and employee_count > hi:
        return False
    return True


def founded_ok(founded_year: int | None, config: dict[str, Any]) -> bool | None:
    """None khi chưa biết năm thành lập; else True/False theo [year_min,year_max]."""
    if founded_year is None:
        return None
    f = config.get("founded") or {}
    lo, hi = f.get("year_min"), f.get("year_max")
    if lo is not None and founded_year < lo:
        return False
    if hi is not None and founded_year > hi:
        return False
    return True


def painpoint_matches(pains: list[str], config: dict[str, Any]) -> list[str]:
    """Các keyword painpoint mục tiêu khớp trong pain_points đã dự đoán."""
    kws = (config.get("painpoints") or {}).get("keywords") or []
    blob = " ".join(str(p) for p in (pains or []))
    return [kw for kw in kws if kw and kw in blob]
