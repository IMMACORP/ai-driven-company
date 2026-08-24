-- 021_app_logs.sql
-- Lưu log lỗi/cảnh báo cấp ứng dụng vào DB để hiển thị ở màn Audit logs.
-- Nguồn: logging handler (app.core.log_capture) bắt WARNING+ của "ai_revenue.*"
-- và ERROR+ toàn cục (gồm exception/HTTP 5xx do uvicorn log). Trước đây các log này
-- chỉ ra stdout → không truy vấn/hiển thị được.

CREATE TABLE IF NOT EXISTS app_logs (
    id          BIGSERIAL PRIMARY KEY,
    level       TEXT NOT NULL,                 -- WARNING | ERROR | CRITICAL
    logger      TEXT,                          -- tên logger (vd ai_revenue.smtp)
    message     TEXT NOT NULL,
    source      TEXT,                          -- module:func:lineno
    workflow_id UUID,                          -- best-effort (thường NULL)
    detail      JSONB NOT NULL DEFAULT '{}',   -- {exc_type, traceback}
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_app_logs_created ON app_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_app_logs_level ON app_logs (level);
