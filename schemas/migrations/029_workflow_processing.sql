-- 029_workflow_processing.sql
-- Trạng thái XỬ LÝ NỀN của workflow sau khi reviewer bấm duyệt/từ chối ở màn HITL.
--
-- API /approvals trả 'accepted' ngay rồi chạy graph ở nền (LLM viết lại mail / gửi SMTP),
-- nên giữa lúc đó `pipeline_status` vẫn là 'pending_approval' (giá trị cũ) → nhìn màn hình
-- không phân biệt được "chờ người duyệt" và "AI đang viết lại". Cột này là cờ nền, tách
-- khỏi pipeline_status (do graph state suy ra) để không đụng enum/luồng graph.
--
--   NULL        → không có việc nền
--   'rewriting' → reviewer đã reject, keigo_copywriter đang viết lại
--   'sending'   → reviewer đã duyệt/sửa, compliance + outbound đang gửi
--   'failed'    → job nền lỗi (processing_error giữ thông điệp)

ALTER TABLE workflows
    ADD COLUMN IF NOT EXISTS processing_status     TEXT,
    ADD COLUMN IF NOT EXISTS processing_started_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS processing_error      TEXT;

CREATE INDEX IF NOT EXISTS idx_workflows_processing
    ON workflows (processing_status)
    WHERE processing_status IS NOT NULL;
