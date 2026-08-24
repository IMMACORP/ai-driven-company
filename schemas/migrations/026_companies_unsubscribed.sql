-- 026_companies_unsubscribed.sql
-- Trạng thái 配信停止 (unsubscribe) hiển thị ở màn công ty. Set khi khách bấm link
-- hủy nhận ở footer email (opt-out) hoặc khi send bị chặn do suppression.
ALTER TABLE companies ADD COLUMN IF NOT EXISTS unsubscribed_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_companies_unsubscribed ON companies (unsubscribed_at)
    WHERE unsubscribed_at IS NOT NULL;
