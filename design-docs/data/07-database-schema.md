# Database Schema (Design Reference)

Tài liệu **tham chiếu thiết kế** lược đồ PostgreSQL + pgvector cho AI Revenue Squad. **SQL nguồn sự thật (source of truth):** [`schemas/`](../../schemas/) — migrations & seeders.

Đồng bộ: [02-agent-responsibility.md](../agents/02-agent-responsibility.md) (State), [03-agent-prompts.md](../agents/03-agent-prompts.md) (RAG content), [05-agent-graph-flow.md](../agents/05-agent-graph-flow.md) (checkpoints), [06-agent-api-contract.md](../agents/06-agent-api-contract.md) (queries), [07-deployment.md](../07-deployment.md) (RDS, migrate).

---

## Mục đích

| Đọc ở đây | Chạy SQL ở |
| ---------- | ---------- |
| ERD, phân domain, cột chính, quy tắc sync | [`schemas/migrations/`](../../schemas/migrations/) |
| Map bảng ↔ Agent / API | [`schemas/README.md`](../../schemas/README.md) |
| Seed CS-001..004 | [`schemas/seeders/`](../../schemas/seeders/) |

---

## Yêu cầu kỹ thuật

| Thành phần | Version |
| ---------- | ------- |
| PostgreSQL | 16+ |
| pgvector | 0.7+ |
| Extensions | `vector`, `pg_trgm`, `uuid-ossp`, `pgcrypto` |

Image local/prod: `pgvector/pgvector:pg16` — xem [07-deployment.md](../07-deployment.md).

---

## ERD tổng thể

```mermaid
erDiagram
    workflows ||--o{ workflow_graph_steps : tracks
    workflows ||--o{ workflow_events : emits
    workflows ||--o{ approval_submissions : hitl
    workflows ||--o{ tool_invocations : audit
    workflows ||--o{ nurture_leads_pool : nurture
    workflows ||--o| lead_dedupe_index : dedupe

    case_studies ||--o{ case_study_chunks : embeds
    prompts ||--o{ prompt_versions : versions
    hot_keyword_groups ||--o{ hot_keywords : contains

    workflows {
        uuid workflow_id PK
        text thread_id UK
        jsonb state_snapshot
        enum pipeline_status
        enum current_node
        timestamptz archived_at
    }

    case_study_chunks {
        uuid id PK
        enum case_study_id FK
        vector_1024 embedding
    }

    lead_dedupe_index {
        enum source_platform
        text raw_lead_id UK
    }
```

**Ngoài migrations app:** LangGraph tạo `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` khi backend gọi `PostgresSaver.setup()` — không sửa tay.

---

## Phân domain

```mermaid
flowchart TB
    subgraph Runtime [Graph runtime]
        W[workflows]
        GS[workflow_graph_steps]
        WE[workflow_events]
        LG[checkpoints LangGraph]
    end

    subgraph RAG [RAG pgvector]
        CS[case_studies]
        CSC[case_study_chunks]
    end

    subgraph Knowledge [Knowledge Base]
        PR[prompts]
        PV[prompt_versions]
        HK[hot_keyword_groups / hot_keywords]
    end

    subgraph Leads [Lead pools]
        LD[lead_dedupe_index]
        CL[cold_leads_pool]
        NL[nurture_leads_pool]
    end

    subgraph Ops [Ops and audit]
        AS[approval_submissions]
        TI[tool_invocations]
        IK[idempotency_keys]
        SSJ[senses_scan_jobs]
        KPI[kpi_daily_rollup]
        IC[integration_configs]
    end

    W --> GS
    W --> WE
    W --> LG
    CS --> CSC
    PR --> PV
```

---

## PostgreSQL ENUM types

Định nghĩa: [`schemas/migrations/002_enums.sql`](../../schemas/migrations/002_enums.sql)

| Enum | Giá trị (tóm tắt) | Dùng ở |
| ---- | ----------------- | ------ |
| `pipeline_status` | discovered → closed, archived, nurturing, **nurturing_followup**, escalated | `workflows` |
| `agent_node` | ingest_lead … human_escalation + **planner, critic_gate, compliance_guard, followup_scheduler, conversation_handler** | `workflows`, `workflow_graph_steps` |
| `lead_temperature` | cold, warm, hot | `workflows`, discovery |
| `source_platform` | **houjin, excel** (P1 free), proni, saleshub, linkedin, web, manual | dedupe, discovery ([11-lead-sources](../agents/11-lead-sources.md)) |
| `case_study_id` | CS-001 … CS-004 | case studies, workflows |
| `mail_approval_status` | pending, approved, rejected, edited | `state_snapshot.approvals` |
| `approval_type` | mail, proposal | HITL queue |
| `graph_step_status` | pending, running, completed, paused, failed | graph visualizer |
| `gate_status` | pass, block, needs_human | Critic Gate ([08](../agents/08-trust-and-autonomy.md)) |
| `risk_tier` | high, medium, low | autonomy |
| `reject_reason` | wrong_fact … other (9) | approvals taxonomy |
| `intent` | interested … ooo_autoreply (9) | conversation ([09](../agents/09-engagement-engine.md)) |
| `booking_status` | none, proposed, confirmed, declined | conversation |
| `channel` | platform_message, email | execution/compliance |
| `suppression_reason` | opted_out … recently_contacted (7) | suppression_list ([09-sec](../09-security-compliance.md)) |
| `outcome_stage` | sent, replied, meeting_booked, proposal_sent, won, lost | outcomes ([10](../agents/10-learning-flywheel.md)) |

---

## Bảng chi tiết

### 1. `workflows` — Hub trung tâm

Migration: [`003_workflows.sql`](../../schemas/migrations/003_workflows.sql)

| Cột | Kiểu | Mô tả |
| --- | ---- | ----- |
| `workflow_id` | UUID PK | = LangGraph `thread_id` (string) |
| `thread_id` | TEXT UNIQUE | Configurable thread LangGraph |
| `company_name` | TEXT | Denormalized — list API |
| `pipeline_status` | enum | Máy trạng thái funnel |
| `current_node` | enum | Node đang chạy / paused |
| `lead_temperature` | enum | hot/warm/cold |
| `fit_score` | SMALLINT 0–100 | Từ Profiler |
| `pending_approval_type` | enum | mail / proposal — badge HITL |
| `recommended_case_study_id` | enum | CS-001..004 |
| **`state_snapshot`** | **JSONB** | **ClientProfileObject đầy đủ** |
| `is_interrupted` | BOOLEAN | HITL / wait_response |
| `archived_at` | TIMESTAMPTZ | Soft delete |
| `graph_version` | TEXT | `Outbound B2B Sales Flow v2.6` |

**Index quan trọng:** `pipeline_status`, `updated_at DESC`, GIN `company_name` (trgm), partial index HITL pending, GIN `state_snapshot`.

#### Cấu trúc `state_snapshot` (JSONB)

Mirror [02-agent-responsibility.md § State Contract](../agents/02-agent-responsibility.md):

```json
{
  "workflow_id": "uuid",
  "thread_id": "uuid",
  "current_node": "keigo_copywriter",
  "pipeline_status": "drafted",
  "discovery": { "source_platform", "raw_lead_id", "company_name", "pain_points_raw", ... },
  "profile": { "fit_score", "recommended_package", "recommended_case_study_id", ... },
  "outreach": { "pitch_mail_draft", "subject_line", "referenced_case_study_id", ... },
  "approvals": { "mail_status", "mail_reviewer_notes", "proposal_status", ... },
  "proposal": { "slide_deck_path", "embedded_case_studies", ... },
  "execution": { "sent_at", "customer_response", ... }
}
```

**Quy tắc sync (app layer):**

1. LangGraph node ghi namespace của mình vào checkpoint **và** patch `workflows.state_snapshot`
2. Denormalized columns (`company_name`, `pipeline_status`, …) cập nhật cùng lúc — phục vụ `GET /workflows` filter nhanh
3. `GET /workflows/{id}` đọc `state_snapshot` — không parse checkpoint blob

---

### 2. `workflow_graph_steps` — Workflow Monitor

| Cột | Mô tả |
| --- | ----- |
| `workflow_id` + `node` | UNIQUE — 1 row / node / workflow |
| `status` | pending / running / completed / paused / failed |
| `started_at`, `completed_at`, `duration_ms` | Visualizer timeline |
| `error_code`, `error_message` | Node failure |

API: `GET /workflows/{id}/graph-history` ([06](../agents/06-agent-api-contract.md)).

---

### 3. `workflow_events` — SSE & Activity Feed

| Cột | Mô tả |
| --- | ----- |
| `event_type` | `agent.completed`, `hitl.requested`, … |
| `payload` | JSONB — workflow_id, agent_name, preview, … |
| `created_at` | Thứ tự feed |

Append-only; SSE live + backfill từ bảng này.

---

### 4. RAG — `case_studies` + `case_study_chunks`

Migration: [`006_case_studies_rag.sql`](../../schemas/migrations/006_case_studies_rag.sql)

#### `case_studies` (4 rows seed)

| Cột | Mô tả |
| --- | ----- |
| `id` | CS-001 … CS-004 |
| `title_ja`, `title_vi` | Tên 導入実績 |
| `hook_message`, `poc_hook`, `keigo_hook` | Sales copy |
| `pain_signals` | TEXT[] — map Senses keywords |
| `roi_metrics` | JSONB — số liệu ROI ([03](../agents/03-agent-prompts.md)) |

#### `case_study_chunks` + pgvector

| Cột | Mô tả |
| --- | ----- |
| `chunk_key` | background, solution, roi, full, … |
| `content` | Text embed |
| **`embedding`** | **`vector(1024)`** — Titan Embed v2 |
| `embedded_at` | NULL cho đến khi chạy embed job |

**Index:** HNSW cosine — `idx_chunks_embedding_hnsw`

**Function:** `search_case_study_chunks(query_embedding, match_count, filter_case_study_id)`  
Consumer: `rag_search_case_studies` ([04](../agents/04-agent-tools-mcp.md))

```sql
-- Ví dụ RAG query
SELECT * FROM search_case_study_chunks($1::vector(1024), 3, NULL);
```

---

### 5. Knowledge — prompts & keywords

Migration: [`007_prompts_keywords.sql`](../../schemas/migrations/007_prompts_keywords.sql)

| Bảng | Mô tả |
| ---- | ----- |
| `prompts` | `prompt_key` — ví dụ `prompts.keigo.system_v1` |
| `prompt_versions` | Nội dung + temperature; `is_current` partial unique |
| `hot_keyword_groups` | Map CS-001..004 + brand |
| `hot_keywords` | Keyword + weight → Senses scan |

Dashboard Knowledge Base CRUD → các bảng này ([UI/control-dashboard.md](../UI/control-dashboard.md)).

---

### 6. Lead pools

Migration: [`004_leads_pools.sql`](../../schemas/migrations/004_leads_pools.sql)

| Bảng | Khi ghi | Node routing |
| ---- | ------- | ------------ |
| `lead_dedupe_index` | Senses dedupe | UNIQUE (platform, raw_lead_id) + index `corporate_number` (法人番号 — canonical chống double-contact, [09-sec](../09-security-compliance.md)) |
| `cold_leads_pool` | cold lead | `route_after_discovery` → cold |
| `nurture_leads_pool` | 40 ≤ fit < 60 | `route_after_profiler` → nurture |

---

### 7. Audit & operations

Migration: [`008_audit_ops.sql`](../../schemas/migrations/008_audit_ops.sql)

| Bảng | Mô tả |
| ---- | ----- |
| `approval_submissions` | Lịch sử HITL + `idempotency_key` UNIQUE |
| `tool_invocations` | MCP audit — tool_name, duration_ms |
| `idempotency_keys` | Cache response 24h — POST /approvals |
| `senses_scan_jobs` | Batch scan status — cron 15 phút |
| `kpi_daily_rollup` | Dashboard KPI theo ngày |
| `integration_configs` | MCP Integrations health (secret_ref → SM) |

---

### 8. Lớp cơ bắp thực chiến

Bảng cho các lớp niềm tin / tiếp cận / học hỏi / tuân thủ / observability. Chi tiết thiết kế ở doc tương ứng.

| Bảng | Mô tả | Doc |
| ---- | ----- | --- |
| `planner_strategies` | Strategy config (status, config_json) | [07-planner](../agents/07-planner.md) |
| `planner_runs` | Run metrics + outcome + recommendation | [07-planner](../agents/07-planner.md) |
| `prompt_eval_runs` | Kết quả prompt-regression eval (gắn `prompt_key`+version) | [08](../agents/08-trust-and-autonomy.md) |
| `suppression_list` | `corporate_number` + `suppression_reason` | [09-sec](../09-security-compliance.md) |
| `consent_records` | Cơ sở liên hệ / opt-out (特電法) + timestamp | [09-sec](../09-security-compliance.md) |
| `send_log` | Idempotency ledger — key UNIQUE `corp:campaign:step` | [09-sec](../09-security-compliance.md) |
| `outcomes` | Append-only mọi mốc funnel + `segment_key` | [10](../agents/10-learning-flywheel.md) |
| `win_examples` | Mail/đối thoại thắng + `embedding vector(1024)` (Win-RAG) | [10](../agents/10-learning-flywheel.md) |
| `bandit_arms` | Posterior từng arm (alpha/beta/trials) | [10](../agents/10-learning-flywheel.md) |
| `account_memory` | Lịch sử chạm theo `corporate_number` + `do_not_recontact_until` | [10](../agents/10-learning-flywheel.md) |
| `fit_calibration_runs` | Tham số mô hình calibrate + drift | [10](../agents/10-learning-flywheel.md) |
| `node_traces` | Span mỗi node (token/cost/latency/status) | [08-obs](../08-observability.md) |
| `cost_daily_rollup` | Chi phí theo ngày/agent/model | [08-obs](../08-observability.md) |

**Quan hệ:** `outcomes`, `account_memory`, `suppression_list`, `send_log` gắn về `workflows` qua `workflow_id` và/hoặc `corporate_number` (entity canonical). `win_examples` dùng HNSW cosine như `case_study_chunks`.

---

## Views (Dashboard)

Migration: [`009_views.sql`](../../schemas/migrations/009_views.sql)

| View | API / UI |
| ---- | -------- |
| `v_workflows_active` | List pipeline (exclude archived) |
| `v_pending_approvals` | `GET /approvals` — badge nav |
| `v_agent_output_today` | Agent stats hôm nay |
| `v_kpi_mtd` | KPI tháng hiện tại |

---

## LangGraph checkpoints (managed)

| Bảng | Owner | Mô tả |
| ---- | ----- | ----- |
| `checkpoints` | LangGraph | Serialized graph state theo thread |
| `checkpoint_blobs` | LangGraph | Binary blob lớn |
| `checkpoint_writes` | LangGraph | Pending writes |

**Quan hệ với `workflows`:** cùng `thread_id`. Resume HITL: đọc checkpoint + patch `approvals` → `ainvoke(None)`.

Chi tiết: [005_langgraph_checkpoints.sql](../../schemas/migrations/005_langgraph_checkpoints.sql), [05-agent-graph-flow.md](../agents/05-agent-graph-flow.md).

---

## Thứ tự migration

> **Lệnh chạy migrate/seed:** [schemas/README.md](../../schemas/README.md)

| # | File | Nội dung |
| - | ---- | -------- |
| 001 | extensions | vector, pg_trgm |
| 002 | enums | Tất cả ENUM types |
| 003 | workflows | workflows, graph_steps, events |
| 004 | leads_pools | dedupe, cold, nurture |
| 005 | langgraph | Views + comments |
| 006 | case_studies_rag | RAG + HNSW + search function |
| 007 | prompts_keywords | Prompt Master, hot keywords |
| 008 | audit_ops | HITL audit, jobs, KPI |
| 009 | views | Dashboard views |
| 010 | rls_optional | Placeholder multi-tenant |
| 011 | planner_strategies | Planner strategy ([07-planner](../agents/07-planner.md)) |
| 012 | planner_runs | Planner run history |
| 013 | trust_autonomy | `prompt_eval_runs` + cột `grounding/critic/autonomy` ([08](../agents/08-trust-and-autonomy.md)) |
| 014 | engagement | cột `engagement/conversation`; sequence config ([09](../agents/09-engagement-engine.md)) |
| 015 | learning | `outcomes`, `win_examples` (HNSW), `bandit_arms`, `account_memory`, `fit_calibration_runs` ([10](../agents/10-learning-flywheel.md)) |
| 016 | compliance | `suppression_list`, `consent_records`, `send_log`; `corporate_number` cho dedupe ([09-sec](../09-security-compliance.md)) |
| 017 | observability | `node_traces`, `cost_daily_rollup` ([08-obs](../08-observability.md)) |

---

## Seed data

| Seeder | Nội dung |
| ------ | -------- |
| `001_case_studies.sql` | 4 導入実績 metadata |
| `002_case_study_chunks.sql` | RAG text — **embedding NULL** |
| `003_prompts.sql` | Prompt keys v1 stubs |
| `004_hot_keywords.sql` | Keywords + integration_configs |

Sau seed: chạy embed job → `UPDATE case_study_chunks SET embedding = ...` ([seeders/README.md](../../schemas/seeders/README.md)).

---

## Map bảng ↔ hệ thống

| Bảng | Agent / Layer | API |
| ---- | ------------- | --- |
| `workflows` | LangGraph hub | `GET/POST /workflows` |
| `workflow_graph_steps` | All nodes | `/graph-history` |
| `case_study_chunks` | Keigo, Profiler, Architect | RAG internal tool |
| `prompt_versions` | All LLM nodes | `/knowledge/prompts` |
| `hot_keywords` | Senses | MCP scan input |
| `approval_submissions` | HITL | `POST /approvals` |
| `lead_dedupe_index` | Senses | MCP `dedupe_leads` |
| `senses_scan_jobs` | Senses batch | `/agents/senses/scan` |
| `kpi_daily_rollup` | Dashboard | `/dashboard/kpi` |

---

## Retention & quy mô (gợi ý P1)

| Dữ liệu | Retention | Ghi chú |
| ------- | --------- | ------- |
| `workflow_events` | 90 ngày | Cron archive → S3 optional |
| `tool_invocations` | 30 ngày | Audit ngắn |
| `idempotency_keys` | 24h | TTL index |
| `workflows` archived | Giữ vô hạn | Checkpoint audit JP business |
| RAG chunks | Version theo prompt | Re-embed khi content đổi |

---

## Checklist DBA / backend

Xem [README.md § Checklist triển khai](../README.md#checklist-triển-khai) — **Database & knowledge** và **DBA / production**.

---

## Tài liệu liên quan

- [schemas/README.md](../../schemas/README.md) — Chạy migrate, embed job
- [07-deployment.md](../07-deployment.md) — RDS, CI migrate job
- [02-agent-responsibility.md](../agents/02-agent-responsibility.md) — State Contract
- [05-agent-graph-flow.md](../agents/05-agent-graph-flow.md) — Checkpoints & sync rules
- [06-agent-api-contract.md](../agents/06-agent-api-contract.md) — API queries
- [08-trust-and-autonomy.md](../agents/08-trust-and-autonomy.md) · [09-engagement-engine.md](../agents/09-engagement-engine.md) · [10-learning-flywheel.md](../agents/10-learning-flywheel.md) — bảng lớp mở rộng
- [08-observability.md](../08-observability.md) · [09-security-compliance.md](../09-security-compliance.md) — `node_traces`, `suppression_list`, `send_log`
- [README.md](../README.md) — Mục lục & checklist
