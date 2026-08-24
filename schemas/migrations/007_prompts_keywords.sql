-- 007_prompts_keywords.sql
-- Prompt Master + Senses hot keywords (03-agent-prompts)

CREATE TABLE prompts (
    prompt_key      TEXT PRIMARY KEY,
    description     TEXT,
    agent_name      TEXT NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE prompt_versions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    prompt_key      TEXT NOT NULL REFERENCES prompts (prompt_key) ON DELETE CASCADE,
    version_label   TEXT NOT NULL,
    content         TEXT NOT NULL,
    temperature     NUMERIC(3, 2),
    max_tokens      INTEGER,
    is_current      BOOLEAN NOT NULL DEFAULT FALSE,
    created_by      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (prompt_key, version_label)
);

CREATE UNIQUE INDEX idx_prompt_versions_current
    ON prompt_versions (prompt_key)
    WHERE is_current = TRUE;

CREATE TABLE hot_keyword_groups (
    id              TEXT PRIMARY KEY,
    case_study_id   case_study_id,
    description     TEXT NOT NULL,
    sort_order      SMALLINT NOT NULL DEFAULT 0
);

CREATE TABLE hot_keywords (
    id              BIGSERIAL PRIMARY KEY,
    group_id        TEXT NOT NULL REFERENCES hot_keyword_groups (id) ON DELETE CASCADE,
    keyword         TEXT NOT NULL,
    weight          SMALLINT NOT NULL DEFAULT 1,
    UNIQUE (group_id, keyword)
);

CREATE INDEX idx_hot_keywords_keyword ON hot_keywords USING gin (keyword gin_trgm_ops);

COMMENT ON TABLE hot_keyword_groups IS 'Maps to hot_keywords_cs001..cs004, hot_keywords_brand in 03-agent-prompts';
