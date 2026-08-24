-- 020_company_investigation.sql
-- Chức năng "Điều tra" (Investigate): agent thu thập thông tin cần để chạy workflow
-- cho company được chọn từ internet (gBizINFO registry → crawl homepage → LLM extract).
-- Kết quả ghi trực tiếp vào record company (chỉ cập nhật company, KHÔNG tạo workflow).
--   enrichment          — bucket thông tin liên hệ/tín hiệu (homepage/email/vốn/nguồn...)
--   investigation_status — trạng thái điều tra per-company (FE poll hiển thị badge)

ALTER TABLE companies
    ADD COLUMN IF NOT EXISTS enrichment          JSONB NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS investigation_status TEXT,
    ADD COLUMN IF NOT EXISTS investigated_at      TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS investigation_error  TEXT;

-- CHECK ràng buộc giá trị hợp lệ (thêm riêng để idempotent với IF NOT EXISTS ở trên).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_companies_investigation_status'
    ) THEN
        ALTER TABLE companies ADD CONSTRAINT chk_companies_investigation_status
            CHECK (investigation_status IS NULL
                   OR investigation_status IN ('pending', 'running', 'done', 'failed'));
    END IF;
END $$;

-- Lọc nhanh các company đang điều tra (FE poll khi có pending/running).
CREATE INDEX IF NOT EXISTS idx_companies_investigation_status
    ON companies (investigation_status);
