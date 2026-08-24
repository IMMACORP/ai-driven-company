-- 012_planner_runs.sql

CREATE TABLE IF NOT EXISTS planner_runs (
    run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    strategy_id UUID NOT NULL REFERENCES planner_strategies(strategy_id),
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,
    metrics_json JSONB NOT NULL,
    baseline_json JSONB NULL,
    outcome TEXT NOT NULL DEFAULT 'review',
    recommendation TEXT NULL,
    notes TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_planner_runs_strategy_id ON planner_runs (strategy_id);
CREATE INDEX IF NOT EXISTS idx_planner_runs_created_at ON planner_runs (created_at);
