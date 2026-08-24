# Database Schema �? AI Revenue Squad

Thiết kế PostgreSQL + **pgvector** cho Sample Co AI Revenue Squad. Đồng bộ với:

- [02-agent-responsibility.md](../design-docs/agents/02-agent-responsibility.md) �? State Contract
- [05-agent-graph-flow.md](../design-docs/agents/05-agent-graph-flow.md) �? LangGraph checkpoints
- [06-agent-api-contract.md](../design-docs/agents/06-agent-api-contract.md) �? API queries
- [03-agent-prompts.md](../design-docs/agents/03-agent-prompts.md) �? Case Studies RAG

---

## Kiến trúc lưu trữ

**ERD & phân domain chi tiết:** [design-docs/data/07-database-schema.md](../design-docs/data/07-database-schema.md)

### Phân tầng dữ liệu

| Tầng            | Bảng                                                        | Mục đích                                                          |
| ----------------- | ------------------------------------------------------------- | --------------------------------------------------------------------- |
| **Graph runtime** | `workflows`, LangGraph `checkpoints*`                         | State + resume HITL                                                   |
| **RAG**           | `case_studies`, `case_study_chunks`                           | pgvector similarity ([03](../design-docs/agents/03-agent-prompts.md)) |
| **Knowledge**     | `prompts`, `prompt_versions`, `hot_keyword_*`                 | Prompt Master & Senses keywords                                       |
| **Audit**         | `workflow_events`, `tool_invocations`, `approval_submissions` | SSE, compliance                                                       |
| **Pools**         | `cold_leads_pool`, `nurture_leads_pool`                       | Lead không v�?o outbound                                             |
| **Ops**           | `senses_scan_jobs`, `kpi_daily_rollup`, `idempotency_keys`    | Cron, Dashboard KPI                                                   |
| **Planner**       | `planner_strategies`, `planner_runs`                          | Strategy metadata, PDCA run history                                   |

**LangGraph PostgresSaver** tự tạo bảng `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` khi backend khởi động �? không định nghĩa thủ công trong migrations (xem [005_langgraph_checkpoints.sql](./migrations/005_langgraph_checkpoints.sql)).

---

## Yêu cầu PostgreSQL

| Th�?nh phần | Version                                   |
| ------------- | ----------------------------------------- |
| PostgreSQL    | **16+**                                   |
| pgvector      | **0.7+**                                  |
| Extension     | `vector`, `pg_trgm` (search company name) |

**Docker (local):**

```yaml
image: pgvector/pgvector:pg16
```

---

## Embedding (pgvector)

| Thuộc tính | Giá tr�?                                   |
| ------------- | -------------------------------------------- |
| Model         | AWS Bedrock `amazon.titan-embed-text-v2:0`   |
| Dimensions    | **1024** (`vector(1024)`)                    |
| Distance      | Cosine (`<=>`) �? index `vector_cosine_ops` |
| Index         | **HNSW** (query RAG nhanh, dataset nh�?)    |

Đổi dimension �? migration mới + re-embed to�?n b�? chunks.

---

## Thư mục

```text
schemas/
├── README.md                 �? t�?i liệu n�?y
├── migrations/               �? chạy theo thứ tự s�?
�?   ├── 001_extensions.sql
�?   ├── 002_enums.sql
�?   ├── 003_workflows.sql
�?   ├── 004_leads_pools.sql
�?   ├── 005_langgraph_checkpoints.sql
�?   ├── 006_case_studies_rag.sql
�?   ├── 007_prompts_keywords.sql
�?   ├── 008_audit_ops.sql
�?   ├── 009_views.sql
�?   └── 010_rls_optional.sql
�?   └── 011_planner_strategies.sql
�?   └── 012_planner_runs.sql
└── seeders/
    ├── 001_case_studies.sql
    ├── 002_case_study_chunks.sql
    ├── 003_prompts.sql
    ├── 004_hot_keywords.sql
    └── README.md
```

---

## Chạy migrations

```bash
# Local �? từ repo root
export DATABASE_URL="postgresql://postgres:postgres@localhost:5432/ai_revenue"

for f in schemas/migrations/*.sql; do
  psql "$DATABASE_URL" -f "$f"
done

for f in schemas/seeders/00*.sql; do
  psql "$DATABASE_URL" -f "$f"
done
```

**Production:** Flyway / Alembic / `database/migrations/` symlink �? `schemas/migrations/`.

---

## Map bảng �? API / Graph

| Bảng                         | Consumer                                      |
| ------------------------------ | --------------------------------------------- |
| `workflows`                    | `GET /workflows`, list/filter                 |
| `workflows.state_snapshot`     | `GET /workflows/{id}` �? ClientProfileObject |
| `workflow_graph_steps`         | `GET /workflows/{id}/graph-history`           |
| `workflow_events`              | SSE backfill, Activity Feed                   |
| `approval_submissions`         | Idempotency `POST /approvals`                 |
| `case_study_chunks` + pgvector | `rag_search_case_studies`                     |
| `prompts` / `prompt_versions`  | Knowledge Base, LangGraph nodes               |
| `hot_keyword_*`                | Senses scan config                            |
| `senses_scan_jobs`             | `GET /agents/senses/scan/{job_id}`            |
| `kpi_daily_rollup`             | `GET /dashboard/kpi`                          |
| `lead_dedupe_index`            | MCP `dedupe_leads`                            |

---

## Quy ước naming

- PK workflow: `UUID` �? trùng LangGraph `thread_id`
- Timestamp: `TIMESTAMPTZ`, default `now()`
- JSON state: `state_snapshot JSONB NOT NULL DEFAULT '{}'` �? mirror [06 API schema](../design-docs/agents/06-agent-api-contract.md)
- Soft delete: `archived_at TIMESTAMPTZ NULL` trên `workflows`

---

## Tiếp theo

Checklist triển khai: [design-docs/README.md § Checklist](../design-docs/README.md#checklist-triển-khai).

1. Chạy migrations + seeders local ([§ Chạy migrations](#chạy-migrations))
2. Wire `AsyncPostgresSaver` + sync `workflows.state_snapshot` ([05-graph-flow](../design-docs/agents/05-agent-graph-flow.md))
3. Job embed chunks: Bedrock Titan �? `UPDATE case_study_chunks SET embedding = ...`

**Design docs:** [design-docs/README.md](../design-docs/README.md) · [data/07-database-schema.md](../design-docs/data/07-database-schema.md)
