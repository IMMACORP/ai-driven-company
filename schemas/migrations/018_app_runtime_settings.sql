-- Runtime toggles (adaptive thinking, …) — persist across workers/restart
CREATE TABLE IF NOT EXISTS app_runtime_settings (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL DEFAULT '{}',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
