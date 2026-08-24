-- 001_case_studies.sql
-- 4 導入実績 — metadata from 03-agent-prompts.md

INSERT INTO case_studies (
    id, title_ja, title_vi, hook_message,
    pain_signals, solution_summary, roi_metrics, poc_hook, keigo_hook
) VALUES
(
    'CS-001',
    'シンプルERP構築',
    'Hệ thống ERP tinh gọn cho SME',
    'Ngừng lãng phí tiền cho các app SaaS rời rạc. ERP đo ni đóng giày, hiệu quả ngay.',
    ARRAY['SaaS乱立', 'データサイロ', '転記', 'コピペ', '受発注', '生産計画', '基幹業務'],
    'Package ERP tinh gọn tập trung 100% tính năng cốt lõi; chi phí tối ưu, UI thân thiện nhân viên vận hành truyền thống.',
    '{"payback_years": 1, "revenue_up_pct": 30, "cost_reduction": "運用コスト大幅削減・間接業務自動化"}'::jsonb,
    'PoC 1 module cốt lõi / 1〜2 tuần',
    '「複数 SaaS の転記作業を一本化した ERP 構築事例」'
),
(
    'CS-002',
    'NTTグループ様 売上予測AI',
    'AI dự đoán doanh thu trên AWS',
    'Uy tín Tier-1 — Big Data / Cloud AI cho enterprise.',
    ARRAY['売上予測', '需要予測', 'AWS', 'キャンペーン', '季節性', 'グループ展開'],
    'Mô hình AI dự báo doanh thu trên AWS; tích hợp dữ liệu phi cấu trúc (thời tiết, campaign).',
    '{"forecast_accuracy": "ベテラン経験値を超える", "economic_effect_man": "数千", "deployment": "NTTグループ複数社本番運用"}'::jsonb,
    'Workshop + PoC mô hình dự báo trên AWS (5〜10 ngày)',
    '「NTT グループ様向け AWS 売上予測 AI の導入実績」'
),
(
    'CS-003',
    '老舗中小企業の業務自動化',
    'Tự động hóa cho SME lâu đời — ノーリスクPoC',
    'Chứng minh trước khi thu phí — Free PoC trên data thật.',
    ARRAY['老舗', 'FAX', '見積', '紙', 'アナログ', '手作業', 'IT投資リスク'],
    'ノーリスクPoC（無償）1〜2 tuần; Tool AI phân loại đơn hàng, bóc tách 見積, quản lý hồ sơ.',
    '{"classification_accuracy": "汎用AIを大幅に上回る", "fine_tuning": true, "task_reduction": "反復作業削減"}'::jsonb,
    '無償 PoC 1〜2週間 trên data thật khách hàng',
    '「老舗中小企業様向け無償 PoC（1〜2 週間）で実証した業務自動化」'
),
(
    'CS-004',
    'Logistics Agent',
    'Multi-Agent AI cho ngành Vận tải (LangGraph)',
    'LangGraph + WMS/TMS — bộ não AI cho đối tác logistics.',
    ARRAY['WMS', 'TMS', '物流', '現場', 'Genba', 'マルチエージェント', 'LangGraph'],
    'Logistics Agent tích hợp WMS/TMS; agent chuyên biệt phối hợp + HITL; Trial→PoC→MVP 伴走.',
    '{"partner_revenue_up_pct": 25, "product_value": "WMS/TMSにAI brain追加"}'::jsonb,
    'Trial → PoC → MVP (2週間 PoC demo)',
    '「LangGraph マルチエージェントを WMS/TMS に統合した Logistics Agent 事例（売上 25% 向上）」'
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
    updated_at = now();
