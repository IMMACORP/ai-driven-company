-- 013_compliance.sql
-- Compliance: suppression list, idempotent send ledger, consent/opt-out (09-security-compliance)

CREATE TYPE suppression_reason AS ENUM (
    'opted_out',
    'existing_customer',
    'competitor',
    'partner',
    'complaint',
    'manual_block',
    'recently_contacted',
    'bounced'
);

-- Do-not-contact theo 法人番号 (hoặc tên chuẩn hóa khi thiếu 法人番号)
CREATE TABLE suppression_list (
    id                      BIGSERIAL PRIMARY KEY,
    corporate_number        TEXT,
    company_name_normalized TEXT,
    reason                  suppression_reason NOT NULL,
    source                  TEXT,
    added_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX idx_suppression_corp ON suppression_list (corporate_number)
    WHERE corporate_number IS NOT NULL;
CREATE INDEX idx_suppression_name ON suppression_list (company_name_normalized)
    WHERE company_name_normalized IS NOT NULL;

COMMENT ON TABLE suppression_list IS 'Check ở ingest + compliance_guard (trước send)';

-- Idempotent exactly-once send ledger (key UNIQUE) — SMTP không tự dedup
CREATE TABLE send_log (
    idempotency_key  TEXT PRIMARY KEY,   -- corporate_number:campaign_id:sequence_step
    workflow_id      UUID REFERENCES workflows (workflow_id) ON DELETE SET NULL,
    corporate_number TEXT,
    to_email         TEXT,
    message_id       TEXT,
    status           TEXT NOT NULL DEFAULT 'sent',
    sent_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_send_log_workflow ON send_log (workflow_id);
CREATE INDEX idx_send_log_message_id ON send_log (message_id);

-- Cơ sở liên hệ + opt-out token (特電法 List-Unsubscribe → /compliance/opt-out/{token})
CREATE TABLE consent_records (
    token            TEXT PRIMARY KEY,
    workflow_id      UUID REFERENCES workflows (workflow_id) ON DELETE SET NULL,
    corporate_number TEXT,
    email            TEXT,
    consent_basis    TEXT,
    opted_out_at     TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_consent_corp ON consent_records (corporate_number);
