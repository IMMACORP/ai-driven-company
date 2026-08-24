-- 011_planner_strategies.sql

CREATE TABLE IF NOT EXISTS planner_strategies (
    strategy_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    version INT NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'draft',
    config_json JSONB NOT NULL,
    created_by TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_planner_strategies_status ON planner_strategies (status);
CREATE INDEX IF NOT EXISTS idx_planner_strategies_created_at ON planner_strategies (created_at);
