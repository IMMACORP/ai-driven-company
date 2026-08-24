-- 003_workflows.sql
-- Core workflow registry + denormalized state for API

CREATE TABLE workflows (
    workflow_id       UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    thread_id         TEXT NOT NULL UNIQUE,
    company_name      TEXT NOT NULL,
    pipeline_status   pipeline_status NOT NULL DEFAULT 'discovered',
    current_node      agent_node NOT NULL DEFAULT 'ingest_lead',
    lead_temperature  lead_temperature,
    fit_score         SMALLINT CHECK (fit_score IS NULL OR (fit_score >= 0 AND fit_score <= 100)),
    pending_approval_type approval_type,
    source_platform   source_platform,
    raw_lead_id       TEXT,
    recommended_case_study_id case_study_id,
    -- Full LangGraph / API state mirror (ClientProfileObject)
    state_snapshot    JSONB NOT NULL DEFAULT '{}',
    is_interrupted    BOOLEAN NOT NULL DEFAULT FALSE,
    graph_version     TEXT NOT NULL DEFAULT 'Outbound B2B Sales Flow v2.6',
    archived_at       TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_workflows_pipeline_status ON workflows (pipeline_status);
CREATE INDEX idx_workflows_current_node ON workflows (current_node);
CREATE INDEX idx_workflows_updated_at ON workflows (updated_at DESC);
CREATE INDEX idx_workflows_company_name_trgm ON workflows USING gin (company_name gin_trgm_ops);
CREATE INDEX idx_workflows_pending_hitl ON workflows (pending_approval_type)
    WHERE pending_approval_type IS NOT NULL AND archived_at IS NULL;
CREATE INDEX idx_workflows_state_gin ON workflows USING gin (state_snapshot jsonb_path_ops);

-- Denormalized hot fields for fast list API (synced from state_snapshot via trigger/app)
COMMENT ON COLUMN workflows.state_snapshot IS 'ClientProfileObject JSON — source of truth for GET /workflows/{id}';
COMMENT ON COLUMN workflows.thread_id IS 'LangGraph configurable thread_id — equals workflow_id::text';

CREATE TABLE workflow_graph_steps (
    id              BIGSERIAL PRIMARY KEY,
    workflow_id     UUID NOT NULL REFERENCES workflows (workflow_id) ON DELETE CASCADE,
    node            agent_node NOT NULL,
    status          graph_step_status NOT NULL DEFAULT 'pending',
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    duration_ms     INTEGER,
    error_code      TEXT,
    error_message   TEXT,
    UNIQUE (workflow_id, node)
);

CREATE INDEX idx_graph_steps_workflow ON workflow_graph_steps (workflow_id, started_at);

CREATE TABLE workflow_events (
    id              BIGSERIAL PRIMARY KEY,
    workflow_id     UUID REFERENCES workflows (workflow_id) ON DELETE SET NULL,
    event_type      TEXT NOT NULL,
    payload         JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_workflow_events_workflow ON workflow_events (workflow_id, created_at DESC);
CREATE INDEX idx_workflow_events_type ON workflow_events (event_type, created_at DESC);

-- Auto-update updated_at
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_workflows_updated_at
    BEFORE UPDATE ON workflows
    FOR EACH ROW EXECUTE PROCEDURE set_updated_at();
