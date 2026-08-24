"""Chuẩn hóa tên công ty JP — entity resolution ([09-security-compliance])."""

from __future__ import annotations

import re
import unicodedata

_LEGAL_SUFFIXES = ("株式会社", "(株)", "（株）", "有限会社", "(有)", "（有）", "合同会社", "Co.,Ltd.", "Co., Ltd.", "Inc.", "K.K.")


def normalize_company_name(name: str) -> str:
    """全角→半角, bỏ khoảng trắng/hậu tố pháp nhân, lower → khóa so khớp."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKC", name).strip()
    for suf in _LEGAL_SUFFIXES:
        s = s.replace(suf, "")
    s = re.sub(r"\s+", "", s)
    return s.lower()


def normalize_address(address: str | None) -> str:
    """Chuẩn hóa địa chỉ để so khớp: 全角→半角, bỏ mọi khoảng trắng, lower.

    Không cố parse cấu trúc địa chỉ Nhật — chỉ khử nhiễu hiển thị (khoảng trắng,
    dạng ký tự) để 2 dòng cùng địa chỉ nhập hơi khác nhau vẫn khớp."""
    if not address:
        return ""
    s = unicodedata.normalize("NFKC", address).strip()
    s = re.sub(r"\s+", "", s)
    return s.lower()


def company_identity_key(name: str | None, address: str | None = None) -> str:
    """Khóa nhận diện 'cùng 1 company' = tên chuẩn hóa + '|' + địa chỉ chuẩn hóa.

    Dùng cho bảng `companies.identity_key` (UNIQUE). Địa chỉ rỗng → hậu tố rỗng,
    nên các dòng cùng tên & đều thiếu địa chỉ sẽ gộp chung; cùng tên nhưng một có
    địa chỉ / một không thì tách (giới hạn đã biết theo lựa chọn tên+địa chỉ)."""
    return f"{normalize_company_name((name or '').strip())}|{normalize_address(address)}"
