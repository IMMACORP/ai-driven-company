"""`load_excel_leads` — đọc Excel/S3 → lead chuẩn hóa ([11-lead-sources §2])."""

from __future__ import annotations

import io
import os
import re
from typing import Any

from openpyxl import load_workbook

# Cột chuẩn ↔ alias hay gặp (mapping linh hoạt)
_DEFAULT_ALIASES = {
    "company_name": ["company_name", "会社名", "企業名", "名称", "name"],
    "corporate_number": ["corporate_number", "法人番号", "houjin_number"],
    "address": ["address", "住所", "所在地"],
    "industry": ["industry", "業種", "業界"],
    "website": ["website", "url", "ホームページ", "サイト", "homepage"],
    "email": ["email", "mail", "メール", "メールアドレス"],
    "contact": ["担当者氏名", "担当者名", "氏名", "contact", "担当", "担当者"],
    "notes": ["notes", "備考", "メモ"],
    # Tín hiệu cho Profiler — lấy trực tiếp từ cột Excel
    "pain_points": ["pain_points", "painpoint", "pain", "課題", "ペインポイント", "ペイン", "悩み"],
    "budget": ["budget", "予算", "予算感"],
    "timing": ["timing", "時期", "導入時期", "検討時期"],
    "employee_count": ["employee_count", "employees", "従業員数", "社員数", "人数"],
}


def _split_pains(text: str | None) -> list[str]:
    """Tách ô painpoint thành list. Chỉ tách trên dấu mạnh (xuống dòng, ;, 、, |)
    để câu mô tả (có dấu phẩy thường) giữ nguyên là 1 pain."""
    if not text:
        return []
    parts = re.split(r"[;\n、|]+", text)
    return [p.strip() for p in parts if p.strip()]


def _to_int(text: str | None) -> int | None:
    """Parse số nhân sự từ ô Excel ('120', '120名', '約100', '50-100' → lấy số đầu)."""
    if not text:
        return None
    m = re.search(r"\d[\d,]*", text)
    return int(m.group(0).replace(",", "")) if m else None


def _resolve_columns(header: list[str], mapping: dict[str, str] | None) -> dict[str, int]:
    """Trả {field: col_index} dựa trên header + alias + mapping override."""
    norm = [(h or "").strip().lower() for h in header]
    cols: dict[str, int] = {}
    for field, aliases in _DEFAULT_ALIASES.items():
        target = (mapping or {}).get(field)
        candidates = [target.lower()] if target else [a.lower() for a in aliases]
        for i, h in enumerate(norm):
            if h in candidates:
                cols[field] = i
                break
    return cols


def load_excel_leads(
    *,
    file_path: str | None = None,
    s3_uri: str | None = None,
    sheet: str | None = None,
    mapping: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Đọc Excel (local hoặc s3://) → list lead dict (company_name bắt buộc)."""
    if s3_uri:
        data = _read_s3(s3_uri)
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    elif file_path:
        if not os.path.exists(file_path):
            raise FileNotFoundError(file_path)
        wb = load_workbook(file_path, read_only=True, data_only=True)
    else:
        raise ValueError("Cần file_path hoặc s3_uri")

    ws = wb[sheet] if sheet else wb.active
    rows = ws.iter_rows(values_only=True)
    header = [str(c) if c is not None else "" for c in next(rows, [])]
    cols = _resolve_columns(header, mapping)
    if "company_name" not in cols:
        raise ValueError(f"Không tìm thấy cột company_name trong header: {header}")

    leads: list[dict[str, Any]] = []
    for raw in rows:
        if raw is None:
            continue
        def cell(field: str):
            i = cols.get(field)
            return (str(raw[i]).strip() if i is not None and i < len(raw) and raw[i] is not None else None)

        company = cell("company_name")
        if not company:
            continue
        leads.append(
            {
                "company_name": company,
                "corporate_number": cell("corporate_number"),
                "address": cell("address"),
                "industry": cell("industry"),
                "website": cell("website"),
                "email": cell("email"),
                "contact": cell("contact"),
                "notes": cell("notes"),
                # Tín hiệu Profiler — lấy TRỰC TIẾP từ cột Excel (không suy luận).
                "pain_points": _split_pains(cell("pain_points")),
                "budget": cell("budget"),
                "timing": cell("timing"),
                "employee_count": _to_int(cell("employee_count")),
            }
        )
    wb.close()
    return leads


def _read_s3(s3_uri: str) -> bytes:
    import boto3  # import lười

    assert s3_uri.startswith("s3://")
    bucket, key = s3_uri[5:].split("/", 1)
    obj = boto3.client("s3").get_object(Bucket=bucket, Key=key)
    return obj["Body"].read()
