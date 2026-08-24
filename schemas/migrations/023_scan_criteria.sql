-- 023_scan_criteria.sql
-- Bộ tiêu chí quét lead từ internet — "tri thức" quản lý được (mirror prompts).
-- [12-criteria-scan.md]. Master + versions + is_current (như prompts/prompt_versions):
-- Knowledge UI sửa → tạo version mới → repo cache invalidate → scan/prefilter đọc bản mới.

CREATE TABLE IF NOT EXISTS scan_criteria (
    criteria_key    TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    description     TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS scan_criteria_versions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    criteria_key    TEXT NOT NULL REFERENCES scan_criteria (criteria_key) ON DELETE CASCADE,
    version_label   TEXT NOT NULL,
    config          JSONB NOT NULL,
    is_current      BOOLEAN NOT NULL DEFAULT FALSE,
    created_by      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (criteria_key, version_label)
);

-- Chỉ 1 version is_current cho mỗi criteria_key (giống idx_prompt_versions_current).
CREATE UNIQUE INDEX IF NOT EXISTS idx_scan_criteria_versions_current
    ON scan_criteria_versions (criteria_key)
    WHERE is_current = TRUE;

COMMENT ON TABLE scan_criteria IS 'ICP/scan criteria master — tunable trên /knowledge như Prompt Master ([12-criteria-scan])';
