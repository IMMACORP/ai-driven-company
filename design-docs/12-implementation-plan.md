# 12 — Implementation Plan (Kế hoạch triển khai 2 Phase)

Kế hoạch build AI Revenue Squad, chia **2 phase theo nguồn lead**: **Phase 1 = nguồn FREE** (houjin.info + Excel), **Phase 2 = nguồn TRẢ PHÍ** (PRONI/Saleshub) + nâng cao. Phase 1 vạch chi tiết theo từng **step gen code** (spec = mục design doc tương ứng).

> Mục lục: [README.md](./README.md). Nguồn lead: [agents/11-lead-sources.md](./agents/11-lead-sources.md). Tooling/cost: [10-tooling-and-cost.md](./10-tooling-and-cost.md).

---

## Nguyên tắc thứ tự

- **Dựng lát cắt dọc chạy được end-to-end trước** (seed thủ công → HITL → duyệt), *rồi* mới ráp Senses/LLM/gửi thật — validate đường ống graph+UI sớm.
- Mỗi step = một đơn vị gen code; **spec lấy từ mục design doc** ghi ở cột "Doc".
- **3 checkpoint Demo end-to-end** xác nhận pipeline thật sự chạy ở mỗi giai đoạn — ưu tiên đạt sớm.

---

## PHASE 1 — Nguồn lead FREE (houjin.info + Excel)

**Mục tiêu:** chạy end-to-end **houjin/Excel → contact discovery → pre-filter → Profiler → Keigo → Critic → HITL → gửi Titan SMTP → bắt reply IMAP → follow-up**, kèm compliance + observability cơ bản. **Không** PRONI/Saleshub; learning flywheel ở mức thu thập dữ liệu (PDCA review sau 3 tháng).

### Milestone 0 — Scaffolding & hạ tầng

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 0.1 | Repo skeleton (frontend/ backend/ mcp-servers/ schemas/) + `docker-compose.yml` + `.env.example` | [01-architect](./01-architect.md), [07-deployment](./07-deployment.md) | `docker compose up` lên Postgres+pgvector |
| 0.2 | Migrations 001–010 (enum thêm `houjin`/`excel` + namespace mới) + seeders (CS-001..004, prompts, hot_keywords) + embed job | [data/07](./data/07-database-schema.md) | DB migrate+seed sạch, chunks có embedding |
| 0.3 | FastAPI skeleton: `core/config.py`, `core/database.py`, `main.py`, `/health` `/ready` | [06](./agents/06-agent-api-contract.md), [07](./07-deployment.md) | `/health` 200, kết nối RDS+Bedrock |
| 0.4 | Next.js 15 skeleton: layout, routing, `useSSE`, `api-client` (codegen từ OpenAPI) | [01](./01-architect.md), [06](./agents/06-agent-api-contract.md) | App chạy, gọi `/health` |

### Milestone 1 — Lát cắt dọc graph (chạy bằng seed thủ công)

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 1.1 | `graph/state.py` — `ClientProfileObject` đầy đủ + enums + reducers | [02 § State Contract](./agents/02-agent-responsibility.md#shared-state-contract), [05](./agents/05-agent-graph-flow.md) | Type khớp OpenAPI |
| 1.2 | `graph/graph.py` compile + `PostgresSaver` checkpointer + `edges/routing.py` (mọi `route_*`) | [05 § Compile](./agents/05-agent-graph-flow.md), [02 § Routing](./agents/02-agent-responsibility.md#routing--conditional-edges) | Graph compile, `interrupt_before` đúng |
| 1.3 | Node **stub**: ingest, senses_structurer (pass-through), profiler (từ `profile_seed`), keigo (stub), hitl gates, compliance_guard (no-op), outbound (mock), wait_response, archive/pools, human_escalation | [05 § Node](./agents/05-agent-graph-flow.md) | Graph chạy hết từ seed → dừng ở `hitl_mail_gate` |
| 1.4 | API: `POST /workflows` (from_profile_seed), `GET /workflows[/{id}]`, `/graph-history`, SSE `/events/stream`, `POST /approvals/{id}` (resume) | [06](./agents/06-agent-api-contract.md) | Tạo workflow → SSE thấy node chạy |
| 1.5 | UI Approvals tối thiểu: queue + mail review + Approve/Reject (resume graph) | [UI/02-approvals](./UI/02-approvals-hitl.md) | **▶ Demo #1**: seed → HITL → approve → END (mock send) |

### Milestone 2 — Thu thập lead FREE (Senses P1)

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 2.1 | MCP `scraper` (Crawl4AI: `crawl_url`/`crawl_corporate_site`) + MCP `japan-corp-api` server + `lookup_corporate_registry` (gBizINFO free) | [04](./agents/04-agent-tools-mcp.md) | `tools/list` health 🟢 |
| 2.2 | `search_houjin_directory` (param kind/pref/city, phân trang, watermark) | [11 §1](./agents/11-lead-sources.md) | Trả list công ty 愛知/東京/岐阜 |
| 2.3 | `load_excel_leads` (đọc Excel/S3, mapping cột, normalize) | [11 §2](./agents/11-lead-sources.md) | Import file mẫu → leads |
| 2.4 | `find_company_homepage` (search API + validate) + trích email/`contact_channel` từ crawl | [11 §3](./agents/11-lead-sources.md) | Tên+địa chỉ → homepage→email/form/none |
| 2.5 | `dedupe_leads` (entity resolution 法人番号) + **pre-filter 2 tầng** (rule ICP/quy mô/ngành) | [11 §4](./agents/11-lead-sources.md), [09 §2-3](./09-security-compliance.md) | Loại đúng lead rác, không trùng |
| 2.6 | Node `senses_structurer` thật + `contact_discovery` + `prefilter` + `senses_batch_graph` + cron `senses-scan` + `POST /agents/leads/import-excel` | [05](./agents/05-agent-graph-flow.md), [11 §5,7](./agents/11-lead-sources.md) | **▶ Demo #2**: houjin/Excel → lead vào pipeline tự động |

### Milestone 3 — LLM thật: Keigo + Critic Gate + Profiler

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 3.1 | Bedrock client + **model routing** (Haiku/Sonnet/Opus) + `prompt_repo` + prompt caching + `effort` (không temperature) | [10 §2](./10-tooling-and-cost.md#2-ai-backbone--model-routing-thay-claude-3-5-sonnet-đã-cũ), [03](./agents/03-agent-prompts.md) | Gọi được 3 model, cache hit |
| 3.2 | `keigo_copywriter` thật (RAG case study, tone, Self-Refine) | [03](./agents/03-agent-prompts.md) | Mail Keigo dẫn case study đúng |
| 3.3 | `critic_gate`: grounding verifier (Haiku) + Keigo QA (rule + judge) + routing + autonomy tier + sampling audit | [08](./agents/08-trust-and-autonomy.md) | Mail bịa/sai keigo bị `block`; pass→auto/needs_human |
| 3.4 | `profiler` thật (crawl + registry + RAG → fit_score + subscores) | [02](./agents/02-agent-responsibility.md), [03](./agents/03-agent-prompts.md) | fit_score + recommended_case_study |

### Milestone 4 — Gửi/Nhận Titan + Compliance

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 4.1 | `compliance_guard` + `suppression_list` + `send_log` + footer 特電法 + `List-Unsubscribe` + `/compliance/opt-out/{token}` | [09](./09-security-compliance.md) | Suppressed/no-footer bị giữ lại |
| 4.2 | `smtp_sender` (Titan SMTP 465, set Message-ID/In-Reply-To, idempotent qua send_log) | [04 § send](./agents/04-agent-tools-mcp.md), [10 §3](./10-tooling-and-cost.md) | Gửi thật 1 mail, không double-send khi retry |
| 4.3 | `imap_poller` (Titan IMAP 993, watermark UID, parse DSN, classify, normalize→resume) + cron `inbound-poll` 2′ | [04 § poll_inbox](./agents/04-agent-tools-mcp.md), [06](./agents/06-agent-api-contract.md) | **▶ Demo #3**: gửi → reply về → resume `wait_response` |

### Milestone 5 — Engagement (follow-up + SDR)

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 5.1 | `followup_scheduler` + sequence engine + stop conditions + **`SEND_BATCH_LIMIT=50`/run** | [09-engagement A](./agents/09-engagement-engine.md), [07-planner](./agents/07-planner.md) | Không reply → touch 2/3/4; ≤50 mail/lần |
| 5.2 | `conversation_handler` (SDR classify intent + reply qua Critic Gate) + booking (calendar — optional P1) | [09-engagement B](./agents/09-engagement-engine.md) | Reply "giá?" → SDR trả lời (qua HITL) |

### Milestone 6 — Dashboard + Observability + Cost

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 6.1 | Dashboard: KPI, Workflow Monitor (visualizer), Agent stats, Autonomy panel | [UI/control-dashboard](./UI/control-dashboard.md) | Theo dõi realtime |
| 6.2 | Langfuse tracing + `node_traces` + cost rollup + **circuit breaker ngân sách** + alert | [08-observability](./08-observability.md) | Chạm trần → ngắt + cảnh báo |
| 6.3 | Knowledge Base UI (prompt/case study) + **prompt-regression eval** (golden set) | [08-trust § eval](./agents/08-trust-and-autonomy.md), [03](./agents/03-agent-prompts.md) | Sửa prompt tụt điểm → chặn promote |

### Milestone 7 — Hardening & Deploy

| # | Output | Doc | Done-when |
| - | ------ | --- | --------- |
| 7.1 | CI/CD (ci.yml, deploy-backend/frontend) + ECS Fargate + RDS + Vercel + EventBridge cron + Secrets Manager | [07-deployment](./07-deployment.md) | Deploy staging xanh |
| 7.2 | **特電法/APPI review (luật sư)** + SPF/DKIM/DMARC cho domain Titan + warm-up plan | [09](./09-security-compliance.md) | Pass deliverability check |

### Phụ thuộc & song song (Phase 1)

```mermaid
flowchart LR
    M0[M0 Scaffolding] --> M1[M1 Lát cắt dọc]
    M1 --> M2[M2 Senses free]
    M1 --> M31[M3.1 Bedrock]
    M2 --> M3[M3 Keigo+Critic+Profiler]
    M31 --> M3
    M3 --> M4[M4 Titan + Compliance]
    M4 --> M5[M5 Engagement]
    M4 --> M6[M6 Dashboard+Obs]
    M5 --> M7[M7 Hardening+Deploy]
    M6 --> M7
```

- M0 trước tất cả. M2 (tools) ∥ M3.1 (Bedrock) chạy song song sau M1.
- M4 cần M3 (mail thật cần Keigo+Critic). M5/M6 sau M4.

---

## PHASE 2 — Nguồn TRẢ PHÍ + nâng cao (outline)

| Hạng mục | Nội dung | Doc |
| -------- | -------- | --- |
| Nguồn trả phí | `scan_proni_listings`/`scan_saleshub_listings` + account vendor + endpoint scan; merge vào Senses multi-source | [04](./agents/04-agent-tools-mcp.md), [11 §8](./agents/11-lead-sources.md) |
| Learning flywheel đầy đủ | bandit live (Thompson), calibrate `fit_score`, win-RAG, account/playbook memory | [10-learning-flywheel](./agents/10-learning-flywheel.md) |
| Planner PDCA tự động | review **mỗi 3 tháng**, strategy UI (Approve/Pause/Rollback), bandit auto-apply trong safety_gate | [07-planner](./agents/07-planner.md) |
| Pitch Architect | proposal `.pptx` cá nhân hóa + HITL #2 (P1 dùng human thủ công trước) | [02](./agents/02-agent-responsibility.md), [03](./agents/03-agent-prompts.md) |
| Scale deliverability | nhiều mailbox/domain Titan + warm-up + chọn channel platform-native | [09 §4](./09-security-compliance.md) |
| Hardening | RLS multi-tenant, eval nâng cao, alerting đầy đủ | [08-observability](./08-observability.md) |

---

## Quyết định đã chốt & phương châm

**Phương châm tổng:** *Free-first · Human-in-the-loop bù automation chưa có · Validate funnel sớm · Đẩy phần "đắt/thông minh/tự động" sang Phase 2 khi đã có dữ liệu thật.* MVP chỉ cần: lấy lead free → gửi mail chuẩn (Critic+HITL) → bắt reply → **con người chốt**.

| # | Quyết định | **Chốt** | Phương châm |
| - | ---------- | -------- | ----------- |
| 1 | Homepage discovery (step 2.4) | **gBizINFO `website_url` trước → Google CSE fallback + cache theo `corporate_number`**; **bỏ Bing** (đã khai tử), tránh aggregator trả phí | "free trước, search là last resort, cache mạnh" |
| 2 | Profiler P1 | **Mock từ seed (M1) → real heuristic (M3.4)**: crawl + gBizINFO + RAG → `fit_score` bằng rubric+LLM; **calibration đẩy P2** (cần ~3 tháng outcome) | "real-but-simple, tinh hóa khi có dữ liệu" |
| 3 | SDR + Pitch Architect | **SDR lite ở P1** (classify intent + soạn reply gợi ý → Critic Gate → HITL; câu hỏi giá/HĐ/pháp lý luôn cần người). **Pitch Architect → P2** (P1: `notify_closer` → human tự làm proposal) | "AI phân loại + nháp; người chốt nội dung quan trọng" |
| 4 | Calendar booking | **Bán-thủ-công P1**: SDR gợi ý 2–3 khung giờ (text), closer tự tạo event + set `booking_status`; **Calendar API → P2** | "đừng tự động hóa cái mà con người vốn nên xuất hiện" |
| 5 | Backend codegen | **Python 3.12 + uv** (FastAPI/LangGraph/boto3/Crawl4AI/FastMCP), async toàn tuyến (`asyncpg`/`aiosmtplib`/`aioimaplib`); FE **Next.js 15/TS** | "theo đúng tech stack thiết kế; lệch là nợ kỹ thuật vô cớ" |

→ Cả 5 mặc định đã được chấp thuận. Plan sẵn sàng gen code từ **Milestone 0**.

---

## Tài liệu liên quan

- [README.md](./README.md) — Mục lục & checklist
- [01-architect.md](./01-architect.md) — Tech stack & folder structure
- [agents/11-lead-sources.md](./agents/11-lead-sources.md) — Nguồn lead P1
- [10-tooling-and-cost.md](./10-tooling-and-cost.md) — Model routing & chi phí
- [07-deployment.md](./07-deployment.md) — Docker, AWS, ENV, cron
- Mọi `agents/02–10` — spec chi tiết từng step
