-- 017_node_traces_detail.sql
-- Lưu thinking + output preview cho Agent Activity

ALTER TABLE node_traces
    ADD COLUMN IF NOT EXISTS detail JSONB NOT NULL DEFAULT '{}';

CREATE INDEX IF NOT EXISTS idx_node_traces_detail_gin ON node_traces USING gin (detail jsonb_path_ops);
