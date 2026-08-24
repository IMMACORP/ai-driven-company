-- 005_langgraph_checkpoints.sql
--
-- LangGraph AsyncPostgresSaver tự tạo và migrate các bảng runtime:
--   checkpoints, checkpoint_blobs, checkpoint_writes (schema LangGraph 0.2+)
--
-- Không CREATE TABLE thủ công ở đây — chỉ metadata + helper view.
-- Backend: PostgresSaver.from_conn_string(DATABASE_URL) on startup.
--
-- Quy ước: thread_id = workflows.thread_id = workflows.workflow_id::text

COMMENT ON TABLE workflows IS 'App registry; LangGraph checkpoints reference thread_id';

-- View: join workflow với trạng thái interrupt (app-layer)
CREATE OR REPLACE VIEW v_workflows_active AS
SELECT
    w.workflow_id,
    w.company_name,
    w.pipeline_status,
    w.current_node,
    w.pending_approval_type,
    w.is_interrupted,
    w.lead_temperature,
    w.fit_score,
    w.updated_at
FROM workflows w
WHERE w.archived_at IS NULL
  AND w.pipeline_status NOT IN ('closed', 'archived');

COMMENT ON VIEW v_workflows_active IS 'Dashboard list — excludes archived/closed';
