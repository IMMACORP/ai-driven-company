-- 025_scan_cancelled.sql
-- Trạng thái 'cancelled' cho scan job (dừng khi đang chạy — [12-criteria-scan]).
ALTER TYPE scan_job_status ADD VALUE IF NOT EXISTS 'cancelled';
