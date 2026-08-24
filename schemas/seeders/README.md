# Seeders

Chạy **sau** toàn bộ `migrations/`.

## Thứ tự

| File | Nội dung |
| ---- | -------- |
| `001_case_studies.sql` | 4 導入実績 metadata (CS-001..004) |
| `002_case_study_chunks.sql` | RAG chunks — **embedding NULL** |
| `003_prompts.sql` | Prompt keys + v1 stubs |
| `004_hot_keywords.sql` | Keyword groups + integration_configs |

## Embed job (pgvector)

Sau seed chunks, chạy job backend để điền `embedding`:

```bash
cd backend && uv run python scripts/seed_case_studies.py   # nếu text bị lỗi encoding (Windows psql)
cd backend && uv run python scripts/embed_case_studies.py
```

Sau migrate `015_case_study_id_text.sql` (cho phép ID `CS-XXX` tùy chỉnh), dùng UI **Knowledge → Case Studies** hoặc API CRUD.

Verify:

```sql
SELECT case_study_id, chunk_key,
       embedding IS NOT NULL AS has_embedding
FROM case_study_chunks
ORDER BY case_study_id, chunk_key;
```

Test RAG:

```sql
-- Replace with actual query vector from Titan
SELECT * FROM search_case_study_chunks(
    (SELECT embedding FROM case_study_chunks WHERE chunk_key = 'full' AND case_study_id = 'CS-003'),
    3,
    NULL
);
```
