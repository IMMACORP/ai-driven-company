# 05 — LangGraph Flow: Compile, Checkpoints & HITL

Tài liệu mô tả **đồ thị LangGraph đầy đủ** — State schema + reducers, danh sách node/edge, checkpoint PostgreSQL, điểm interrupt HITL và API resume. Bám [02-agent-responsibility.md](./02-agent-responsibility.md), [03-agent-prompts.md](./03-agent-prompts.md), [04-agent-tools-mcp.md](./04-agent-tools-mcp.md) và [01-architect.md](../01-architect.md).

**Workflow ID (Dashboard):** `Outbound B2B Sales Flow v2.6`

---

## Mục đích

Planner Agent sử dụng metadata điều phối độc lập, và `ClientProfileObject` vẫn chủ yếu chứa thông tin lead/proposal. Lớp dữ liệu `planner_strategies` và `planner_runs` được lưu ngoài Luồng chính để không làm loãng state node.

| Câu hỏi | Trả lời tại đây |
| -------- | ---------------- |
| Graph có bao nhiêu node, chạy theo thứ tự nào? | Sơ đồ & bảng node |
| State lưu / merge thế nào giữa các bước? | [02 § State Contract](./02-agent-responsibility.md#shared-state-contract) + reducers bên dưới |
| HITL dừng và tiếp tục ra sao? | Interrupt + `approvals.py` |
| Cron scan vs pipeline từng lead? | Hai entry point |
| Lỗi node xử lý thế nào? | Retry, archive, escalation |

---

## Hai graph trong hệ thống

| Graph | File | Entry | Mục đích |
| ----- | ---- | ----- | -------- |
| **Main Outbound** | `graph/outbound_graph.py` | 1 lead / workflow | Discovery → Profile → Keigo → HITL mail → Send → Proposal |
| **Senses Batch** | `graph/senses_batch_graph.py` | Cron 15 phút | Quét PRONI/Saleshub → spawn N workflow outbound |

Tài liệu này tập trung **Main Outbound**; Senses Batch ghi ở cuối.

---

## Sơ đồ Main Outbound Graph

```mermaid
stateDiagram-v2
    [*] --> ingest_lead

    ingest_lead --> senses_structurer: batch_item
    ingest_lead --> profiler: skip_senses (manual seed)

    senses_structurer --> route_after_discovery

    route_after_discovery --> planner: hot/warm
    route_after_discovery --> cold_pool: cold
    route_after_discovery --> [*]: duplicate

    planner --> profiler: apply thresholds
    planner --> route_after_discovery: update scan params

    profiler --> route_after_profiler

    route_after_profiler --> keigo_copywriter: fit >= 60
    route_after_profiler --> nurture_pool: 40 <= fit < 60
    route_after_profiler --> archive: fit < 40

    keigo_copywriter --> critic_gate

    critic_gate --> keigo_copywriter: block AND revision < 3
    critic_gate --> human_escalation: block AND revision >= 3
    critic_gate --> hitl_mail_gate: needs_human / rủi ro cao
    critic_gate --> compliance_guard: pass + low-risk (auto)

    hitl_mail_gate --> compliance_guard: approved/edited
    hitl_mail_gate --> keigo_copywriter: rejected AND revision < 3
    hitl_mail_gate --> human_escalation: rejected AND revision >= 3
    hitl_mail_gate --> hitl_mail_gate: pending (interrupt)

    compliance_guard --> outbound_sender: clear
    compliance_guard --> human_escalation: suppressed / no footer

    outbound_sender --> wait_response

    wait_response --> conversation_handler: reply
    wait_response --> followup_scheduler: no_reply & còn touch
    wait_response --> [*]: hết touch / declined / timeout

    followup_scheduler --> keigo_copywriter: tới hạn (touch kế)

    conversation_handler --> pitch_architect: interested / booked
    conversation_handler --> hitl_mail_gate: reply cần duyệt
    conversation_handler --> archive: decline

    pitch_architect --> hitl_proposal_gate

    hitl_proposal_gate --> notify_closer: approved
    hitl_proposal_gate --> pitch_architect: rejected
    hitl_proposal_gate --> hitl_proposal_gate: pending (interrupt)

    notify_closer --> [*]: Genba (human)

    cold_pool --> [*]
    nurture_pool --> [*]
    archive --> [*]
    human_escalation --> [*]
```

**Visualizer Dashboard** ([control-dashboard.md](../UI/control-dashboard.md)): map 1:1 node name → icon trạng thái 🟢/🟡/🔵/🔴.

---

## State schema & reducers

**Hợp đồng đầy đủ (`ClientProfileObject`):** [02-agent-responsibility.md § Shared State Contract](./02-agent-responsibility.md#shared-state-contract) — canonical cho API, Frontend types và Postgres `state_snapshot`.

File `backend/app/graph/state.py` mirror hợp đồng trên và **bổ sung** cho LangGraph:

| Bổ sung | Kiểu | Mục đích |
| ------- | ---- | -------- |
| `thread_id` | `str` | LangGraph thread = `workflow_id` |
| `errors` | `Annotated[list, operator.add]` | Reducer append lỗi node |
| `events` | `Annotated[list, operator.add]` | Audit trail → SSE |
| `AgentNode`, `PipelineStatus` | `Literal[...]` | Enums compile-time (danh sách node/status khớp bảng dưới) |

### Quy tắc merge

| Namespace | Node được ghi | Ghi đè hay merge |
| --------- | --------------- | ---------------- |
| `discovery` | `senses_structurer`, `ingest_lead` | Ghi đè once |
| `profile` | `profiler` | Ghi đè once |
| `outreach` | `keigo_copywriter` | Ghi đè; `revision_count` increment |
| `grounding`, `critic`, `autonomy` | `critic_gate` | Ghi đè once / draft ([08](./08-trust-and-autonomy.md)) |
| `approvals` | `hitl_*`, API external | Patch field (+ `reject_reasons`) |
| `compliance` | `compliance_guard` | Patch field ([09-sec](../09-security-compliance.md)) |
| `execution` | `outbound_sender`, webhook | Patch field |
| `engagement` | `followup_scheduler` | Patch; `touches` append ([09](./09-engagement-engine.md)) |
| `conversation` | `conversation_handler`, webhook | `thread` append; patch intent/booking |
| `errors`, `events` | Mọi node | Append (reducer) |

---

## Máy trạng thái `pipeline_status`

```mermaid
flowchart LR
    discovered --> profiled
    profiled --> drafted
    drafted --> pending_approval
    pending_approval --> sent
    sent --> awaiting_reply
    awaiting_reply --> interested
    interested --> proposal_ready
    proposal_ready --> closed

    awaiting_reply --> nurturing_followup
    nurturing_followup --> drafted

    discovered --> archived
    profiled --> nurturing
    profiled --> archived
    pending_approval --> escalated
    awaiting_reply --> archived
```

| Chuyển trạng thái | Node trigger |
| ----------------- | ------------ |
| → `discovered` | `senses_structurer` / `ingest_lead` |
| → `profiled` | `profiler` |
| → `drafted` | `keigo_copywriter` |
| → `pending_approval` | enter `hitl_mail_gate` (interrupt) |
| → `sent` | `outbound_sender` success |
| → `awaiting_reply` | sau send (default) |
| → `interested` | webhook / human flag / `conversation_handler` |
| → `nurturing_followup` | `followup_scheduler` (chờ touch kế) |
| → `proposal_ready` | `pitch_architect` |
| → `closed` | `notify_closer` ack |
| → `archived` / `nurturing` / `escalated` | routing side nodes |

---

## Danh sách Node

| Node | File | Input State | Output / side effect |
| ---- | ---- | ----------- | -------------------- |
| `ingest_lead` | `nodes/ingest.py` | `workflow_id`, raw hoặc manual | Khởi tạo state; set `current_node` |
| `senses_structurer` | `nodes/senses.py` | raw listing | `discovery.*`; tools: [04](./04-agent-tools-mcp.md) |
| `planner` | `nodes/planner.py` *(hoặc scheduler/service riêng)* | `workflow metadata`, dashboard metrics, planner run history | `planner_strategies`, `planner_runs`, optional `workflow.strategy_id` |
| `profiler` | `nodes/profiler.py` | `discovery` | `profile.*`; MCP crawl + registry |
| `keigo_copywriter` | `nodes/copywriter.py` | `discovery`, `profile` | `outreach.*`; RAG only |
| `critic_gate` | `nodes/critic_gate.py` | `outreach`, `discovery`, `profile` | `grounding.*`, `critic.*`, `autonomy.*` ([08](./08-trust-and-autonomy.md)) |
| `hitl_mail_gate` | `nodes/hitl_mail.py` | `outreach`, `critic` | **interrupt**; SSE + Slack |
| `compliance_guard` | `nodes/compliance.py` | `discovery.corporate_number`, `outreach` | `compliance.*`; suppression + footer + idempotent ([09-sec](../09-security-compliance.md)) |
| `outbound_sender` | `nodes/outbound.py` | `outreach`, `compliance` | `execution.*`; `send_outbound_email` |
| `wait_response` | `nodes/wait_response.py` | `execution`, `engagement` | **interrupt**; reply/timeout |
| `followup_scheduler` | `nodes/followup.py` | `execution`, `engagement` | `engagement.*`; lịch touch kế ([09](./09-engagement-engine.md)) |
| `conversation_handler` | `nodes/conversation.py` | `conversation`, `profile` | `conversation.*`; intent + booking ([09](./09-engagement-engine.md)) |
| `pitch_architect` | `nodes/architect.py` | `profile`, `outreach` | `proposal.*`; PPTX tool |
| `hitl_proposal_gate` | `nodes/hitl_proposal.py` | `proposal` | **interrupt** #2 |
| `notify_closer` | `nodes/notify_closer.py` | full state | Slack + Dashboard task; không LLM |
| `cold_pool` | `nodes/pools.py` | `discovery` | Lưu bảng `cold_leads` |
| `nurture_pool` | `nodes/pools.py` | `profile` | Lưu `nurture_leads`; không Keigo |
| `archive` | `nodes/pools.py` | any | `pipeline_status=archived` |
| `human_escalation` | `nodes/pools.py` | `outreach`, notes | `pipeline_status=escalated`; task human |

> **Node mở rộng (lớp cơ bắp thực chiến)** — định nghĩa chi tiết ở tài liệu riêng, cùng routing & mermaid:
> `critic_gate` (giữa `keigo_copywriter` ↔ `hitl_mail_gate`, [08](./08-trust-and-autonomy.md)) ·
> `followup_scheduler`, `conversation_handler` (nhánh `wait_response`, [09](./09-engagement-engine.md)) ·
> `compliance_guard` (trước `outbound_sender`, [09-security-compliance](../09-security-compliance.md)) ·
> `contact_discovery` + `prefilter` (Senses Batch, nguồn houjin/Excel P1 — tìm homepage→email + loại lead, [11-lead-sources](./11-lead-sources.md)).

---

## Conditional edges

File: `backend/app/graph/edges/routing.py`

**Logic routing đầy đủ:** [02-agent-responsibility.md § Routing & Conditional Edges](./02-agent-responsibility.md#routing--conditional-edges) — không duplicate tại đây.

LangGraph-specific khi compile:

- `route_after_discovery`: duplicate lead → `END` (không spawn workflow)
- `route_after_wait_response`: `no_reply` / `declined` → `END`; poll lại qua cron hoặc webhook resume
- `hitl_*_gate`: pending → self-loop, graph **interrupted** cho đến `POST /approvals`

---

## Compile graph

File: `backend/app/graph/graph.py`

```python
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.postgres import PostgresSaver
from app.graph.state import GraphState
from app.graph.edges.routing import *
from app.graph.nodes import *

def build_outbound_graph(checkpointer: PostgresSaver):
    g = StateGraph(GraphState)

    # Nodes
    g.add_node("ingest_lead", ingest_lead)
    g.add_node("senses_structurer", senses_structurer)
    g.add_node("profiler", profiler)
    g.add_node("keigo_copywriter", keigo_copywriter)
    g.add_node("critic_gate", critic_gate)              # [08]
    g.add_node("hitl_mail_gate", hitl_mail_gate)
    g.add_node("compliance_guard", compliance_guard)    # [09-sec]
    g.add_node("outbound_sender", outbound_sender)
    g.add_node("wait_response", wait_response)
    g.add_node("followup_scheduler", followup_scheduler)  # [09]
    g.add_node("conversation_handler", conversation_handler)  # [09]
    g.add_node("pitch_architect", pitch_architect)
    g.add_node("hitl_proposal_gate", hitl_proposal_gate)
    g.add_node("notify_closer", notify_closer)
    g.add_node("cold_pool", cold_pool)
    g.add_node("nurture_pool", nurture_pool)
    g.add_node("archive", archive)
    g.add_node("human_escalation", human_escalation)

    g.set_entry_point("ingest_lead")

    g.add_conditional_edges("ingest_lead", route_ingest, {
        "senses": "senses_structurer",
        "profiler": "profiler",
    })
    g.add_conditional_edges("senses_structurer", route_after_discovery, {
        "profiler": "profiler",
        "cold_pool": "cold_pool",
        "archive": "archive",
        END: END,
    })
    g.add_conditional_edges("profiler", route_after_profiler, {
        "keigo_copywriter": "keigo_copywriter",
        "nurture_pool": "nurture_pool",
        "archive": "archive",
    })
    g.add_edge("keigo_copywriter", "critic_gate")
    g.add_conditional_edges("critic_gate", route_after_critic, {
        "compliance_guard": "compliance_guard",
        "hitl_mail_gate": "hitl_mail_gate",
        "keigo_copywriter": "keigo_copywriter",
        "human_escalation": "human_escalation",
    })
    g.add_conditional_edges("hitl_mail_gate", route_after_hitl_mail, {
        "compliance_guard": "compliance_guard",
        "keigo_copywriter": "keigo_copywriter",
        "human_escalation": "human_escalation",
        "hitl_mail_gate": "hitl_mail_gate",
    })
    g.add_conditional_edges("compliance_guard", route_after_compliance, {
        "outbound_sender": "outbound_sender",
        "human_escalation": "human_escalation",
    })
    g.add_edge("outbound_sender", "wait_response")
    g.add_conditional_edges("wait_response", route_after_wait_response, {
        "conversation_handler": "conversation_handler",
        "followup_scheduler": "followup_scheduler",
        "wait_response": "wait_response",
        END: END,
    })
    g.add_edge("followup_scheduler", "keigo_copywriter")
    g.add_conditional_edges("conversation_handler", route_after_conversation, {
        "pitch_architect": "pitch_architect",
        "hitl_mail_gate": "hitl_mail_gate",
        "archive": "archive",
    })
    g.add_edge("pitch_architect", "hitl_proposal_gate")
    g.add_conditional_edges("hitl_proposal_gate", route_after_proposal_hitl, {
        "notify_closer": "notify_closer",
        "pitch_architect": "pitch_architect",
        "hitl_proposal_gate": "hitl_proposal_gate",
    })
    g.add_edge("notify_closer", END)
    g.add_edge("cold_pool", END)
    g.add_edge("nurture_pool", END)
    g.add_edge("archive", END)
    g.add_edge("human_escalation", END)

    return g.compile(
        checkpointer=checkpointer,
        interrupt_before=["hitl_mail_gate", "hitl_proposal_gate", "wait_response"],
    )
```

### Phase flags (feature toggle)

```python
PHASE_1_NODES = {"ingest_lead", "senses_structurer", "keigo_copywriter",
                 "critic_gate", "hitl_mail_gate", "compliance_guard",
                 "outbound_sender", "archive", "cold_pool"}
# Profiler stub: ingest route_ingest → profiler với profile từ seeder
# critic_gate + compliance_guard vào ngay P1: grounding/Keigo QA + suppression/footer/idempotent

PHASE_2_ADD = {"profiler", "wait_response", "pitch_architect",
               "hitl_proposal_gate", "notify_closer", "nurture_pool", "human_escalation",
               "followup_scheduler", "conversation_handler"}  # lớp engagement ([09])
```

---

## Checkpointer (PostgreSQL)

```mermaid
flowchart LR
    LG[LangGraph Engine] -->|read/write checkpoint| CP[(langgraph_checkpoints)]
    LG -->|thread_id = workflow_id| WF[workflows table]
    API[approvals.py] -->|update state + invoke resume| LG
    FE[Dashboard SSE] -->|subscribe| LG
```

**Cấu hình:**

```python
# backend/app/core/database.py
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

async def get_checkpointer():
    return AsyncPostgresSaver.from_conn_string(settings.DATABASE_URL)
```

**Migration:** [`schemas/migrations/003_workflows.sql`](../../schemas/migrations/003_workflows.sql), [`005_langgraph_checkpoints.sql`](../../schemas/migrations/005_langgraph_checkpoints.sql). Thiết kế bảng & ERD: [data/07-database-schema.md](../data/07-database-schema.md).

**Quy tắc:**

- Mỗi lead = 1 `thread_id` = `workflow_id` (UUID).
- Resume HITL: `graph.ainvoke(None, config={"configurable": {"thread_id": workflow_id}})`.
- Không xóa checkpoint khi archive — giữ audit.

---

## HITL: Interrupt & Resume

```mermaid
sequenceDiagram
    participant G as LangGraph
    participant H as hitl_mail_gate
    participant API as approvals.py
    participant FE as Dashboard / Slack
    participant U as Human reviewer

    G->>H: run node
    H->>H: pipeline_status = pending_approval
    H->>FE: SSE hitl.requested + Slack webhook
    G-->>G: interrupt_before → PAUSE

    U->>FE: Approve / Reject / Edit
    FE->>API: POST /api/v1/approvals/{workflow_id}
    API->>API: patch approvals.* (+ optional edit outreach)
    API->>G: ainvoke resume (thread_id)

    alt approved
        G->>G: outbound_sender
    else rejected
        G->>G: keigo_copywriter (Self-Refine)
    end
```

### Node `hitl_mail_gate`

```python
async def hitl_mail_gate(state: GraphState) -> dict:
    return {
        "current_node": "hitl_mail_gate",
        "pipeline_status": "pending_approval",
        "approvals": {
            **state.get("approvals", {}),
            "mail_status": state.get("approvals", {}).get("mail_status", "pending"),
        },
        "events": [{
            "type": "hitl.requested",
            "approval_type": "mail",
            "workflow_id": state["workflow_id"],
            "preview": state["outreach"]["subject_line"],
        }],
    }
    # Graph paused by interrupt_before — không gọi LLM
```

### API Resume

File: `backend/app/api/v1/endpoints/approvals.py`

```python
@router.post("/{workflow_id}")
async def submit_approval(workflow_id: str, body: ApprovalRequest):
    # body: mail_status | proposal_status, reviewer_notes, optional edited draft
    config = {"configurable": {"thread_id": workflow_id}}
    current = await graph.aget_state(config)

    patch = build_approval_patch(body)
    await graph.aupdate_state(config, patch)

    # Resume từ checkpoint — LangGraph tiếp tục từ interrupt
    await graph.ainvoke(None, config)
    return {"status": "resumed", "workflow_id": workflow_id}
```

| `mail_status` | Resume → |
| ------------- | -------- |
| `approved` | `outbound_sender` |
| `edited` | lưu draft human → `outbound_sender` |
| `rejected` | `keigo_copywriter` nếu `revision_count < 3` |
| `rejected` (≥3) | `human_escalation` |

Tương tự `hitl_proposal_gate` với `proposal_status`.

---

## Self-Refine Loop (Keigo)

```mermaid
flowchart LR
    K[keigo_copywriter] --> H[hitl_mail_gate]
    H -->|reject| K2[keigo_copywriter revision+1]
    K2 --> H2[hitl_mail_gate]
    H2 -->|reject x3| E[human_escalation]
```

**Node patch khi reject:**

```python
async def keigo_copywriter(state: GraphState) -> dict:
    notes = state["approvals"].get("mail_reviewer_notes")
    revision = state.get("outreach", {}).get("revision_count", 0)
    if notes:
        revision += 1
    # ... LLM với prompt Self-Refine [03-agent-prompts]
    return {
        "outreach": {..., "revision_count": revision},
        "pipeline_status": "drafted",
        "approvals": {**state["approvals"], "mail_status": "pending"},
    }
```

---

## Entry points & trigger

| Trigger | Endpoint / Job | Graph | Ghi chú |
| ------- | -------------- | ----- | ------- |
| Cron scan (**P1: houjin.info**) | `POST /internal/jobs/senses-scan` | Senses Batch → contact discovery → pre-filter → spawn | Mỗi 15 phút; nguồn free ([11-lead-sources](./11-lead-sources.md)) |
| Import Excel (**P1**) | `POST /api/v1/agents/leads/import-excel` | load → dedupe → spawn | File chuẩn bị sẵn |
| New lead manual | `POST /api/v1/agents/workflows` | Outbound từ `ingest_lead` | Dashboard test |
| Skip Senses | body `{ "profile_seed": {...} }` | `ingest` → `profiler` | Phase 1 MVP |
| HITL resume | `POST /api/v1/approvals/{id}` | Resume interrupted thread | |
| Customer reply | `POST /internal/jobs/inbound-poll` (IMAP Titan) | Patch `execution` → resume `wait_response`/`conversation_handler` | Cron ~2 phút |
| Mark interested | `PATCH /api/v1/workflows/{id}/interest` | Human flag → `pitch_architect` | |

### Senses Batch (spawn)

```python
async def senses_batch_job():
    raw = await tools.scan_all_platforms()
    for item in raw["new_leads"]:
        workflow_id = str(uuid4())
        await outbound_graph.ainvoke(
            {"workflow_id": workflow_id, "_raw_listing": item},
            config={"configurable": {"thread_id": workflow_id}},
        )
        # Mỗi invoke = graph riêng; Dashboard list workflows
```

---

## Node `wait_response`

**Interrupt** tại node này — graph sleep cho đến webhook hoặc timeout (14 ngày).

```python
WAIT_RESPONSE_TIMEOUT_DAYS = 14

async def wait_response(state: GraphState) -> dict:
    resp = state.get("execution", {}).get("customer_response")
    if resp:
        return {"pipeline_status": "interested" if resp == "interested" else "archived"}
    sent_at = parse(state["execution"]["sent_at"])
    if days_since(sent_at) > WAIT_RESPONSE_TIMEOUT_DAYS:
        return {
            "execution": {**state["execution"], "customer_response": "no_reply"},
            "pipeline_status": "archived",
        }
    return {"pipeline_status": "awaiting_reply"}
```

Scheduled job quét `awaiting_reply` workflows → gọi `ainvoke` resume hàng ngày.

---

## Observability (SSE)

Mỗi node emit qua reducer `events[]`; `sse.py` fan-out:

| Event | Khi nào |
| ----- | ------- |
| `workflow.started` | `ingest_lead` |
| `agent.started` / `agent.completed` | mỗi agent node |
| `hitl.requested` | trước interrupt |
| `hitl.resolved` | sau `approvals.py` |
| `workflow.completed` | END |
| `workflow.failed` | exception + retry policy |

**Workflow Monitor** đọc `current_node` + checkpoint history → highlight path (🟢 Done / 🟡 Processing / 🔵 PAUSED).

---

## Error handling trong graph

| Tình huống | Hành vi |
| ---------- | ------- |
| MCP tool fail (Profiler) | Retry 1x trong node; fail → `fit_score=0`, route `archive` + `errors` log |
| LLM JSON parse fail | Retry prompt strict JSON; 2 fail → node error → SSE `agent.failed` |
| Mail send fail | `execution.send_error`; không advance; alert Dashboard |
| Interrupt resume race | `approvals.py` idempotency key `workflow_id + approval_version` |

```python
from langgraph.types import RetryPolicy

g.add_node("profiler", profiler, retry=RetryPolicy(max_attempts=2, initial_interval=2.0))
```

---

## Mapping file ↔ design

| Design | Path |
| ------ | ---- |
| State | `backend/app/graph/state.py` |
| Compile | `backend/app/graph/graph.py` |
| Outbound build | `backend/app/graph/outbound_graph.py` |
| Senses batch | `backend/app/graph/senses_batch_graph.py` |
| Nodes | `backend/app/graph/nodes/*.py` |
| Routing | `backend/app/graph/edges/routing.py` |
| Checkpointer | `backend/app/core/database.py` |
| Trigger API | `backend/app/api/v1/endpoints/agents.py` |
| HITL API | `backend/app/api/v1/endpoints/approvals.py` |
| SSE | `backend/app/api/sse.py` |

---

## Checklist triển khai

Xem [README.md § Checklist triển khai](../README.md#checklist-triển-khai) — mục **Backend graph** và **Phase 2/3**.

---

## Tài liệu liên quan

- [02-agent-responsibility.md](./02-agent-responsibility.md) — State Contract & routing canonical
- [03-agent-prompts.md](./03-agent-prompts.md) — LLM nodes & Self-Refine
- [04-agent-tools-mcp.md](./04-agent-tools-mcp.md) — Tool calls trong nodes
- [06-agent-api-contract.md](./06-agent-api-contract.md) — Trigger & resume API
- [08-trust-and-autonomy.md](./08-trust-and-autonomy.md) — `critic_gate` & routing tự chủ
- [09-engagement-engine.md](./09-engagement-engine.md) — `followup_scheduler`, `conversation_handler`
- [09-security-compliance.md](../09-security-compliance.md) — `compliance_guard`
- [07-deployment.md](../07-deployment.md) — Cron, Docker, RDS
- [data/07-database-schema.md](../data/07-database-schema.md) — Bảng workflows & checkpoints
- [README.md](../README.md) — Mục lục design docs
- [control-dashboard.md](../UI/control-dashboard.md) — Workflow Visualizer & HITL UI
