-- 024_companies_founded_year.sql
-- Năm thành lập (tiêu chí "thời gian thành lập" — [12-criteria-scan §1]).
-- Nguồn: gBizINFO date_of_establishment (設立年月日) → year; điều tra/profiler ghi vào đây.

ALTER TABLE companies ADD COLUMN IF NOT EXISTS founded_year INTEGER
    CHECK (founded_year IS NULL OR (founded_year >= 1800 AND founded_year <= 2100));
