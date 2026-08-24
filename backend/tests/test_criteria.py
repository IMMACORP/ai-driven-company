"""Criteria-driven scan ([12-criteria-scan]) — pure evaluation + config override."""

from app.tools.internal import criteria
from app.tools.internal.prefilter import prefilter_tier1, prefilter_tier2


def test_config_override_changes_exclusions():
    # Config tùy biến: chỉ loại tên chứa "商店", ICP = ["物流"].
    cfg = {
        "domain": {"industries": ["物流"], "exclude_name_keywords": ["商店"]},
    }
    # "病院" không còn bị loại vì không nằm trong exclude list mới.
    ok, _ = prefilter_tier1({"company_name": "医療法人さくら病院"}, cfg)
    assert ok
    # "商店" bị loại theo config mới.
    ok, reason = prefilter_tier1({"company_name": "山田商店"}, cfg)
    assert not ok and reason.startswith("excluded_industry")

    # tier2: ngành 製造 không thuộc ICP mới (chỉ 物流) → loại.
    ok, reason = prefilter_tier2({"industry": "製造業"}, contact_channel="email", config=cfg)
    assert not ok and reason == "industry_out_of_icp"
    ok, _ = prefilter_tier2({"industry": "物流"}, contact_channel="email", config=cfg)
    assert ok


def test_size_and_founded_gates():
    cfg = {"company_size": {"employee_min": 20, "employee_max": 500}, "founded": {"year_max": 2000}}
    assert criteria.size_ok(None, cfg) is None
    assert criteria.size_ok(50, cfg) is True
    assert criteria.size_ok(5, cfg) is False
    assert criteria.size_ok(9000, cfg) is False
    assert criteria.founded_ok(None, cfg) is None
    assert criteria.founded_ok(1985, cfg) is True
    assert criteria.founded_ok(2020, cfg) is False


def test_painpoint_matches():
    cfg = {"painpoints": {"keywords": ["FAX", "Excel手入力", "在庫"]}}
    hits = criteria.painpoint_matches(["FAXでの受発注", "紙の伝票"], cfg)
    assert hits == ["FAX"]
    assert criteria.painpoint_matches([], cfg) == []
