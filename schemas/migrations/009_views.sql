-- 009_views.sql
-- Dashboard & API helper views

-- HITL pending queue (GET /approvals)
CREATE OR REPLACE VIEW v_pending_approvals AS
SELECT
    w.workflow_id,
    w.company_name,
    w.pending_approval_type AS approval_type,
    w.state_snapshot -> 'outreach' AS outreach,
    w.state_snapshot -> 'profile' AS profile_summary,
    w.state_snapshot -> 'proposal' AS proposal,
    COALESCE((w.state_snapshot -> 'outreach' ->> 'revision_count')::INT, 0) AS revision_count,
    w.updated_at AS requested_at
FROM workflows w
WHERE w.archived_at IS NULL
  AND w.pending_approval_type IS NOT NULL
  AND w.pipeline_status = 'pending_approval';

-- Agent stats today (GET /agents/stats) — simplified; app may aggregate workflow_events
CREATE OR REPLACE VIEW v_agent_output_today AS
SELECT
    payload ->> 'agent_name' AS agent_name,
    COUNT(*) FILTER (WHERE event_type = 'agent.completed') AS completed_count,
    MAX(created_at) FILTER (WHERE event_type = 'agent.started') AS last_started_at
FROM workflow_events
WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'Asia/Tokyo')
GROUP BY payload ->> 'agent_name';

-- KPI month-to-date
CREATE OR REPLACE VIEW v_kpi_mtd AS
SELECT
    COALESCE(SUM(hot_leads_count), 0) AS hot_leads_mtd,
    COALESCE(SUM(mails_sent), 0) AS mails_sent_mtd,
    COALESCE(SUM(api_cost_jpy), 0) AS api_cost_mtd
FROM kpi_daily_rollup
WHERE rollup_date >= date_trunc('month', CURRENT_DATE);

COMMENT ON VIEW v_pending_approvals IS 'Badge count Approvals (N) on nav';
