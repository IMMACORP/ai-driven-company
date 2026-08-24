-- 002_enums.sql
-- Shared enums — mirror frontend/src/types and 06-agent-api-contract

CREATE TYPE pipeline_status AS ENUM (
    'discovered',
    'profiled',
    'drafted',
    'pending_approval',
    'sent',
    'awaiting_reply',
    'interested',
    'proposal_ready',
    'closed',
    'archived',
    'nurturing',
    'nurturing_followup',   -- [09-engagement-engine]
    'escalated'
);

CREATE TYPE agent_node AS ENUM (
    'ingest_lead',
    'senses_structurer',
    'planner',
    'profiler',
    'keigo_copywriter',
    'critic_gate',           -- [08-trust-and-autonomy]
    'hitl_mail_gate',
    'compliance_guard',      -- [09-security-compliance]
    'outbound_sender',
    'wait_response',
    'followup_scheduler',    -- [09-engagement-engine]
    'conversation_handler',  -- [09-engagement-engine]
    'pitch_architect',
    'hitl_proposal_gate',
    'notify_closer',
    'cold_pool',
    'nurture_pool',
    'archive',
    'human_escalation'
);

CREATE TYPE lead_temperature AS ENUM ('cold', 'warm', 'hot');

-- houjin / excel = P1 nguồn FREE ([11-lead-sources]); proni/saleshub = P2+
CREATE TYPE source_platform AS ENUM (
    'houjin',
    'excel',
    'proni',
    'saleshub',
    'linkedin',
    'web',
    'manual'
);

CREATE TYPE mail_approval_status AS ENUM (
    'pending',
    'approved',
    'rejected',
    'edited'
);

CREATE TYPE proposal_approval_status AS ENUM (
    'pending',
    'approved',
    'rejected'
);

CREATE TYPE case_study_id AS ENUM ('CS-001', 'CS-002', 'CS-003', 'CS-004');

CREATE TYPE approval_type AS ENUM ('mail', 'proposal');

CREATE TYPE approval_decision AS ENUM ('approved', 'rejected', 'edited');

CREATE TYPE graph_step_status AS ENUM (
    'pending',
    'running',
    'completed',
    'paused',
    'failed'
);

CREATE TYPE scan_job_status AS ENUM (
    'pending',
    'running',
    'completed',
    'failed'
);
