-- 006_case_studies_rag.sql
-- Case Study catalog + pgvector RAG chunks (03-agent-prompts CS-001..004)

CREATE TABLE case_studies (
    id                  case_study_id PRIMARY KEY,
    title_ja            TEXT NOT NULL,
    title_vi            TEXT,
    hook_message        TEXT NOT NULL,
    pain_signals        TEXT[] NOT NULL DEFAULT '{}',
    solution_summary    TEXT NOT NULL,
    roi_metrics         JSONB NOT NULL DEFAULT '{}',
    poc_hook            TEXT NOT NULL,
    keigo_hook          TEXT NOT NULL,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_case_studies_updated_at
    BEFORE UPDATE ON case_studies
    FOR EACH ROW EXECUTE PROCEDURE set_updated_at();

COMMENT ON TABLE case_studies IS '4 導入実績 — metadata; chunks hold embeddable text';
COMMENT ON COLUMN case_studies.roi_metrics IS 'e.g. {"payback_years":1,"revenue_up_pct":30}';

-- RAG chunks: one case study → multiple chunks (背景, 提案, 成果, hook)
CREATE TABLE case_study_chunks (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    case_study_id       case_study_id NOT NULL REFERENCES case_studies (id) ON DELETE CASCADE,
    chunk_key           TEXT NOT NULL,
    chunk_type          TEXT NOT NULL CHECK (chunk_type IN (
        'overview', 'background', 'solution', 'roi', 'poc_hook', 'keigo_hook', 'full'
    )),
    content             TEXT NOT NULL,
    content_tokens      INTEGER,
    metadata            JSONB NOT NULL DEFAULT '{}',
    -- AWS Bedrock Titan Embed Text v2
    embedding           vector(1024),
    embedding_model     TEXT NOT NULL DEFAULT 'amazon.titan-embed-text-v2:0',
    embedded_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (case_study_id, chunk_key)
);

CREATE INDEX idx_chunks_case_study ON case_study_chunks (case_study_id);

-- HNSW index for cosine similarity (RAG top-k)
CREATE INDEX idx_chunks_embedding_hnsw ON case_study_chunks
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

COMMENT ON INDEX idx_chunks_embedding_hnsw IS 'rag_search_case_studies: ORDER BY embedding <=> query_vec LIMIT k';

-- Hybrid search helper: filter by case_study_id then vector rank
CREATE OR REPLACE FUNCTION search_case_study_chunks(
    query_embedding vector(1024),
    match_count INT DEFAULT 3,
    filter_case_study_id case_study_id DEFAULT NULL
)
RETURNS TABLE (
    chunk_id UUID,
    case_study_id case_study_id,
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

COMMENT ON FUNCTION search_case_study_chunks IS 'Called from backend/app/tools/internal/rag.py';
