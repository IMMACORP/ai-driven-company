"""Pre-filter 2 tầng — loại lead không tiềm năng trước enrichment ([11 §4]).

ICP/blacklist nay **quản lý được** qua bộ tiêu chí (`scan_criteria`, [12-criteria-scan]).
Config nạp async từ `criteria_repo` ở đầu batch rồi truyền vào các hàm thuần dưới đây.
Không truyền config → dùng FALLBACK_CONFIG (giữ nguyên hành vi hardcode cũ).
"""

from __future__ import annotations

from typing import Any

from app.llm.criteria_repo import FALLBACK_CONFIG
from app.tools.internal import criteria


def prefilter_tier1(lead: dict[str, Any], config: dict[str, Any] | None = None) -> tuple[bool, str | None]:
    """Trên dữ liệu directory/Excel (tất định). Trả (passed, reject_reason)."""
    return criteria.tier1(lead, config or FALLBACK_CONFIG)


def prefilter_tier2(
    lead: dict[str, Any], *, contact_channel: str | None, config: dict[str, Any] | None = None
) -> tuple[bool, str | None]:
    """Sau contact discovery — loại theo kênh tiếp cận + ICP ngành."""
    return criteria.tier2(lead, config or FALLBACK_CONFIG, contact_channel=contact_channel)
