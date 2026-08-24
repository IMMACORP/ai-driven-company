-- 014_observability.sql
-- Tracing mức node + cost rollup + prompt eval (08-observability)

CREATE TABLE node_traces (
    id              BIGSERIAL PRIMARY KEY,
    workflow_id     UUID REFERENCES workflows (workflow_id) ON DELETE SET NULL,
    node            TEXT NOT NULL,
    model           TEXT,
    tokens_in       INTEGER NOT NULL DEFAULT 0,
    tokens_out      INTEGER NOT NULL DEFAULT 0,
    cost_jpy        NUMERIC(12, 4) NOT NULL DEFAULT 0,
    latency_ms      INTEGER,
    status          TEXT NOT NULL DEFAULT 'ok',
    detail          JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_node_traces_workflow ON node_traces (workflow_id, created_at);
CREATE INDEX idx_node_traces_created ON node_traces (created_at DESC);

-- Chi phí theo ngày × model × agent (cost circuit breaker đọc tổng/ngày)
CREATE TABLE cost_daily_rollup (
    rollup_date     DATE NOT NULL,
    model           TEXT NOT NULL,
    agent           TEXT NOT NULL,
    calls           INTEGER NOT NULL DEFAULT 0,
    tokens_in       BIGINT NOT NULL DEFAULT 0,
    tokens_out      BIGINT NOT NULL DEFAULT 0,
    cost_jpy        NUMERIC(14, 4) NOT NULL DEFAULT 0,
    PRIMARY KEY (rollup_date, model, agent)
);

CREATE INDEX idx_cost_rollup_date ON cost_daily_rollup (rollup_date DESC);

-- Prompt-regression eval (chặn promote nếu điểm tụt)
CREATE TABLE prompt_eval_runs (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    prompt_key      TEXT NOT NULL,
    version_label   TEXT NOT NULL,
    score           NUMERIC(5, 2),
    baseline_score  NUMERIC(5, 2),
    passed          BOOLEAN NOT NULL DEFAULT FALSE,
    details         JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_prompt_eval_key ON prompt_eval_runs (prompt_key, created_at DESC);
