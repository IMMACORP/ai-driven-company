-- 032_scan_job_stages.sql
-- Scan leads đổi mục tiêu: crawl → tạo COMPANY → điều tra web (không chấm điểm, không
-- tạo workflow). Job cần đếm riêng company tạo/điều tra + biết đang ở bước nào để
-- Console vẽ flow crawl → investigate → create workflow → hitl.
-- `workflows_spawned` giữ nguyên (Excel import vẫn spawn workflow).
ALTER TABLE senses_scan_jobs
    ADD COLUMN IF NOT EXISTS companies_created      INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS companies_investigated INTEGER NOT NULL DEFAULT 0,
    -- crawl | investigate | done — bước hiện tại của job (NULL = job cũ trước migration).
    ADD COLUMN IF NOT EXISTS stage                  TEXT;
