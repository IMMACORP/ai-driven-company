-- 008_audit_ops.sql
-- HITL audit, tool invocations, jobs, KPI, idempotency

CREATE TABLE approval_submissions (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    workflow_id         UUID NOT NULL REFERENCES workflows (workflow_id) ON DELETE CASCADE,
    approval_type       approval_type NOT NULL,
    decision            approval_decision NOT NULL,
    approval_version    INTEGER NOT NULL,
    reviewer_notes      TEXT,
    edited_content      JSONB,
    idempotency_key     TEXT UNIQUE,
    submitted_by        TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_approval_workflow ON approval_submissions (workflow_id, created_at DESC);

CREATE TABLE tool_invocations (
    id              BIGSERIAL PRIMARY KEY,
    workflow_id     UUID REFERENCES workflows (workflow_id) ON DELETE SET NULL,
    tool_name       TEXT NOT NULL,
    mcp_server      TEXT,
    input_hash      TEXT NOT NULL,
    output_hash     TEXT,
    success         BOOLEAN NOT NULL,
    duration_ms     INTEGER,
    error_code      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_tool_invocations_workflow ON tool_invocations (workflow_id, created_at DESC);
CREATE INDEX idx_tool_invocations_tool ON tool_invocations (tool_name, created_at DESC);

CREATE TABLE idempotency_keys (
    key             TEXT PRIMARY KEY,
    response_body   JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at      TIMESTAMPTZ NOT NULL DEFAULT (now() + INTERVAL '24 hours')
);

CREATE INDEX idx_idempotency_expires ON idempotency_keys (expires_at);

CREATE TABLE senses_scan_jobs (
    job_id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    status              scan_job_status NOT NULL DEFAULT 'pending',
    platforms           TEXT[] NOT NULL DEFAULT '{}',
    keywords_used       TEXT[] NOT NULL DEFAULT '{}',
    since_at            TIMESTAMPTZ,
    leads_found         INTEGER NOT NULL DEFAULT 0,
    workflows_spawned   INTEGER NOT NULL DEFAULT 0,
    error_message       TEXT,
    started_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE kpi_daily_rollup (
    rollup_date         DATE PRIMARY KEY,
    hot_leads_count     INTEGER NOT NULL DEFAULT 0,
    workflows_created   INTEGER NOT NULL DEFAULT 0,
    mails_sent          INTEGER NOT NULL DEFAULT 0,
    mails_approved      INTEGER NOT NULL DEFAULT 0,
    proposals_generated INTEGER NOT NULL DEFAULT 0,
    conversion_rate     NUMERIC(5, 2),
    pipeline_revenue_jpy BIGINT NOT NULL DEFAULT 0,
    api_cost_jpy        BIGINT NOT NULL DEFAULT 0,
    token_usage         JSONB NOT NULL DEFAULT '{}',
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE integration_configs (
    integration_key     TEXT PRIMARY KEY,
    display_name        TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'unknown' CHECK (status IN (
        'ok', 'degraded', 'error', 'unknown'
    )),
    config_json         JSONB NOT NULL DEFAULT '{}',
    secret_ref          TEXT,
    last_checked_at     TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_integration_configs_updated_at
    BEFORE UPDATE ON integration_configs
    FOR EACH ROW EXECUTE PROCEDURE set_updated_at();

COMMENT ON TABLE integration_configs IS 'MCP Integrations Dashboard — secrets in AWS SM, not in config_json';
