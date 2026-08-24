-- 019_companies.sql
-- Tách company thành thực thể độc lập (trước đây denormalize trong workflows).
-- 1 company ← nhiều workflows. Import cùng company không nhân bản company record;
-- workflow vẫn duplicate. Reducer đồng bộ state workflow → company:
--   override bucket (pain/budget/timing/industry/employee/fit/temperature) — latest-wins
--   append bucket  (activities: mail/offer) — nối theo workflow (idempotent theo workflow_id)

CREATE TABLE IF NOT EXISTS companies (
    company_id        UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    company_name      TEXT NOT NULL,                 -- tên sạch, latest-wins
    -- Khóa nhận diện 'cùng 1 company' = normalize_name | normalize_address (app tính).
    identity_key      TEXT NOT NULL UNIQUE,
    corporate_number  TEXT,
    address           TEXT,
    -- ── Override bucket (thuộc tính company/opportunity — ghi đè latest-wins) ──
    industry          TEXT,
    pain_points       JSONB NOT NULL DEFAULT '[]',
    budget            TEXT,
    timing            TEXT,
    employee_count    INTEGER,
    fit_score         SMALLINT CHECK (fit_score IS NULL OR (fit_score >= 0 AND fit_score <= 100)),
    lead_temperature  lead_temperature,
    -- ── Append bucket (timeline hoạt động: mail/offer, mỗi workflow) ──
    activities        JSONB NOT NULL DEFAULT '[]',   -- [{workflow_id, kind, title, detail, at}]
    workflow_count    INTEGER NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_companies_temperature ON companies (lead_temperature);
CREATE INDEX IF NOT EXISTS idx_companies_updated_at ON companies (updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_companies_name_trgm ON companies USING gin (company_name gin_trgm_ops);

-- set_updated_at() đã tạo ở 003_workflows.sql
CREATE TRIGGER trg_companies_updated_at
    BEFORE UPDATE ON companies
    FOR EACH ROW EXECUTE PROCEDURE set_updated_at();

-- Workflow tham chiếu company (nullable — backfill sau; workflow tạo mới luôn set).
ALTER TABLE workflows ADD COLUMN IF NOT EXISTS company_id UUID REFERENCES companies (company_id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_workflows_company ON workflows (company_id);
