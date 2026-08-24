"""Sinh file Excel mẫu cho Demo #2 — `schemas/sample_leads.xlsx`.

Usage (trong container): python scripts/make_sample_leads.py
"""

from __future__ import annotations

from openpyxl import Workbook

ROWS = [
    # company_name, website, email, industry  → kỳ vọng
    ("株式会社デモ製作所", "https://demo.example.co.jp", "info@demo.example.co.jp", "製造業"),   # spawn
    ("山本物流株式会社", "https://yamamoto.example.jp", "sales@yamamoto.example.jp", "物流"),     # spawn
    ("医療法人さくら病院", "", "", "医療"),                                                        # tier1 reject (病院)
    ("名古屋テスト商事株式会社", "", "", "商事"),                                                  # discovery→none→tier2 reject
]


def main() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "leads"
    ws.append(["company_name", "website", "email", "industry"])
    for r in ROWS:
        ws.append(list(r))
    out = "/app/schemas/sample_leads.xlsx"
    wb.save(out)
    print(f"Wrote {out} ({len(ROWS)} rows)")


if __name__ == "__main__":
    main()
