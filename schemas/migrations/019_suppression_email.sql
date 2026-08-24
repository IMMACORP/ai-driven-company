-- 019_suppression_email.sql
-- Blacklist theo EMAIL cho unsubscribe (配信停止). Bổ sung cột email_normalized
-- vào suppression_list + unique index (partial) để chặn gửi lại theo email.

ALTER TABLE suppression_list ADD COLUMN IF NOT EXISTS email_normalized text;

CREATE UNIQUE INDEX IF NOT EXISTS idx_suppression_email
    ON suppression_list (email_normalized) WHERE email_normalized IS NOT NULL;
