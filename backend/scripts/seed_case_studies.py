"""Re-seed case_studies metadata với UTF-8 đúng (tránh mojibake khi psql trên Windows).

Usage:
    cd backend && uv run python scripts/seed_case_studies.py
"""

from __future__ import annotations

import json
import os
import sys

import psycopg

# Nguồn: schemas/seeders/001_case_studies.sql — giữ trong Python để encoding UTF-8 chắc chắn.
CASE_STUDIES: list[dict] = [
    {
        "id": "CS-001",
        "title_ja": "シンプルERP構築",
        "title_vi": "Hệ thống ERP tinh gọn cho SME",
        "hook_message": "Ngừng lãng phí tiền cho các app SaaS rời rạc. ERP đo ni đóng giày, hiệu quả ngay.",
        "pain_signals": ["SaaS乱立", "データサイロ", "転記", "コピペ", "受発注", "生産計画", "基幹業務"],
        "solution_summary": (
            "Package ERP tinh gọn tập trung 100% tính năng cốt lõi; "
            "chi phí tối ưu, UI thân thiện nhân viên vận hành truyền thống."
        ),
        "roi_metrics": {
            "payback_years": 1,
            "revenue_up_pct": 30,
            "cost_reduction": "運用コスト大幅削減・間接業務自動化",
        },
        "poc_hook": "PoC 1 module cốt lõi / 1〜2 tuần",
        "keigo_hook": "「複数 SaaS の転記作業を一本化した ERP 構築事例」",
    },
    {
        "id": "CS-002",
        "title_ja": "NTTグループ様 売上予測AI",
        "title_vi": "AI dự đoán doanh thu trên AWS",
        "hook_message": "Uy tín Tier-1 — Big Data / Cloud AI cho enterprise.",
        "pain_signals": ["売上予測", "需要予測", "AWS", "キャンペーン", "季節性", "グループ展開"],
        "solution_summary": (
            "Mô hình AI dự báo doanh thu trên AWS; "
            "tích hợp dữ liệu phi cấu trúc (thời tiết, campaign)."
        ),
        "roi_metrics": {
            "forecast_accuracy": "ベテラン経験値を超える",
            "economic_effect_man": "数千",
            "deployment": "NTTグループ複数社本番運用",
        },
        "poc_hook": "Workshop + PoC mô hình dự báo trên AWS (5〜10 ngày)",
        "keigo_hook": "「NTT グループ様向け AWS 売上予測 AI の導入実績」",
    },
    {
        "id": "CS-003",
        "title_ja": "老舗中小企業の業務自動化",
        "title_vi": "Tự động hóa cho SME lâu đời — ノーリスクPoC",
        "hook_message": "Chứng minh trước khi thu phí — Free PoC trên data thật.",
        "pain_signals": ["老舗", "FAX", "見積", "紙", "アナログ", "手作業", "IT投資リスク"],
        "solution_summary": (
            "ノーリスクPoC（無償）1〜2 tuần; Tool AI phân loại đơn hàng, "
            "bóc tách 見積, quản lý hồ sơ."
        ),
        "roi_metrics": {
            "classification_accuracy": "汎用AIを大幅に上回る",
            "fine_tuning": True,
            "task_reduction": "反復作業削減",
        },
        "poc_hook": "無償 PoC 1〜2週間 trên data thật khách hàng",
        "keigo_hook": "「老舗中小企業様向け無償 PoC（1〜2 週間）で実証した業務自動化」",
    },
    {
        "id": "CS-004",
        "title_ja": "Logistics Agent",
        "title_vi": "Multi-Agent AI cho ngành Vận tải (LangGraph)",
        "hook_message": "LangGraph + WMS/TMS — bộ não AI cho đối tác logistics.",
        "pain_signals": ["WMS", "TMS", "物流", "現場", "Genba", "マルチエージェント", "LangGraph"],
        "solution_summary": (
            "Logistics Agent tích hợp WMS/TMS; agent chuyên biệt phối hợp + HITL; "
            "Trial→PoC→MVP 伴走."
        ),
        "roi_metrics": {
            "partner_revenue_up_pct": 25,
            "product_value": "WMS/TMSにAI brain追加",
        },
        "poc_hook": "Trial → PoC → MVP (2週間 PoC demo)",
        "keigo_hook": "「LangGraph マルチエージェントを WMS/TMS に統合した Logistics Agent 事例（売上 25% 向上）」",
    },
]

_UPSERT = """
INSERT INTO case_studies (
    id, title_ja, title_vi, hook_message,
    pain_signals, solution_summary, roi_metrics, poc_hook, keigo_hook
) VALUES (
    %(id)s, %(title_ja)s, %(title_vi)s, %(hook_message)s,
    %(pain_signals)s, %(solution_summary)s, %(roi_metrics)s::jsonb, %(poc_hook)s, %(keigo_hook)s
)
ON CONFLICT (id) DO UPDATE SET
    title_ja = EXCLUDED.title_ja,
    title_vi = EXCLUDED.title_vi,
    hook_message = EXCLUDED.hook_message,
    pain_signals = EXCLUDED.pain_signals,
    solution_summary = EXCLUDED.solution_summary,
    roi_metrics = EXCLUDED.roi_metrics,
    poc_hook = EXCLUDED.poc_hook,
    keigo_hook = EXCLUDED.keigo_hook,
    updated_at = now()
"""


def _dsn() -> str:
    url = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_revenue")
    return url.replace("+asyncpg", "")


def main() -> int:
    with psycopg.connect(_dsn()) as conn, conn.cursor() as cur:
        for row in CASE_STUDIES:
            params = {**row, "roi_metrics": json.dumps(row["roi_metrics"], ensure_ascii=False)}
            cur.execute(_UPSERT, params)
        conn.commit()
    print(f"Upserted {len(CASE_STUDIES)} case studies (UTF-8).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
