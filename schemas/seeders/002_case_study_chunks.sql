-- 002_case_study_chunks.sql
-- RAG text chunks — embedding NULL until embed job runs (Bedrock Titan v2)

INSERT INTO case_study_chunks (case_study_id, chunk_key, chunk_type, content, metadata) VALUES
-- CS-001
('CS-001', 'background', 'background',
 'SME Nhật lạm dụng nhiều SaaS riêng lẻ (đơn hàng, kế hoạch SX, doanh thu) → dữ liệu silo. Nhân sự copy-paste liên hệ thống, sai sót cao.',
 '{"lang":"vi"}'::jsonb),
('CS-001', 'solution', 'solution',
 'Sample Co xây Package ERP tinh gọn, 100% tính năng cốt lõi thực tế; chi phí tối ưu, UI thân thiện vận hành truyền thống.',
 '{}'::jsonb),
('CS-001', 'roi', 'roi',
 '投資回収1年。業務の見える化により売上30%アップ。運用コスト大幅削減・間接業務自動化。',
 '{"payback_years":1,"revenue_up_pct":30}'::jsonb),
('CS-001', 'full', 'full',
 'CS-001 シンプルERP構築: SaaS silo解消、転記削減、1年で投資回収、売上30%向上。',
 '{}'::jsonb),

-- CS-002
('CS-002', 'background', 'background',
 'Dự báo doanh số thiết bị viễn thông phụ thuộc thời tiết, marketing campaign, mùa vụ — khó dự đoán chính xác.',
 '{}'::jsonb),
('CS-002', 'solution', 'solution',
 'Mô hình AI dự báo doanh thu trên AWS; tích hợp dữ liệu phi cấu trúc (dự báo thời tiết dài hạn, hiệu quả campaign lịch sử).',
 '{}'::jsonb),
('CS-002', 'roi', 'roi',
 '予測精度が現場ベテランの経験値を超える。NTTグループ複数社で本番運用、サプライチェーン最適化、経済効果数千man。',
 '{}'::jsonb),
('CS-002', 'full', 'full',
 'CS-002 NTTグループ様 売上予測AI: AWS上の需要予測、大手グループ展開実績。',
 '{}'::jsonb),

-- CS-003
('CS-003', 'background', 'background',
 'SME lâu đời xử lý đơn hàng・見積 bằng analog (giấy, fax, email thủ công). Muốn cải tiến nhưng cực kỳ sợ rủi ro đầu tư IT.',
 '{}'::jsonb),
('CS-003', 'solution', 'solution',
 'ノーリスクPoC（無償）1–2 tuần trên data thật. Tool AI phân loại đơn hàng, bóc tách 見積, quản lý hồ sơ hợp đồng. Fine-tuning chuyên sâu.',
 '{}'::jsonb),
('CS-003', 'poc_hook', 'poc_hook',
 '無償 PoC 1–2週間。老舗中小企業向け。FAX・見積・手入力の業務自動化。',
 '{"free_poc":true,"weeks":"1-2"}'::jsonb),
('CS-003', 'full', 'full',
 'CS-003 老舗中小企業の業務自動化: ノーリスク無償PoC、FAX/見積/analog workflow、Fine-tuningで高精度。',
 '{}'::jsonb),

-- CS-004
('CS-004', 'background', 'background',
 'WMS/TMS truyền thống bão hòa; thiếu linh hoạt xử lý sự cố đột xuất tại hiện trường (Genba).',
 '{}'::jsonb),
('CS-004', 'solution', 'solution',
 'LangGraph Multi-Agent Logistics Agent (LA) tích hợp WMS/TMS. Agent tiến độ + xuất hàng khẩn cấp phối hợp; HITL khi sự cố chuỗi cung ứng. Trial→PoC→MVP.',
 '{}'::jsonb),
('CS-004', 'roi', 'roi',
 'パートナー企業のWMS/TMS package売上25%アップ。競合を超えるAI brain付加価値。',
 '{"partner_revenue_up_pct":25}'::jsonb),
('CS-004', 'full', 'full',
 'CS-004 Logistics Agent: LangGraph、WMS/TMS統合、売上25%向上、現場伴走PoC。',
 '{}'::jsonb)
ON CONFLICT (case_study_id, chunk_key) DO UPDATE SET
    content = EXCLUDED.content,
    metadata = EXCLUDED.metadata;

-- After seed: run embed job
-- UPDATE case_study_chunks SET embedding = ..., embedded_at = now() WHERE id = ...;
