-- 027_companies_extra_fields.sql
-- Bổ sung các trường thông tin công ty nhập/điều chỉnh tay ở màn chi tiết:
--   website, LinkedIn, AI Readiness Score, DX Maturity, Recommended Service,
--   Last News, Follow-up Status, Next Action, Meeting Probability.
-- Các trường này KHÔNG bị reducer sync workflow ghi đè (chỉ sửa tay ở /companies/{id}).

ALTER TABLE companies ADD COLUMN IF NOT EXISTS website              TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS linkedin_url         TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS ai_readiness_score   SMALLINT
    CHECK (ai_readiness_score IS NULL OR (ai_readiness_score >= 0 AND ai_readiness_score <= 100));
ALTER TABLE companies ADD COLUMN IF NOT EXISTS dx_maturity          TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS recommended_service  TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS last_news            TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS followup_status      TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS next_action          TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS meeting_probability  SMALLINT
    CHECK (meeting_probability IS NULL OR (meeting_probability >= 0 AND meeting_probability <= 100));
