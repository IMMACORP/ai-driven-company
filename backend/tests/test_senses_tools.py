"""M2 — unit test pure functions: normalize + pre-filter 2 tầng."""

from app.tools.internal.normalize import normalize_company_name
from app.tools.internal.prefilter import prefilter_tier1, prefilter_tier2


def test_normalize_strips_suffix_and_width():
    assert normalize_company_name("株式会社小笠原製作所") == "小笠原製作所".lower()
    assert normalize_company_name("（株）テスト") == normalize_company_name("株式会社テスト")
    assert normalize_company_name("ＡＢＣ商事") == normalize_company_name("ABC商事")


def test_tier1_rejects_non_target_industries():
    ok, reason = prefilter_tier1({"company_name": "医療法人さくら病院"})
    assert not ok and reason.startswith("excluded_industry")

    ok, reason = prefilter_tier1({"company_name": "株式会社デモ製作所"})
    assert ok and reason is None

    ok, reason = prefilter_tier1({"company_name": "合同会社X", "kind": "合同会社"})
    assert not ok and reason == "kind_not_kk"


def test_tier2_contact_channel_and_icp():
    # không có kênh liên hệ → loại
    ok, reason = prefilter_tier2({"industry": "製造業"}, contact_channel="none")
    assert not ok and reason == "no_contact_channel"

    # ngành khớp ICP + có email → qua
    ok, _ = prefilter_tier2({"industry": "物流"}, contact_channel="email")
    assert ok

    # ngành ngoài ICP → loại
    ok, reason = prefilter_tier2({"industry": "不動産仲介"}, contact_channel="email")
    assert not ok and reason == "industry_out_of_icp"

    # không có tín hiệu ngành → cho qua (Profiler chấm sau)
    ok, _ = prefilter_tier2({}, contact_channel="email")
    assert ok
