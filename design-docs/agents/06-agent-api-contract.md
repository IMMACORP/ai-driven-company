# 06 — API Contract (OpenAPI & Frontend Types)

Tài liệu định nghĩa **REST API, SSE, Webhooks** giữa FastAPI Backend và Next.js Dashboard. Contract đồng bộ với [05-agent-graph-flow.md](./05-agent-graph-flow.md) (LangGraph trigger/resume) và [02-agent-responsibility.md](./02-agent-responsibility.md) (State).

**OpenAPI version:** 3.1  
**Base path:** `/api/v1`  
**Spec file (generated):** `backend/openapi.json` → `frontend/src/types/api.generated.ts`

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | ---------------- |
| Frontend gọi endpoint nào cho từng màn hình? | Bảng *Screen ↔ API* |
| Request/response JSON chuẩn? | Schemas OpenAPI |
| HITL Approve/Reject gửi gì? | `POST /approvals/{workflow_id}` |
| Realtime Dashboard? | `GET /events/stream` (SSE) |
| Types TS sinh ra thế nào? | Codegen workflow |

---

## Quy ước chung

### Base URL & versioning

| Môi trường | Base URL |
| ---------- | -------- |
| Local | `http://localhost:8000/api/v1` |
| Production | `https://api.sample.internal/api/v1` |

- Breaking change → `/api/v2`
- Internal cron/jobs → `/internal/*` (không public, API key riêng)

### Authentication

Phase 1 (MVP): **Bearer JWT** hoặc session cookie từ Next.js Auth.

```http
Authorization: Bearer <access_token>
```

| Route prefix | Auth |
| ------------ | ---- |
| `/api/v1/*` | Required (trừ health) |
| `/webhooks/*` | HMAC signature header |
| `/internal/*` | `X-Internal-Job-Key` |

### Response envelope

**Success (2xx):** body trực tiếp hoặc `{ "data": T, "meta"?: PaginationMeta }`

**Error (4xx/5xx):**

```json
{
  "error": {
    "code": "WORKFLOW_NOT_FOUND",
    "message": "Workflow abc-123 không tồn tại",
    "details": {},
    "request_id": "req_01HX..."
  }
}
```

### Pagination

Query: `?page=1&limit=20&sort=-updated_at`

```json
{
  "data": [],
  "meta": {
    "page": 1,
    "limit": 20,
    "total": 142,
    "has_next": true
  }
}
```

### Idempotency (HITL & webhooks)

Header: `Idempotency-Key: {workflow_id}:{approval_type}:{version}`

Server lưu 24h — trả lại response cũ nếu duplicate.

---

## Screen ↔ API map

| Màn hình ([control-dashboard](../UI/control-dashboard.md)) | Endpoints chính |
| ------------------------------------------------------------ | --------------- |
| Dashboard KPI | `GET /dashboard/kpi`, `GET /dashboard/agent-stats`, `GET /dashboard/planner/kpi` |
| Live Activity Feed | `GET /events/stream` (SSE) |
| Workflow Monitor | `GET /workflows`, `GET /workflows/{id}`, `GET /workflows/{id}/graph-history` |
| Planner Strategy | `GET /planner/strategies`, `POST /planner/strategies`, `GET /planner/strategies/{id}`, `POST /planner/strategies/{id}/apply` |
| Planner Run History | `GET /planner/runs`, `GET /planner/runs/{id}` |
| Approvals (HITL) | `GET /approvals`, `POST /approvals/{workflow_id}` |
| Autonomy & Trust | `GET /dashboard/autonomy`, `GET/PUT /settings/autonomy` |
| Engagement / hội thoại | `GET /workflows/{id}/conversation`, `POST /workflows/{id}/booking`, `GET/PUT /settings/sequences` |
| Compliance | `POST /compliance/suppress`, `GET /compliance/opt-out/{token}`, `GET /accounts/{corporate_number}` |
| Observability | `GET /dashboard/observability` |
| Knowledge Base | `GET/PUT /knowledge/case-studies`, `GET/PUT /knowledge/prompts` |
| MCP Integrations | `GET /tools/health` |
| Settings | `GET/PUT /settings/integrations` |
| Test workflow | `POST /workflows` |

---

## Shared schemas (OpenAPI components)

### Enums

```yaml
AgentNode:
  type: string
  enum:
    - ingest_lead
    - senses_structurer
    - planner
    - profiler
    - keigo_copywriter
    - critic_gate            # [08]
    - hitl_mail_gate
    - compliance_guard       # [09-security-compliance]
    - outbound_sender
    - wait_response
    - followup_scheduler     # [09-engagement-engine]
    - conversation_handler   # [09-engagement-engine]
    - pitch_architect
    - hitl_proposal_gate
    - notify_closer
    - cold_pool
    - nurture_pool
    - archive
    - human_escalation

PipelineStatus:
  type: string
  enum:
    - discovered
    - profiled
    - drafted
    - pending_approval
    - sent
    - awaiting_reply
    - interested
    - proposal_ready
    - closed
    - archived
    - nurturing
    - nurturing_followup     # [09-engagement-engine]
    - escalated

LeadTemperature:
  type: string
  enum: [cold, warm, hot]

MailApprovalStatus:
  type: string
  enum: [pending, approved, rejected, edited]

ProposalApprovalStatus:
  type: string
  enum: [pending, approved, rejected]

CaseStudyId:
  type: string
  enum: [CS-001, CS-002, CS-003, CS-004]

# --- Lớp cơ bắp thực chiến ---
GateStatus:                  # [08-trust-and-autonomy]
  type: string
  enum: [pass, block, needs_human]

RiskTier:
  type: string
  enum: [high, medium, low]

RejectReason:                # [08] taxonomy reject có cấu trúc
  type: string
  enum: [wrong_fact, roi_overclaim, keigo_tone, wrong_case_study,
         cta_weak, too_pushy, length, personalization_shallow, other]

Intent:                      # [09-engagement-engine] phân loại reply
  type: string
  enum: [interested, request_info, pricing_question, objection,
         not_now, wrong_person, referral, decline, ooo_autoreply]

BookingStatus:
  type: string
  enum: [none, proposed, confirmed, declined]

Channel:
  type: string
  enum: [platform_message, email]

SuppressionReason:           # [09-security-compliance]
  type: string
  enum: [opted_out, existing_customer, competitor, partner,
         complaint, manual_block, recently_contacted]
```

### `ClientProfileObject` (core)

Đồng bộ `backend/app/graph/state.py` ↔ `frontend/src/types/workflow.ts`.

```yaml
ClientProfileObject:
  type: object
  required: [workflow_id, thread_id, current_node, pipeline_status, discovery]
  properties:
    workflow_id:
      type: string
      format: uuid
    thread_id:
      type: string
    current_node:
      $ref: '#/components/schemas/AgentNode'
    pipeline_status:
      $ref: '#/components/schemas/PipelineStatus'
    discovery:
      $ref: '#/components/schemas/Discovery'
    profile:
      $ref: '#/components/schemas/Profile'
    outreach:
      $ref: '#/components/schemas/Outreach'
    approvals:
      $ref: '#/components/schemas/Approvals'
    proposal:
      $ref: '#/components/schemas/Proposal'
    execution:
      $ref: '#/components/schemas/Execution'
    grounding:                # [08-trust-and-autonomy]
      $ref: '#/components/schemas/Grounding'
    critic:
      $ref: '#/components/schemas/Critic'
    autonomy:
      $ref: '#/components/schemas/Autonomy'
    engagement:               # [09-engagement-engine]
      $ref: '#/components/schemas/Engagement'
    conversation:
      $ref: '#/components/schemas/Conversation'
    compliance:               # [09-security-compliance]
      $ref: '#/components/schemas/Compliance'
    errors:
      type: array
      items:
        $ref: '#/components/schemas/GraphError'

# Schema các lớp mở rộng — chi tiết field tại 08/09 (mirror state.py)
Grounding:
  type: object
  properties:
    grounded: { type: boolean }
    violations: { type: array, items: { type: string } }
    claims:
      type: array
      items:
        type: object
        properties:
          text: { type: string }
          grounded: { type: boolean }
          source: { type: string, nullable: true }
Critic:
  type: object
  properties:
    keigo_score: { type: integer, minimum: 0, maximum: 100 }
    rule_violations: { type: array, items: { type: string } }
    judge_issues: { type: array, items: { type: string } }
    gate_status: { $ref: '#/components/schemas/GateStatus' }
    confidence: { type: number }
Autonomy:
  type: object
  properties:
    risk_tier: { $ref: '#/components/schemas/RiskTier' }
    decision_mode: { type: string, enum: [auto, human] }
    trust_segment_key: { type: string, nullable: true }
    audit_sampled: { type: boolean }
Engagement:
  type: object
  properties:
    sequence_id: { type: string }
    sequence_step: { type: integer }
    next_followup_at: { type: string, format: date-time, nullable: true }
    max_touches: { type: integer }
    stop_reason:
      type: string
      enum: [replied, opted_out, max_reached, bounced, human]
      nullable: true
    touches: { type: array, items: { type: object } }
Conversation:
  type: object
  properties:
    intent: { type: array, items: { $ref: '#/components/schemas/Intent' } }
    objections: { type: array, items: { type: string } }
    proposed_slots: { type: array, items: { type: string, format: date-time } }
    booking_status: { $ref: '#/components/schemas/BookingStatus' }
    thread: { type: array, items: { type: object } }
Compliance:
  type: object
  properties:
    suppression_hit: { type: boolean }
    consent_basis: { type: string, nullable: true }
    legal_footer_included: { type: boolean }
    send_idempotency_key: { type: string, nullable: true }
    channel: { $ref: '#/components/schemas/Channel' }

Discovery:
  type: object
  required: [source_platform, raw_lead_id, company_name, pain_points_raw, discovered_at, lead_temperature]
  properties:
    source_platform:
      type: string
      enum: [houjin, excel, proni, saleshub, linkedin, web, manual]   # houjin/excel = P1 free
    raw_lead_id: { type: string }
    company_name: { type: string }
    corporate_number: { type: string, nullable: true }   # 法人番号 ([09-security-compliance])
    name_normalized: { type: string, nullable: true }
    posted_need: { type: string, nullable: true }
    pain_points_raw:
      type: array
      items: { type: string }
    discovered_at: { type: string, format: date-time }
    lead_temperature:
      $ref: '#/components/schemas/LeadTemperature'

Profile:
  type: object
  properties:
    employee_count: { type: integer, nullable: true }
    industry: { type: string }
    tech_stack:
      type: array
      items: { type: string }
    legacy_system_flags:
      type: array
      items: { type: string }
    financial_signals: { type: string, nullable: true }
    fit_score: { type: integer, minimum: 0, maximum: 100 }
    subscores:                # [10-learning-flywheel] phân rã fit_score
      type: object
      nullable: true
      properties:
        pain_match: { type: number }
        budget_signal: { type: number }
        timing: { type: number }
        legacy_fit: { type: number }
        reachability: { type: number }
    recommended_package: { type: string }
    recommended_case_study_id:
      $ref: '#/components/schemas/CaseStudyId'
    profile_rationale: { type: string }
    profiled_at: { type: string, format: date-time }

Outreach:
  type: object
  properties:
    subject_line: { type: string }
    pitch_mail_draft: { type: string }
    tone_profile:
      type: string
      enum: [kyoto_formal, tokyo_pragmatic]
    referenced_case_study_id:
      $ref: '#/components/schemas/CaseStudyId'
    copywriter_rationale: { type: string }
    revision_count: { type: integer, minimum: 0 }

Approvals:
  type: object
  properties:
    mail_status:
      $ref: '#/components/schemas/MailApprovalStatus'
    mail_reviewer_notes: { type: string, nullable: true }
    reject_reasons:           # [08-trust-and-autonomy] taxonomy có cấu trúc
      type: array
      items: { $ref: '#/components/schemas/RejectReason' }
    proposal_status:
      $ref: '#/components/schemas/ProposalApprovalStatus'
    proposal_reviewer_notes: { type: string, nullable: true }
    proposal_file_path: { type: string, nullable: true }
    approval_version: { type: integer, description: Idempotency counter }

Proposal:
  type: object
  properties:
    slide_deck_path: { type: string }
    slide_count: { type: integer }
    embedded_case_studies:
      type: array
      items:
        $ref: '#/components/schemas/CaseStudyId'
    architect_rationale: { type: string }

Execution:
  type: object
  properties:
    sent_at: { type: string, format: date-time, nullable: true }
    channel:
      type: string
      enum: [email, platform_message]
    message_id: { type: string, nullable: true }
    customer_response:
      type: string
      enum: [no_reply, interested, declined]
      nullable: true
    send_error: { type: string, nullable: true }

WorkflowSummary:
  type: object
  required: [workflow_id, company_name, pipeline_status, current_node, updated_at]
  properties:
    workflow_id: { type: string, format: uuid }
    company_name: { type: string }
    pipeline_status:
      $ref: '#/components/schemas/PipelineStatus'
    current_node:
      $ref: '#/components/schemas/AgentNode'
    lead_temperature:
      $ref: '#/components/schemas/LeadTemperature'
    fit_score: { type: integer, nullable: true }
    pending_approval_type:
      type: string
      enum: [mail, proposal, null]
      nullable: true
    updated_at: { type: string, format: date-time }
    created_at: { type: string, format: date-time }
```

---

## Workflows API

File: `backend/app/api/v1/endpoints/workflows.py`

### `POST /workflows` — Tạo & chạy pipeline

**Phase:** 1  
**Màn hình:** Workflow Monitor — "Chạy thử nghiệm"

**Request:**

```yaml
CreateWorkflowRequest:
  type: object
  properties:
    mode:
      type: string
      enum: [from_listing, from_profile_seed, manual_discovery]
      default: from_listing
    raw_listing:
      description: Bắt buộc nếu mode=from_listing
      type: object
      properties:
        source_platform: { type: string }
        raw_lead_id: { type: string }
        company_name: { type: string }
        body: { type: string }
        posted_at: { type: string, format: date-time }
    profile_seed:
      description: Phase 1 MVP — skip Senses+Profiler
      $ref: '#/components/schemas/Profile'
    discovery:
      description: mode=manual_discovery
      $ref: '#/components/schemas/Discovery'
    discovery_override:
      type: object
      description: Optional patch sau Senses
```

**Example (Phase 1 — profile seed):**

```json
POST /api/v1/workflows
{
  "mode": "from_profile_seed",
  "discovery": {
    "source_platform": "manual",
    "raw_lead_id": "MANUAL-001",
    "company_name": "株式会社小笠原製作所",
    "posted_need": "FAX受注データのExcel手入力",
    "pain_points_raw": ["FAX→Excel", "入力ミス"],
    "discovered_at": "2026-06-04T10:00:00+09:00",
    "lead_temperature": "hot"
  },
  "profile_seed": {
    "industry": "製造業",
    "tech_stack": ["Excel", "FAX"],
    "legacy_system_flags": ["fax_workflow", "excel_manual"],
    "fit_score": 82,
    "recommended_package": "老舗中小企業の業務自動化",
    "recommended_case_study_id": "CS-003",
    "profile_rationale": "Demo seed",
    "profiled_at": "2026-06-04T10:00:00+09:00"
  }
}
```

**Response `201`:**

```json
{
  "workflow_id": "550e8400-e29b-41d4-a716-446655440000",
  "thread_id": "550e8400-e29b-41d4-a716-446655440000",
  "pipeline_status": "drafted",
  "current_node": "hitl_mail_gate",
  "state": { "...": "ClientProfileObject" }
}
```

Graph chạy async — client subscribe SSE hoặc poll `GET /workflows/{id}`.

---

### `GET /workflows` — Danh sách pipeline

**Query params:**

| Param | Type | Mô tả |
| ----- | ---- | ----- |
| `status` | PipelineStatus \| comma-separated | Filter |
| `pending_approval` | boolean | `true` → mail/proposal pending |
| `lead_temperature` | hot,warm,cold | |
| `page`, `limit` | int | Pagination |

**Response `200`:**

```json
{
  "data": [
    {
      "workflow_id": "550e8400-e29b-41d4-a716-446655440000",
      "company_name": "株式会社小笠原製作所",
      "pipeline_status": "pending_approval",
      "current_node": "hitl_mail_gate",
      "lead_temperature": "hot",
      "fit_score": 82,
      "pending_approval_type": "mail",
      "updated_at": "2026-06-04T10:05:00+09:00",
      "created_at": "2026-06-04T10:00:00+09:00"
    }
  ],
  "meta": { "page": 1, "limit": 20, "total": 1, "has_next": false }
}
```

---

### `GET /workflows/{workflow_id}` — State đầy đủ

**Response `200`:** `ClientProfileObject`

**Response `404`:** `WORKFLOW_NOT_FOUND`

---

### `GET /workflows/{workflow_id}/graph-history` — Workflow Visualizer

**Response `200`:**

```json
{
  "workflow_id": "550e8400-e29b-41d4-a716-446655440000",
  "graph_version": "Outbound B2B Sales Flow v2.6",
  "nodes": [
    {
      "node": "senses_structurer",
      "status": "completed",
      "started_at": "2026-06-04T10:00:01+09:00",
      "completed_at": "2026-06-04T10:00:15+09:00",
      "duration_ms": 14000
    },
    {
      "node": "keigo_copywriter",
      "status": "completed",
      "started_at": "2026-06-04T10:01:00+09:00",
      "completed_at": "2026-06-04T10:01:45+09:00",
      "duration_ms": 45000
    },
    {
      "node": "hitl_mail_gate",
      "status": "paused",
      "started_at": "2026-06-04T10:01:46+09:00",
      "completed_at": null
    }
  ],
  "current_node": "hitl_mail_gate",
  "is_interrupted": true
}
```

`status`: `pending` | `running` | `completed` | `paused` | `failed`

---

### `PATCH /workflows/{workflow_id}/interest` — Human đánh dấu quan tâm

**Phase:** 2  
**Khi:** Khách trả lời ngoài email track hoặc gọi điện

**Request:**

```json
{
  "customer_response": "interested",
  "notes": "Zoom 6/10 14:00 都合"
}
```

**Response `200`:** Resume graph từ `wait_response` → `pitch_architect`

---

### `DELETE /workflows/{workflow_id}` — Archive (soft)

Set `pipeline_status=archived`. Không xóa checkpoint.

---

## Approvals API (HITL)

File: `backend/app/api/v1/endpoints/approvals.py`

### `GET /approvals` — HITL queue

**Query:** `?type=mail|proposal&status=pending`

**Response `200`:**

```json
{
  "data": [
    {
      "workflow_id": "550e8400-e29b-41d4-a716-446655440000",
      "approval_type": "mail",
      "company_name": "株式会社小笠原製作所",
      "preview": {
        "subject_line": "FAX受注データ入力業務の効率化について（ご参考）",
        "pitch_mail_draft": "拝啓\n\n...",
        "copywriter_rationale": "CS-003 老舗向け...",
        "referenced_case_study_id": "CS-003"
      },
      "profile_summary": {
        "industry": "製造業",
        "fit_score": 82,
        "pain_points_raw": ["FAX→Excel", "入力ミス"]
      },
      "revision_count": 0,
      "requested_at": "2026-06-04T10:01:46+09:00"
    }
  ],
  "meta": { "total": 5 }
}
```

Badge **Approvals (5)** trên nav = `meta.total` với `status=pending`.

---

### `POST /approvals/{workflow_id}` — Submit quyết định & resume graph

**Headers:** `Idempotency-Key`, `Authorization`

**Request schema:**

```yaml
ApprovalSubmitRequest:
  type: object
  required: [approval_type, decision]
  properties:
    approval_type:
      type: string
      enum: [mail, proposal]
    decision:
      type: string
      enum: [approved, rejected, edited]
    reviewer_notes:
      type: string
      description: Bắt buộc nếu decision=rejected
    edited_content:
      type: object
      description: Bắt buộc nếu decision=edited (mail)
      properties:
        subject_line: { type: string }
        pitch_mail_draft: { type: string }
    approval_version:
      type: integer
      description: Optimistic lock — khớp state.approvals.approval_version
```

**Example — Approve mail:**

```json
POST /api/v1/approvals/550e8400-e29b-41d4-a716-446655440000
{
  "approval_type": "mail",
  "decision": "approved",
  "approval_version": 1
}
```

**Example — Reject + Self-Refine:**

```json
{
  "approval_type": "mail",
  "decision": "rejected",
  "reviewer_notes": "PoC期間は1週間と明記。京都口調維持。",
  "approval_version": 1
}
```

**Example — Edit inline (Dashboard split-screen):**

```json
{
  "approval_type": "mail",
  "decision": "edited",
  "edited_content": {
    "subject_line": "FAX受注データ入力業務の効率化について",
    "pitch_mail_draft": "拝啓\n\n（human edited）..."
  },
  "approval_version": 1
}
```

**Response `200`:**

```json
{
  "workflow_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "resumed",
  "next_node": "outbound_sender",
  "pipeline_status": "sent",
  "approval_type": "mail",
  "decision": "approved"
}
```

**Response `409`:** `APPROVAL_VERSION_CONFLICT` — client refresh state và retry.

**Response `422`:** `INVALID_DECISION` — ví dụ reject proposal mà không có notes.

---

## Agents & Jobs API

File: `backend/app/api/v1/endpoints/agents.py`

### `POST /agents/senses/scan` — Trigger scan thủ công

**Phase:** 1  
**Auth:** Bearer

**Request (P1 — houjin.info free):**

```json
{
  "platforms": ["houjin"],
  "houjin": {
    "kind": "株式会社",
    "pref_names": ["愛知県", "東京都", "岐阜県"],
    "city_name": "名古屋市千種区"        // optional — sweep từng city
  }
}
```

> `platforms` nhận `houjin` | `excel` (P1) hoặc `proni`/`saleshub` (P2+). Chi tiết param & ưu tiên: [11-lead-sources](./11-lead-sources.md).

### `POST /agents/leads/import-excel` — Import file Excel (P1)

**Request:** `{ "s3_uri": "s3://.../leads.xlsx", "sheet": "Sheet1", "mapping": {...} }` → `202` `{ "job_id": "...", "rows": 320 }`

**Response `202`:**

```json
{
  "job_id": "job_01HX...",
  "status": "accepted",
  "message": "Senses batch started"
}
```

---

### `GET /agents/senses/scan/{job_id}` — Trạng thái batch

```json
{
  "job_id": "job_01HX...",
  "status": "completed",
  "leads_found": 34,
  "workflows_spawned": 12,
  "started_at": "...",
  "completed_at": "..."
}
```

---

### `GET /agents/stats` — 5-Agent Performance Monitor

**Response `200`:**

```json
{
  "agents": [
    {
      "name": "senses",
      "display_name": "Senses Agent",
      "status": "running",
      "today_task": "Quét sàn PRONI, Saleshub",
      "today_output": "34 Lead thô",
      "today_output_count": 34
    },
    {
      "name": "keigo_copywriter",
      "display_name": "Keigo Writer",
      "status": "waiting",
      "today_task": "Soạn Pitch Mail",
      "today_output": "5 Mail đã duyệt, 3 Chờ",
      "today_output_count": 8
    }
  ],
  "as_of": "2026-06-04T10:00:00+09:00"
}
```

`status`: `idle` | `running` | `waiting` | `error`

---

## Dashboard KPI API

File: `backend/app/api/v1/endpoints/dashboard.py`

### `GET /dashboard/kpi`

**Query:** `?period=month` (month | week | day)

**Response `200`:**

```json
{
  "period": "month",
  "hot_leads": { "value": 142, "delta_pct": 12, "label": "Tổng số Lead Hot" },
  "conversion_rate": { "value": 18.5, "target": 15.0, "unit": "percent" },
  "pipeline_revenue_jpy": { "value": 4500000, "label": "Doanh thu Dự kiến" },
  "api_cost_jpy": { "value": 12500, "budget_pct": 82, "budget_annual_man": 100 }
}
```

---

## SSE — Realtime events

File: `backend/app/api/sse.py`

### `GET /events/stream`

**Headers:** `Accept: text/event-stream`, `Authorization: Bearer ...`

**Query (optional):**

| Param | Mô tả |
| ----- | ----- |
| `workflow_id` | Filter 1 pipeline |
| `event_types` | Comma: `hitl.requested,agent.completed` |

**Event format:**

```
event: agent.completed
id: evt_01HX...
data: {"workflow_id":"550e...","agent_name":"keigo_copywriter","duration_ms":45000,"timestamp":"2026-06-04T10:01:45+09:00"}

event: hitl.requested
id: evt_01HY...
data: {"workflow_id":"550e...","approval_type":"mail","preview_snippet":"FAX受注データ...","company_name":"株式会社小笠原製作所"}
```

**Frontend hook:** `frontend/src/hooks/useSSE.ts` — reconnect exponential backoff.

| Event type | Dashboard consumer |
| ---------- | ------------------ |
| `workflow.started` | Activity Feed |
| `agent.started` / `agent.completed` | Agent Monitor, Workflow node color |
| `hitl.requested` | Approvals badge + toast |
| `hitl.resolved` | Refresh approvals list |
| `workflow.completed` | KPI invalidate |
| `workflow.failed` | Error toast |
| `tool.completed` / `tool.failed` | MCP Integrations (optional) |
| `budget.breaker` | Cost card cảnh báo ([08-observability](../08-observability.md)) |
| `quality.regression` | Banner quality monitor ([08-observability](../08-observability.md)) |

---

## API lớp cơ bắp thực chiến

Endpoint mới (chi tiết request/response tại các doc tương ứng — đây là bảng tổng hợp để Frontend codegen).

| Method · Path | Mục đích | Doc |
| ------------- | -------- | --- |
| `GET/PUT /settings/autonomy` | Ngưỡng auto-send, trust, % audit | [08](./08-trust-and-autonomy.md) |
| `GET /dashboard/autonomy` | Auto-send rate, segment tier, audit defect | [08](./08-trust-and-autonomy.md) |
| `GET/PUT /settings/sequences` | Định nghĩa follow-up sequence | [09](./09-engagement-engine.md) |
| `GET /workflows/{id}/conversation` | Thread + intent + booking | [09](./09-engagement-engine.md) |
| `POST /workflows/{id}/booking` | Xác nhận slot → calendar event | [09](./09-engagement-engine.md) |
| `POST /workflows/{id}/outcome` | Human nhập kết quả Genba (won/lost) | [10](./10-learning-flywheel.md) |
| `GET /accounts/{corporate_number}` | Account memory (lịch sử chạm) | [10](./10-learning-flywheel.md) |
| `POST /compliance/suppress` · `DELETE /compliance/suppress/{corporate_number}` | Quản lý suppression | [09-sec](../09-security-compliance.md) |
| `GET /compliance/opt-out/{token}` | Public — xử lý hủy nhận (特電法) | [09-sec](../09-security-compliance.md) |
| `GET /dashboard/observability` | Trace summary, cost, quality monitors | [08-obs](../08-observability.md) |

**Bounce:** IMAP poller parse DSN trong `/internal/jobs/inbound-poll` → suppress + cảnh báo (Titan không có webhook — [09-security-compliance](../09-security-compliance.md)).

**`POST /approvals/{workflow_id}`** mở rộng body: khi `decision=rejected`, thêm `reject_reasons: RejectReason[]`.

---

## Webhooks (inbound)

Prefix: `/webhooks` — không nằm `/api/v1`

### Inbound email — IMAP poller (Titan, **không có webhook**)

**Phase:** 2  
Titan Email là mailbox hosting, **không phát webhook** → reply được bắt bằng **IMAP poller nội bộ** `POST /internal/jobs/inbound-poll` (cron ~2 phút, xem [Internal jobs](#internal-jobs)), không phải endpoint công khai. Poller chuẩn hóa về **đúng payload dưới** rồi chạy cùng server logic.

**Payload (normalized — poller sinh ra):**

```json
{
  "message_id": "<msgid@titan>",
  "in_reply_to": "<outbound_msgid@titan>",   // = execution.message_id đã lưu
  "from": "yamamoto@example.co.jp",
  "subject": "Re: 伝票入力の件",
  "body_text": "ご提案ありがとうございます。詳細をお聞きしたいです。",
  "received_at": "2026-06-10T09:00:00+09:00",
  "kind": "reply"                              // reply | bounce | ooo_autoreply
}
```

**Server logic:**

1. Map `in_reply_to` (header `In-Reply-To`/`References`) → `workflow_id`
2. `kind=bounce` (mail DSN) → suppress (`reason=bounced`), không resume; `kind=ooo_autoreply` → bỏ qua
3. `kind=reply` → SDR classify intent ([09-engagement](./09-engagement-engine.md)) → resume `conversation_handler` / `wait_response`

> Chi tiết IMAP poller (watermark UID, parse DSN, threading): tool `poll_inbox` ([04 § poll_inbox](./04-agent-tools-mcp.md), [10-tooling-and-cost.md](../10-tooling-and-cost.md)).

---

### `POST /webhooks/slack/interactions`

**Phase:** 1 (optional) — nút Approve/Reject trên Slack mirror `POST /approvals/{id}`

Payload Slack Block Actions → parse → forward ApprovalSubmitRequest.

---

## Internal jobs

Prefix: `/internal` — `X-Internal-Job-Key` required

| Method | Path | Mô tả |
| ------ | ---- | ----- |
| POST | `/internal/jobs/senses-scan` | Cron 15 phút |
| POST | `/internal/jobs/inbound-poll` | **IMAP poll Titan ~2 phút** — bắt reply/bounce, resume |
| POST | `/internal/jobs/wait-response-poll` | Daily — timeout 14 ngày |
| POST | `/internal/jobs/kpi-rollup` | Aggregate KPI tables |

---

## Tools & Knowledge API

### `GET /tools/health`

Xem [04-agent-tools-mcp.md](./04-agent-tools-mcp.md).

### `GET /knowledge/case-studies`

**Response:** Array 4 CS (`CS-001`..`CS-004`) — nội dung [03-agent-prompts](./03-agent-prompts.md)

### `PUT /knowledge/prompts/{prompt_key}`

**Body:** `{ "content": "...", "version": "v2" }` — Prompt Master Dashboard

---

## Error codes

| Code | HTTP | Mô tả |
| ---- | ---- | ----- |
| `WORKFLOW_NOT_FOUND` | 404 | UUID không tồn tại |
| `WORKFLOW_NOT_INTERRUPTED` | 409 | Resume khi graph không paused |
| `APPROVAL_VERSION_CONFLICT` | 409 | Stale approval_version |
| `INVALID_DECISION` | 422 | Validation decision/notes |
| `GRAPH_EXECUTION_FAILED` | 500 | LangGraph node exception |
| `MCP_UNAVAILABLE` | 503 | Tool server down |
| `UNAUTHORIZED` | 401 | Missing/invalid token |
| `RATE_LIMITED` | 429 | Quá giới hạn request |

---

## OpenAPI file structure

```text
backend/
├── app/
│   └── api/
│       └── v1/
│           ├── router.py          # include all routers
│           └── endpoints/
│               ├── workflows.py
│               ├── approvals.py
│               ├── agents.py
│               ├── dashboard.py
│               └── knowledge.py
├── app/schemas/                   # Pydantic models = OpenAPI components
│   ├── workflow.py
│   ├── approval.py
│   └── dashboard.py
└── openapi.json                   # fastapi openapi() export
```

**FastAPI:** models Pydantic v2 → auto OpenAPI. Export:

```bash
python -c "from app.main import app; import json; print(json.dumps(app.openapi()))" > openapi.json
```

---

## Frontend type generation

```text
frontend/
├── package.json                   # script: "generate:api"
└── src/
    ├── types/
    │   ├── api.generated.ts       # openapi-typescript output
    │   └── workflow.ts            # re-export + UI helpers
    └── lib/
        └── api-client.ts          # typed fetch wrapper
```

**`package.json` script:**

```json
{
  "scripts": {
    "generate:api": "openapi-typescript ../backend/openapi.json -o src/types/api.generated.ts"
  }
}
```

**`api-client.ts` pattern:**

```typescript
import type { paths } from "@/types/api.generated";

type CreateWorkflowBody =
  paths["/api/v1/workflows"]["post"]["requestBody"]["content"]["application/json"];
type CreateWorkflowResponse =
  paths["/api/v1/workflows"]["post"]["responses"][201]["content"]["application/json"];

export async function createWorkflow(body: CreateWorkflowBody): Promise<CreateWorkflowResponse> {
  const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/workflows`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await parseApiError(res);
  return res.json();
}
```

---

## Luồng tích hợp Frontend (tóm tắt)

```mermaid
sequenceDiagram
    participant FE as Next.js Dashboard
    participant API as FastAPI /api/v1
    participant SSE as /events/stream
    participant G as LangGraph

    FE->>API: POST /workflows
    API->>G: ainvoke
    G-->>SSE: agent.* events
    SSE-->>FE: Live Feed + Workflow UI

    G-->>SSE: hitl.requested
    FE->>API: GET /approvals
    FE->>API: POST /approvals/{id}
    API->>G: aupdate_state + resume
    G-->>SSE: hitl.resolved, workflow.*
```

---

## Phase rollout — endpoints

| Endpoint | P1 | P2 | P3 |
| -------- | -- | -- | -- |
| POST /workflows | ✅ | ✅ | ✅ |
| GET /workflows, GET /workflows/{id} | ✅ | ✅ | ✅ |
| GET /workflows/{id}/graph-history | ✅ | ✅ | ✅ |
| GET/POST /approvals | ✅ mail | + proposal | ✅ |
| GET /events/stream | ✅ | ✅ | ✅ |
| POST /agents/senses/scan | ✅ | ✅ | ✅ |
| GET /dashboard/kpi, /agents/stats | ✅ | ✅ | ✅ |
| PATCH /workflows/{id}/interest | — | ✅ | ✅ |
| `/internal/jobs/inbound-poll` (IMAP Titan) | — | ✅ | ✅ |
| GET /tools/health | ✅ | ✅ | ✅ |
| GET/PUT /knowledge/* | partial | ✅ | ✅ |
| POST /internal/jobs/* | ✅ | ✅ | ✅ |

---

## Checklist triển khai

Xem [README.md § Checklist triển khai](../README.md#checklist-triển-khai) — mục **API & UI**.

---

## Tài liệu liên quan

- [02-agent-responsibility.md](./02-agent-responsibility.md) — State Contract (OpenAPI mirror)
- [05-agent-graph-flow.md](./05-agent-graph-flow.md) — Graph resume semantics
- [04-agent-tools-mcp.md](./04-agent-tools-mcp.md) — `/tools/health`
- [03-agent-prompts.md](./03-agent-prompts.md) — Knowledge API content
- [08-trust-and-autonomy.md](./08-trust-and-autonomy.md) — autonomy API & schema mở rộng
- [09-engagement-engine.md](./09-engagement-engine.md) — conversation/booking API
- [10-learning-flywheel.md](./10-learning-flywheel.md) — outcome/accounts API
- [08-observability.md](../08-observability.md) · [09-security-compliance.md](../09-security-compliance.md) — observability & compliance API
- [07-deployment.md](../07-deployment.md) — Deploy & auth
- [control-dashboard.md](../UI/control-dashboard.md) — UI screens
- [README.md](../README.md) — Mục lục & checklist
