-- 028_backfill_cold_temperature.sql
-- Đồng bộ nhóm nhiệt độ với fit_score: fit_score < 60 → 'cold'
-- (hot ≥80 / warm 60–79 / cold <60 — classify_temperature ở profiler).
--
-- Data cũ tạo dưới logic 'forward-only' (chỉ NÂNG lên hot khi fit≥80, không HẠ
-- xuống cold) nên còn để 'warm' dù fit<60. Code hiện tại đã phân loại đủ 3 nhóm →
-- đây là backfill 1 lần cho data cũ. Idempotent (chạy lại không đổi gì thêm).

-- 1) Cột companies — nhóm cold/warm/hot ở màn Công ty
UPDATE companies
   SET lead_temperature = 'cold'
 WHERE fit_score IS NOT NULL AND fit_score < 60
   AND lead_temperature IS DISTINCT FROM 'cold'::lead_temperature;

-- 2) Cột workflows — nhóm/filter ở màn Workflow
UPDATE workflows
   SET lead_temperature = 'cold'
 WHERE fit_score IS NOT NULL AND fit_score < 60
   AND lead_temperature IS DISTINCT FROM 'cold'::lead_temperature;

-- 3) Mirror state_snapshot.discovery.lead_temperature → tránh re-sync (_derive) đảo
--    lại cột về 'warm' từ state cũ. Chỉ set khi discovery là object & chưa 'cold'.
UPDATE workflows
   SET state_snapshot = jsonb_set(state_snapshot, '{discovery,lead_temperature}', '"cold"', true)
 WHERE fit_score IS NOT NULL AND fit_score < 60
   AND jsonb_typeof(state_snapshot->'discovery') = 'object'
   AND state_snapshot->'discovery'->>'lead_temperature' IS DISTINCT FROM 'cold';
