-- 001_extensions.sql
-- PostgreSQL extensions required by AI Revenue Squad

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

COMMENT ON EXTENSION vector IS 'pgvector — RAG embeddings for case_study_chunks (Titan v2, 1024-dim)';
