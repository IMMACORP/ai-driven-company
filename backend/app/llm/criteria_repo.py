"""Scan-criteria repository — load config (version is_current) từ `scan_criteria`.

[12-criteria-scan § 2]. Mirror `prompt_repo`: cache 5' (Knowledge Base override qua
/knowledge/scan-criteria → invalidate). Fallback config an toàn khi thiếu key/DB rỗng.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import text

from app.core.database import engine

_CACHE_TTL = 300  # 5 phút
_cache: dict[str, tuple[float, dict[str, Any]]] = {}

DEFAULT_KEY = "icp_default"

# Fallback khi DB chưa seed (giữ nguyên hành vi hardcode cũ của prefilter/profiler).
FALLBACK_CONFIG: dict[str, Any] = {
    "discovery_source": "all",
    "company_size": {"employee_min": 20, "employee_max": 500, "weight": 1.0},
    "founded": {"year_min": None, "year_max": None, "prefer_legacy": True, "weight": 0.8},
    "location": {"prefectures": ["愛知県", "東京都", "岐阜県"], "cities": [], "weight": 1.0},
    "domain": {
        "industries": [
            "製造", "工業", "製作", "金属", "機械", "物流", "運輸", "倉庫", "卸", "小売",
            "商事", "商会", "食品", "建設", "印刷", "サービス",
            "コンサル", "AI", "DX", "SaaS", "システム", "ソフト", "IT",
        ],
        "exclude_industries": [],
        "exclude_name_keywords": [
            "病院", "クリニック", "医院", "学校", "大学", "学園", "宗教法人", "神社", "寺",
            "農業協同組合", "農協", "漁協", "生活協同組合", "生協", "公社", "財団法人",
            "社団法人", "市役所", "町役場", "役所", "独立行政法人",
        ],
        "weight": 1.0,
    },
    "painpoints": {
        "keywords": ["FAX", "ファックス", "Excel", "手入力", "紙", "伝票", "オンプレ", "在庫", "受発注", "見積"],
        "predict": True,
        "weight": 1.2,
    },
}


async def get_criteria(criteria_key: str = DEFAULT_KEY) -> dict[str, Any]:
    """Trả config JSONB của version is_current. Cache 5'; fallback khi thiếu."""
    now = time.monotonic()
    cached = _cache.get(criteria_key)
    if cached and now - cached[0] < _CACHE_TTL:
        return cached[1]

    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT config FROM scan_criteria_versions
                    WHERE criteria_key = :k AND is_current = TRUE
                    LIMIT 1
                    """
                ),
                {"k": criteria_key},
            )
        ).first()
    config = dict(row[0]) if row and isinstance(row[0], dict) else dict(FALLBACK_CONFIG)
    _cache[criteria_key] = (now, config)
    return config


def invalidate(criteria_key: str | None = None) -> None:
    """Xóa cache (gọi khi Knowledge Base cập nhật tiêu chí)."""
    if criteria_key:
        _cache.pop(criteria_key, None)
    else:
        _cache.clear()
