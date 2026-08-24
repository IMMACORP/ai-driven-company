# Design Docs — AI Revenue Squad (Sample Co)

Tài liệu thiết kế cho hệ thống **AI Agent Sales & Marketing B2B** tại Nhật Bản: quét lead (PRONI/Saleshub) → profile SME → mail Keigo → HITL → outbound → proposal.

**Workflow:** `Outbound B2B Sales Flow v2.6`  
**Stack:** Next.js 15 · FastAPI · LangGraph · PostgreSQL + pgvector · AWS Bedrock · MCP

---

## Nguồn sự thật (single source of truth)

| Chủ đề | File canonical | Ghi chú |
| ------ | -------------- | ------- |
| Vision & funnel nghiệp vụ | [00-Overview.md](./00-Overview.md) | Không lặp chi tiết kỹ thuật |
| Kiến trúc & repo layout | [01-architect.md](./01-architect.md) | |
| Agent boundaries, **State Contract**, routing | [agents/02-agent-responsibility.md](./agents/02-agent-responsibility.md) | API/Graph mirror tại đây |
| Prompt, Case Study CS-001..004, keywords | [agents/03-agent-prompts.md](./agents/03-agent-prompts.md) | Seed: `schemas/seeders/` |
| MCP tools & Agent↔Tool map | [agents/04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) | |
| LangGraph compile, checkpoints, HITL interrupt | [agents/05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) | Routing logic → **02** |
| REST / SSE / OpenAPI | [agents/06-agent-api-contract.md](./agents/06-agent-api-contract.md) | |
| Planner Agent & PDCA | [agents/07-planner.md](./agents/07-planner.md) | Strategy/run, vòng chiến lược |
| Critic Gate, tự chủ tiệm tiến, prompt eval | [agents/08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md) | Niềm tin đo được → auto-send |
| Follow-up cadence & SDR hội thoại | [agents/09-engagement-engine.md](./agents/09-engagement-engine.md) | Nurture đa touch, đặt lịch |
| Learning flywheel (calibrate, win-RAG, bandit) | [agents/10-learning-flywheel.md](./agents/10-learning-flywheel.md) | Outcome → tự mạnh lên |
| Nguồn lead P1 (houjin.info, Excel) | [agents/11-lead-sources.md](./agents/11-lead-sources.md) | Contact discovery + pre-filter; free trước, PRONI sau |
| ERD & thiết kế bảng | [data/07-database-schema.md](./data/07-database-schema.md) | |
| SQL migrations & chạy DB | [schemas/README.md](../schemas/README.md) | DDL trong `schemas/migrations/` |
| Docker, AWS, ENV, CI/CD | [07-deployment.md](./07-deployment.md) | |
| Observability, cost, eval | [08-observability.md](./08-observability.md) | Tracing + ngân sách cứng |
| Compliance, deliverability, 法人番号 | [09-security-compliance.md](./09-security-compliance.md) | 特電法/APPI, suppression, idempotent send |
| Tooling, model routing 4.x, cost | [10-tooling-and-cost.md](./10-tooling-and-cost.md) | Nguồn lead, Bedrock routing, titan.email, ngân sách |
| **Kế hoạch triển khai 2 Phase** | [12-implementation-plan.md](./12-implementation-plan.md) | Step gen code P1 (free), outline P2 (paid) |
| Wireframe Dashboard | [UI/control-dashboard.md](./UI/control-dashboard.md) |
| Wireframe HITL Approvals | [UI/02-approvals-hitl.md](./UI/02-approvals-hitl.md) | |

---

## Cách đọc tài liệu

| Thứ tự | Đối tượng | Mục đích |
| ------ | --------- | -------- |
| 1 | [00-Overview.md](./00-Overview.md) | Vision, 5 Agent, funnel, vai trò con người (HITL) |
| 2 | [01-architect.md](./01-architect.md) | Kiến trúc hệ thống, tech stack, cấu trúc repo |
| 3 | [agents/02](./agents/02-agent-responsibility.md) → [06](./agents/06-agent-api-contract.md) | Chi tiết kỹ thuật triển khai |
| 4 | [UI/control-dashboard.md](./UI/control-dashboard.md) | Wireframe Dashboard |
| 5 | [data/07-database-schema.md](./data/07-database-schema.md) | ERD, bảng, pgvector — tóm tắt thiết kế |
| 6 | [../schemas/README.md](../schemas/README.md) | Chạy migrate/seed (DDL trong `schemas/migrations/`) |
| 7 | [07-deployment.md](./07-deployment.md) | Docker, AWS, CI/CD, ENV |

---

## Sơ đồ tài liệu

```mermaid
flowchart TB
    OV[00-Overview]
    AR[01-architect]
    A2[02 Responsibility]
    A3[03 Prompts]
    A4[04 Tools MCP]
    A5[05 Graph Flow]
    A6[06 API Contract]
    DEP[07 Deployment]
    DBDOC[data/07 DB Schema]
    UI[UI Dashboard]
    DB[(schemas/ SQL)]

    OV --> AR
    AR --> A2
    A2 --> A3
    A2 --> A4
    A3 --> A5
    A4 --> A5
    A5 --> A6
    A6 --> DEP
    AR --> DEP
    DEP --> DB
    DBDOC --> DB
    AR --> UI
    A5 --> UI
    A6 --> UI
    AR --> DB
    A3 --> DB
    A6 --> DB
```

---

## Mục lục chi tiết

### Tầng nghiệp vụ

| File | Nội dung |
| ---- | -------- |
| [00-Overview.md](./00-Overview.md) | AI Revenue Squad, Agentic Sales Funnel, Ultimate Closer, ngân sách 100 man |

### Kiến trúc & vận hành

| File | Nội dung |
| ---- | -------- |
| [01-architect.md](./01-architect.md) | Stateful Graph, HITL, Mermaid kiến trúc, folder structure |
| [07-deployment.md](./07-deployment.md) | Docker Compose, AWS Fargate/RDS/Vercel, CI/CD, ENV, cron |

### Agent & backend (`agents/`)

| File | Nội dung |
| ---- | -------- |
| [02-agent-responsibility.md](./agents/02-agent-responsibility.md) | Trách nhiệm từng Agent, State Contract, routing, HITL matrix |
| [03-agent-prompts.md](./agents/03-agent-prompts.md) | System prompt, few-shot, Case Study CS-001..004, hot keywords |
| [04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) | MCP servers, tool JSON schema, Agent ↔ Tool map |
| [05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) | LangGraph nodes/edges, checkpoints, interrupt HITL |
| [06-agent-api-contract.md](./agents/06-agent-api-contract.md) | REST, SSE, webhooks, OpenAPI ↔ Frontend types |
| [07-planner.md](./agents/07-planner.md) | Planner Agent & PDCA design |
| [08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md) | Critic Gate (grounding + Keigo QA), tự chủ tiệm tiến, reject taxonomy, prompt eval |
| [09-engagement-engine.md](./agents/09-engagement-engine.md) | Follow-up cadence + SDR conversation agent + meeting booking |
| [10-learning-flywheel.md](./agents/10-learning-flywheel.md) | Calibrate fit_score, win-RAG, bandit Planner, account/playbook memory |
| [11-lead-sources.md](./agents/11-lead-sources.md) | houjin.info + Excel (P1 free), contact discovery (homepage→email), pre-filter 2 tầng |

### Vận hành & tuân thủ (cơ bắp thực chiến)

| File | Nội dung |
| ---- | -------- |
| [08-observability.md](./08-observability.md) | Tracing mức node, metrics, cost circuit breaker, alerting, eval |
| [09-security-compliance.md](./09-security-compliance.md) | 特電法/APPI, suppression, entity resolution 法人番号, deliverability, idempotent send |
| [10-tooling-and-cost.md](./10-tooling-and-cost.md) | Nguồn lead (PRONI/Saleshub/gBizINFO), model routing Claude 4.x, titan.email, embeddings, ước tính chi phí vs ngân sách |

### UI

| File | Nội dung |
| ---- | -------- |
| [UI/control-dashboard.md](./UI/control-dashboard.md) | KPI, Workflow Monitor, Knowledge, Integrations (wireframe) |
| [UI/02-approvals-hitl.md](./UI/02-approvals-hitl.md) | Queue HITL, Mail/Proposal split-screen, Self-Refine |

### Database

| File | Nội dung |
| ---- | -------- |
| [data/07-database-schema.md](./data/07-database-schema.md) | ERD, phân domain, cột chính, sync rules, map API |
| [schemas/README.md](../schemas/README.md) | SQL migrations, seeders, chạy local/prod |
| [schemas/migrations/](../schemas/migrations/) | Source of truth DDL |

---

## Lộ trình triển khai (Phase)

| Phase | Focus | Docs chính |
| ----- | ----- | ---------- |
| **P1 — MVP** | Senses + Keigo + HITL mail | `03` (Senses/Keigo), `04` (scan MCP), `05` (graph P1 nodes), `06` (workflows + approvals) |
| **P2** | Profiler, outbound, proposal | `03` (Profiler/Architect prompts), `05` (full graph), `06` (webhooks) |

Checklist triển khai tập trung tại [§ Checklist triển khai](#checklist-triển-khai) bên dưới.

---

## Checklist triển khai

### Phase 1 — MVP (Senses + Keigo + HITL mail)

**Database & knowledge**
- [ ] Migrate 001–009 + seed CS-001..004 ([schemas/README.md](../schemas/README.md))
- [ ] Embed job — 100% `case_study_chunks` có `embedding`
- [ ] Seed prompts Keigo/Senses + hot keywords ([03](./agents/03-agent-prompts.md))

**Backend graph**
- [ ] `state.py` mirror [02 § State Contract](./agents/02-agent-responsibility.md)
- [ ] Nodes: ingest, senses, planner, keigo, hitl_mail, outbound, archive, cold_pool ([05](./agents/05-agent-graph-flow.md))
- [ ] `interrupt_before=["hitl_mail_gate"]` + `approvals.py` resume
- [ ] SSE events → Workflow Monitor

**Planner & strategy**
- [ ] Design Planner Agent / PDCA logic ([07-planner.md](./agents/07-planner.md))
- [ ] Add `/planner/strategies` and `/planner/runs` in API contract ([06](./agents/06-agent-api-contract.md))
- [ ] Add Planner strategy panel to dashboard wireframe ([UI/control-dashboard.md](./UI/control-dashboard.md))

**MCP & tools**
- [ ] `mcp-servers/japan-corp-api`: scan PRONI/Saleshub, dedupe ([04](./agents/04-agent-tools-mcp.md))
- [ ] `mcp-servers/scraper`: crawl_url, scrape_public_listing
- [ ] Dashboard MCP Integrations health

**API & UI**
- [ ] OpenAPI + `generate:api` ([06](./agents/06-agent-api-contract.md))
- [ ] Approvals queue + Keigo preview ([UI/02-approvals-hitl.md](./UI/02-approvals-hitl.md))
- [ ] Self-Refine loop (`mail_reviewer_notes`, max 3 vòng)

**Deploy local**
- [ ] `docker-compose.yml` + `.env.example` ([07](./07-deployment.md))

### Phase 2 — Profiler, outbound, proposal

- [ ] Full profiler + nurture_pool (40 ≤ fit < 60)
- [ ] MCP enrichment + RAG bind Profiler
- [ ] `wait_response` + inbound webhook
- [ ] `pitch_architect`, `hitl_proposal_gate`, `notify_closer`
- [ ] `send_outbound_email` + guard HITL

### DBA / production (khi lên RDS)

- [ ] LangGraph `PostgresSaver.setup()` on startup
- [ ] Sync `state_snapshot` sau mỗi node
- [ ] Smoke: `POST /workflows` → HITL → approve ([07](./07-deployment.md))

---

## Map nhanh: câu hỏi → file

| Câu hỏi | Đọc |
| -------- | --- |
| Agent nào làm gì? | [02-agent-responsibility.md](./agents/02-agent-responsibility.md) |
| Prompt / Case Study Keigo? | [03-agent-prompts.md](./agents/03-agent-prompts.md) |
| PRONI, Crawl4AI, RAG tool? | [04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) |
| LangGraph dừng/tiếp HITL? | [05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) |
| API cho Frontend? | [06-agent-api-contract.md](./agents/06-agent-api-contract.md) |
| Bảng Postgres, pgvector? | [data/07-database-schema.md](./data/07-database-schema.md) · SQL: [schemas/](../schemas/) |
| Deploy local / AWS? | [07-deployment.md](./07-deployment.md) |
| Màn hình Dashboard? | [UI/control-dashboard.md](./UI/control-dashboard.md) |
| Duyệt mail / proposal HITL? | [UI/02-approvals-hitl.md](./UI/02-approvals-hitl.md) |
| Auto-send an toàn / chống bịa? | [08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md) |
| Follow-up / xử lý reply / đặt lịch? | [09-engagement-engine.md](./agents/09-engagement-engine.md) |
| Calibrate / win-RAG / bandit / memory? | [10-learning-flywheel.md](./agents/10-learning-flywheel.md) |
| Cold mail JP hợp pháp / dedup 法人番号? | [09-security-compliance.md](./09-security-compliance.md) |
| Trace / cost / cảnh báo / eval? | [08-observability.md](./08-observability.md) |
| Model nào / chi phí / nguồn lead / titan.email? | [10-tooling-and-cost.md](./10-tooling-and-cost.md) |
| houjin.info / Excel / tìm homepage / pre-filter? | [11-lead-sources.md](./agents/11-lead-sources.md) |
| Plan triển khai / build từng step? | [12-implementation-plan.md](./12-implementation-plan.md) |

---

## Tài liệu dự kiến bổ sung

> ✅ `08-observability.md` và `09-security-compliance.md` đã được tạo (xem mục [Vận hành & tuân thủ](#vận-hành--tuân-thủ-cơ-bắp-thực-chiến)).

Còn lại (khi cần): tài liệu vận hành đội ngũ closer, playbook bán hàng theo ngành.

---

## Quy ước đặt tên

- **`00-`, `01-`…** — thứ tự đọc ở root `design-docs/`
- **`agents/02-`…`10-`** — chi tiết kỹ thuật Agent (bắt đầu từ 02 vì 01 là architect); `08-10` là lớp niềm tin / tiếp cận / học hỏi
- **`08-observability.md`, `09-security-compliance.md`, `10-tooling-and-cost.md`** (root) — lớp vận hành / tuân thủ / công cụ cắt ngang
- **Case Study ID:** `CS-001` … `CS-004` — thống nhất trong `03`, `schemas/seeders`, API
- **Canonical overview/architect:** `00-Overview.md`, `01-architect.md`

---

## Liên kết ngoài

- Website: [sample.example.com](https://sample.example.com)
- Case Study content: mục 3 trong [03-agent-prompts.md](./agents/03-agent-prompts.md)
