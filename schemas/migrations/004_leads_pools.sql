-- 004_leads_pools.sql
-- Dedupe index + cold/nurture pools (routing side nodes)

CREATE TABLE lead_dedupe_index (
    id              BIGSERIAL PRIMARY KEY,
    source_platform source_platform NOT NULL,
    raw_lead_id     TEXT NOT NULL,
    company_name    TEXT NOT NULL,
    company_name_normalized TEXT GENERATED ALWAYS AS (
        lower(trim(company_name))
    ) STORED,
    workflow_id     UUID REFERENCES workflows (workflow_id) ON DELETE SET NULL,
    first_seen_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_platform, raw_lead_id)
);

CREATE INDEX idx_dedupe_company ON lead_dedupe_index (company_name_normalized);

CREATE TABLE cold_leads_pool (
    id              BIGSERIAL PRIMARY KEY,
    source_platform source_platform NOT NULL,
    raw_lead_id     TEXT,
    company_name    TEXT NOT NULL,
    discovery       JSONB NOT NULL,
    reject_reason   TEXT,
    workflow_id     UUID REFERENCES workflows (workflow_id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE nurture_leads_pool (
    id              BIGSERIAL PRIMARY KEY,
    workflow_id     UUID NOT NULL REFERENCES workflows (workflow_id) ON DELETE CASCADE,
    company_name    TEXT NOT NULL,
    fit_score       SMALLINT NOT NULL,
    profile         JSONB NOT NULL,
    nurture_after   DATE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_nurture_after ON nurture_leads_pool (nurture_after)
    WHERE nurture_after IS NOT NULL;
