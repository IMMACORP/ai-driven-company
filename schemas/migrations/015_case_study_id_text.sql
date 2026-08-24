-- 015_case_study_id_text.sql
-- Cho phép case study ID tùy chỉnh (CS-XXX) — Knowledge CRUD

DROP FUNCTION IF EXISTS search_case_study_chunks(vector, integer, case_study_id);

ALTER TABLE case_study_chunks
    DROP CONSTRAINT IF EXISTS case_study_chunks_case_study_id_fkey;

ALTER TABLE case_study_chunks
    ALTER COLUMN case_study_id TYPE TEXT USING case_study_id::text;

ALTER TABLE case_studies
    ALTER COLUMN id TYPE TEXT USING id::text;

ALTER TABLE case_study_chunks
    ADD CONSTRAINT case_study_chunks_case_study_id_fkey
    FOREIGN KEY (case_study_id) REFERENCES case_studies (id) ON DELETE CASCADE;

ALTER TABLE workflows
    ALTER COLUMN recommended_case_study_id TYPE TEXT USING recommended_case_study_id::text;

ALTER TABLE hot_keyword_groups
    ALTER COLUMN case_study_id TYPE TEXT USING case_study_id::text;

DROP TYPE IF EXISTS case_study_id;

ALTER TABLE case_studies
    ADD CONSTRAINT case_studies_id_format CHECK (id ~ '^CS-[0-9]{3}$');

CREATE OR REPLACE FUNCTION search_case_study_chunks(
    query_embedding vector(1024),
    match_count INT DEFAULT 3,
    filter_case_study_id TEXT DEFAULT NULL
)
RETURNS TABLE (
    chunk_id UUID,
    case_study_id TEXT,
    chunk_key TEXT,
    content TEXT,
    similarity FLOAT
)
LANGUAGE sql STABLE
AS $$
    SELECT
        c.id,
        c.case_study_id,
        c.chunk_key,
        c.content,
        1 - (c.embedding <=> query_embedding) AS similarity
    FROM case_study_chunks c
    WHERE c.embedding IS NOT NULL
      AND (filter_case_study_id IS NULL OR c.case_study_id = filter_case_study_id)
    ORDER BY c.embedding <=> query_embedding
    LIMIT match_count;
$$;

COMMENT ON FUNCTION search_case_study_chunks IS 'RAG top-k; filter_case_study_id = TEXT (post-015)';
