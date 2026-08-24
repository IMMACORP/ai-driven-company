-- 004_hot_keywords.sql
-- From 03-agent-prompts keyword boost YAML

INSERT INTO hot_keyword_groups (id, case_study_id, description, sort_order) VALUES
('hot_keywords_cs001', 'CS-001', 'シンプルERP / SaaS silo', 1),
('hot_keywords_cs002', 'CS-002', 'NTT 売上予測AI / enterprise', 2),
('hot_keywords_cs003', 'CS-003', '老舗 SME / FAX / 見積 — outbound core', 3),
('hot_keywords_cs004', 'CS-004', 'Logistics / WMS / LangGraph', 4),
('hot_keywords_brand', NULL, 'Sample Co 共通訴求 sample.example.com', 5)
ON CONFLICT (id) DO NOTHING;

INSERT INTO hot_keywords (group_id, keyword, weight) VALUES
-- CS-001
('hot_keywords_cs001', 'シンプルERP', 2),
('hot_keywords_cs001', 'ERP', 2),
('hot_keywords_cs001', '基幹業務', 2),
('hot_keywords_cs001', 'SaaS乱立', 2),
('hot_keywords_cs001', 'データサイロ', 2),
('hot_keywords_cs001', '転記', 2),
('hot_keywords_cs001', 'コピペ', 1),
('hot_keywords_cs001', '受発注', 1),
('hot_keywords_cs001', '生産計画', 1),
-- CS-002
('hot_keywords_cs002', '売上予測', 2),
('hot_keywords_cs002', '需要予測', 2),
('hot_keywords_cs002', 'AWS', 2),
('hot_keywords_cs002', 'Big Data', 1),
('hot_keywords_cs002', 'グループ展開', 1),
-- CS-003
('hot_keywords_cs003', '老舗', 2),
('hot_keywords_cs003', 'FAX', 2),
('hot_keywords_cs003', 'ファックス', 2),
('hot_keywords_cs003', '見積', 2),
('hot_keywords_cs003', '見積書', 2),
('hot_keywords_cs003', '手入力', 2),
('hot_keywords_cs003', 'Excel', 2),
('hot_keywords_cs003', 'ノーリスク', 2),
('hot_keywords_cs003', '無償PoC', 2),
('hot_keywords_cs003', 'PoC', 1),
('hot_keywords_cs003', '業務自動化', 2),
-- CS-004
('hot_keywords_cs004', '物流', 2),
('hot_keywords_cs004', '製造', 1),
('hot_keywords_cs004', 'WMS', 2),
('hot_keywords_cs004', 'TMS', 2),
('hot_keywords_cs004', 'MES', 1),
('hot_keywords_cs004', 'LangGraph', 2),
('hot_keywords_cs004', 'マルチエージェント', 2),
('hot_keywords_cs004', 'Logistics Agent', 2),
('hot_keywords_cs004', '現場', 1),
-- Brand
('hot_keywords_brand', 'DX', 1),
('hot_keywords_brand', 'AI導入', 1),
('hot_keywords_brand', '2週間PoC', 1),
('hot_keywords_brand', '最短2週間', 1),
('hot_keywords_brand', '現場伴走', 1),
('hot_keywords_brand', '工数削減', 1)
ON CONFLICT (group_id, keyword) DO NOTHING;

INSERT INTO integration_configs (integration_key, display_name, status) VALUES
('mcp_japan_corp', 'MCP japan-corp-api (PRONI/Saleshub)', 'unknown'),
('mcp_scraper', 'MCP scraper (Crawl4AI)', 'unknown'),
('bedrock', 'AWS Bedrock Claude + Titan Embed', 'unknown'),
('google_workspace', 'Outbound Email (Google Workspace)', 'unknown')
ON CONFLICT (integration_key) DO NOTHING;
