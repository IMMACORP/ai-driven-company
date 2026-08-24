-- 022_investigation_events.sql
-- Log vòng đời "Điều tra" (InvestigationService) để hiển thị ở màn Audit logs
-- (category 'investigation'). Mỗi company điều tra ghi: started → completed | failed.
-- Điều tra chạy độc lập (không thuộc workflow) nên không có workflow_id.

CREATE TABLE IF NOT EXISTS investigation_events (
    id           BIGSERIAL PRIMARY KEY,
    company_id   UUID,
    company_name TEXT,
    event_type   TEXT NOT NULL,                 -- investigation.started | .completed | .failed
    level        TEXT NOT NULL DEFAULT 'info',  -- info | success | error
    summary      TEXT,                          -- mô tả ngắn (hiển thị cột Nội dung)
    detail       JSONB NOT NULL DEFAULT '{}',   -- {homepage, findings, pains, provider, error...}
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_investigation_events_created ON investigation_events (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_investigation_events_company ON investigation_events (company_id);
