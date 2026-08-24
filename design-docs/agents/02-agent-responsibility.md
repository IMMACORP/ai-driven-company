# 02 — Trách Nhiệm & Hợp Đồng Agent (Agent Responsibility)

Tài liệu này mô tả **nhiệm vụ cụ thể, ranh giới trách nhiệm, đầu vào/đầu ra và hợp đồng trạng thái (State Contract)** của từng Agent trong **AI Revenue Squad**. Nội dung được suy ra trực tiếp từ [00-Overview.md](../00-Overview.md) (cơ cấu đội ngũ & quy trình Sales Funnel) và [01-architect.md](../01-architect.md) (LangGraph Stateful Graph, Tech Stack, cấu trúc thư mục).

---

## Mục đích tài liệu

| Câu hỏi                                      | Trả lời tại đây                         |
| -------------------------------------------- | --------------------------------------- |
| Agent nào làm gì, **không** làm gì?          | Mục *Ranh giới trách nhiệm* từng Agent  |
| Agent đọc/ghi trường nào trong Shared State? | Mục *State Contract*                    |
| Agent dùng Tool/MCP nào?                     | Mục *Công cụ được phép*                 |
| Khi nào chuyển sang Agent tiếp theo?         | Mục *Điều kiện chuyển tiếp* & *Routing* |
| Con người can thiệp ở đâu?                   | Mục *HITL Touchpoints*                  |

---

## Tổng quan luồng trách nhiệm

```mermaid
flowchart LR
    subgraph Discovery [Khám phá]
        S[Senses Agent]
    end

    subgraph Enrichment [Làm giàu dữ liệu]
        P[Profiler Agent]
    end

    subgraph Outreach [Tiếp cận]
        K[Keigo Copywriter]
        HITL1{HITL: Mail Approval}
        OS[Outbound Sender]
    end

    subgraph Closing [Chuẩn bị chốt deal]
        PA[Pitch Architect]
        HITL2{HITL: Proposal Review}
    end

    S -->|Lead thô + pain points| P
    P -->|Hồ sơ SME + điểm tiềm năng| K
    K -->|Draft pitch mail| HITL1
    HITL1 -->|Approved| OS
    HITL1 -->|Rejected / Edit| K

    OS -->|Khách phản hồi quan tâm| PA
    PA -->|Slide proposal| HITL2
    HITL2 -->|Approved| Human[The Ultimate Closer — Genba Meeting]
```

**Nguyên tắc thiết kế:**

1. **Một Agent — một trách nhiệm rõ ràng:** Không Agent nào vừa quét lead vừa viết thư Keigo.
2. **State là hợp đồng duy nhất giữa các Agent:** Giao tiếp qua `ClientProfileObject` trong PostgreSQL Checkpointer, không gọi trực tiếp lẫn nhau.
3. **HITL chỉ ở điểm uy tín:** Gửi mail ra ngoài và proposal trước khách — con người duyệt, AI không tự quyết.

> **Lớp mở rộng (cơ bắp thực chiến):** tài liệu này là khung xương 5 Agent. Các lớp bổ sung mở rộng State Contract & graph: [08-trust-and-autonomy](./08-trust-and-autonomy.md) (Critic Gate + tự chủ tiệm tiến — chuyển HITL từ *in-the-loop* sang *on-the-loop*), [09-engagement-engine](./09-engagement-engine.md) (follow-up + SDR hội thoại), [10-learning-flywheel](./10-learning-flywheel.md) (outcome → calibrate/bandit/memory), [09-security-compliance](../09-security-compliance.md) (compliance + `compliance_guard`).

---

## Shared State Contract

Định nghĩa tại `backend/app/graph/state.py`. Mỗi Agent **chỉ được ghi** vào namespace của mình; đọc các trường upstream đã được validate.

Planner Agent sử dụng một lớp metadata độc lập để quản lý chiến lược và PDCA. Trong khi `ClientProfileObject` vẫn giữ focus vào hồ sơ khách hàng và luồng outbound, Planner lưu:

- `planner.strategy` / `planner.run` (bảng riêng trong PostgreSQL)
- `workflow.strategy_id`, `workflow.strategy_version`, `workflow.experiment_tag`
- optional `planner_advice`

```typescript
// Đồng bộ với frontend/src/types — rút gọn cho design doc
interface ClientProfileObject {
  // Metadata luồng
  workflow_id: string;
  current_node: AgentNode;
  pipeline_status:
    | "discovered" | "profiled" | "drafted" | "pending_approval"
    | "sent" | "awaiting_reply" | "interested" | "proposal_ready"
    | "closed" | "archived" | "nurturing" | "nurturing_followup" | "escalated";
  segment_key?: string;            // industry|CS|tone — dùng cho trust/bandit ([10])

  // --- Senses Agent writes ---
  discovery: {
    source_platform: "houjin" | "excel" | "proni" | "saleshub" | "linkedin" | "web" | "manual";
    raw_lead_id: string;
    company_name: string;
    corporate_number?: string;     // 法人番号 — canonical identity ([09-security-compliance])
    name_normalized?: string;      // tên chuẩn hóa 全角/半角 + hậu tố pháp nhân
    directory_url?: string;        // houjin.info detail ([11-lead-sources])
    homepage_url?: string;         // contact discovery
    contact_channel?: "email" | "form" | "none";   // kênh tiếp cận tìm được
    posted_need?: string;          // Ví dụ: "Cần tối ưu nhập liệu Fax → Excel"
    pain_points_raw: string[];
    discovered_at: ISO8601;
    lead_temperature: "cold" | "warm" | "hot";
  };

  // --- Profiler Agent writes ---
  profile: {
    employee_count?: number;
    industry: string;
    tech_stack: string[];
    legacy_system_flags: string[]; // VD: "fax_workflow", "excel_manual"
    financial_signals?: string;
    fit_score: number;             // 0–100 (calibrated từ outcome — [10-learning-flywheel])
    subscores?: {                  // phân rã fit_score — minh bạch & tinh chỉnh ([10])
      pain_match: number; budget_signal: number; timing: number;
      legacy_fit: number; reachability: number;
    };
    recommended_package: string;     // VD: "Simple ERP", "Logistics Multi-Agent"
    recommended_case_study_id: string; // CS-001 .. CS-004
    profile_rationale: string;
    profiled_at: ISO8601;
  };

  // --- Keigo Copywriter writes ---
  outreach: {
    pitch_mail_draft: string;      // Tiếng Nhật — Keigo
    subject_line: string;
    tone_profile: "kyoto_formal" | "tokyo_pragmatic";
    referenced_case_study_id: string;
    copywriter_rationale: string;
    revision_count: number;
  };

  // --- HITL / Approvals ---
  approvals: {
    mail_status: "pending" | "approved" | "rejected" | "edited";
    mail_reviewer_notes?: string;
    reject_reasons?: RejectReason[];   // taxonomy có cấu trúc ([08-trust-and-autonomy])
    proposal_status?: "pending" | "approved" | "rejected";
    proposal_file_path?: string;
  };

  // --- Pitch Architect writes ---
  proposal?: {
    slide_deck_path: string;       // .pptx hoặc markdown intermediate
    slide_count: number;
    embedded_case_studies: string[];
    architect_rationale: string;
  };

  // --- Outbound Sender writes ---
  execution?: {
    sent_at?: ISO8601;
    channel: "email" | "platform_message";
    message_id?: string;
    customer_response?: "no_reply" | "interested" | "declined";
  };

  // ===== Lớp cơ bắp thực chiến (extends — chi tiết ở 08/09/10) =====

  // --- Critic Gate writes ([08-trust-and-autonomy]) ---
  grounding?: {
    claims: { text: string; grounded: boolean; source?: string }[];
    violations: string[];          // "ungrounded_claim" | "roi_mismatch" | ...
    grounded: boolean;
  };
  critic?: {
    keigo_score: number;           // 0–100
    rule_violations: string[];
    judge_issues: string[];
    gate_status: "pass" | "block" | "needs_human";
    confidence: number;            // 0–1
  };
  autonomy?: {
    risk_tier: "high" | "medium" | "low";
    decision_mode: "auto" | "human";
    trust_segment_key?: string;
    audit_sampled: boolean;
  };

  // --- Engagement Engine writes ([09-engagement-engine]) ---
  engagement?: {
    sequence_id: string;
    sequence_step: number;
    touches: { step: number; channel: string; sent_at?: ISO8601; message_id?: string }[];
    next_followup_at?: ISO8601;
    max_touches: number;
    stop_reason?: "replied" | "opted_out" | "max_reached" | "bounced" | "human";
  };
  conversation?: {
    thread: { role: "customer" | "sdr"; text: string; at: ISO8601 }[];
    intent: Intent[];
    objections: string[];
    proposed_slots: ISO8601[];
    booking_status: "none" | "proposed" | "confirmed" | "declined";
  };

  // --- Compliance Guard writes ([09-security-compliance]) ---
  compliance?: {
    suppression_hit: boolean;
    consent_basis?: string;
    legal_footer_included: boolean;
    send_idempotency_key?: string; // corporate_number:campaign_id:sequence_step
    channel?: "platform_message" | "email";
  };
}

// Enums phụ trợ
type RejectReason =
  | "wrong_fact" | "roi_overclaim" | "keigo_tone" | "wrong_case_study"
  | "cta_weak" | "too_pushy" | "length" | "personalization_shallow" | "other";
type Intent =
  | "interested" | "request_info" | "pricing_question" | "objection"
  | "not_now" | "wrong_person" | "referral" | "decline" | "ooo_autoreply";
```

---

## Ma trận trách nhiệm tổng hợp

| Agent                | Node file                                           | Trách nhiệm cốt lõi                                         | Đọc State                                                | Ghi State                                                    | Công cụ chính                              |
| -------------------- | --------------------------------------------------- | ----------------------------------------------------------- | -------------------------------------------------------- | ------------------------------------------------------------ | ------------------------------------------ |
| **Senses Agent**     | `nodes/senses.py`                                   | Quét & phát hiện lead B2B Nhật (P1: houjin.info + Excel)    | —                                                        | `discovery.*`                                                | Senses Batch; `search_houjin_directory`, `load_excel_leads`, contact discovery |
| **Profiler Agent**   | `nodes/profiler.py`                                 | Làm giàu hồ sơ, chấm điểm fit                               | `discovery.*`                                            | `profile.*`                                                  | AWS Bedrock, MCP scraper + japan-corp-api  |
| **Keigo Copywriter** | `nodes/copywriter.py`                               | Soạn outbound mail Keigo cá nhân hóa                        | `discovery.*`, `profile.*`                               | `outreach.*`                                                 | Bedrock + RAG Case Studies                 |
| **Planner Agent**    | `nodes/planner.py` *(hoặc scheduler/service riêng)* | Sinh strategy, apply rollout, đánh giá KPI, điều chỉnh PDCA | `workflow metadata`, `dashboard metrics`, `planner_runs` | `planner_strategies`, `planner_runs`, `workflow.strategy_id` | Gen AI + business rules engine             |
| **Pitch Architect**  | `nodes/architect.py`                                | Tạo slide proposal 10–15 trang                              | `profile.*`, `outreach.*`, RAG                           | `proposal.*`                                                 | Markdown→PPTX, template                    |
| **HITL Interceptor** | `edges/routing.py` + API                            | Tạm dừng graph, chờ duyệt                                   | `outreach.*`, `proposal.*`                               | `approvals.*`                                                | FastAPI, Slack/Webhook, Dashboard          |
| **Outbound Sender**  | *(execution node)*                                  | Gửi mail sau khi approved                                   | `outreach.*`, `approvals.mail_status`                    | `execution.*`                                                | Google Workspace / Outlook API             |
| **Critic Gate** ([08](./08-trust-and-autonomy.md)) | `nodes/critic_gate.py`        | Verify fact + QA Keigo; quyết auto/human                   | `outreach.*`, `discovery.*`, `profile.*`                 | `grounding.*`, `critic.*`, `autonomy.*`                      | LLM (nhiệt độ 0) + rule engine             |
| **Follow-up Scheduler** ([09](./09-engagement-engine.md)) | `nodes/followup.py`    | Lên lịch + sinh touch nhắc                                  | `execution.*`, `engagement.*`                            | `engagement.*`                                               | Scheduler (không LLM phần lịch)            |
| **SDR Conversation** ([09](./09-engagement-engine.md)) | `nodes/conversation.py`   | Hội thoại đa lượt, đặt lịch họp                            | `conversation.*`, `profile.*`, RAG                       | `conversation.*`                                             | Bedrock + calendar + RAG                   |
| **Compliance Guard** ([09-sec](../09-security-compliance.md)) | `nodes/compliance.py` | Suppression + footer + idempotent send                     | `discovery.corporate_number`, `outreach.*`               | `compliance.*`                                               | Rule engine (không LLM)                    |

---

## Chi tiết từng Agent

### 1. Senses Agent — Quét & Phát hiện Lead

**Sứ mệnh:** Liên tục "nằm vùng" trên sàn matching và nguồn công khai để thu thập lead SME Nhật có nhu cầu DX hoặc Small SI cần đối tác công n họ.

#### Trách nhiệm

| Làm                                                                       | Không làm                     |
| ------------------------------------------------------------------------- | ----------------------------- |
| **P1 free:** quét **houjin.info** (kind=株式会社, ưu tiên 愛知/東京/岐阜) + import **Excel** | Phân tích sâu website công ty |
| **Contact discovery:** tìm homepage → trích email/`contact_channel` ([11-lead-sources](./11-lead-sources.md)) | Viết email tiếp cận           |
| **Pre-filter 2 tầng** loại công ty không tiềm năng (ICP/quy mô/ngành)     | Chấm điểm fit chi tiết        |
| Gán `lead_temperature`; dedupe theo 法人番号                              | Gửi mail cho khách            |
| *(P2+)* Quét PRONI Aimitsu, Saleshub (sàn trả phí)                        | —                             |

#### Công cụ được phép

- MCP `japan-corp-api`: `search_houjin_directory` (P1), `lookup_corporate_registry` (gBizINFO), `dedupe_leads`; `scan_proni/saleshub_listings` (P2+)
- MCP `scraper`: `find_company_homepage`, `crawl_corporate_site` (Crawl4AI)
- Internal: `load_excel_leads` (P1)
- LangGraph Senses Batch graph (`senses_batch_graph.py`) — cron quét multi-source
- Chi tiết funnel nguồn: [11-lead-sources.md](./11-lead-sources.md)

#### Deliverable

- Danh sách `RawLead` → merge vào `discovery` trên Shared State
- Báo cáo hàng ngày lên Dashboard: số lead thô, số lead hot (tham chiếu [control-dashboard.md](../UI/control-dashboard.md))

#### Điều kiện chuyển tiếp

```
IF discovery.company_name IS NOT NULL
   AND discovery.lead_temperature IN ("warm", "hot")
   AND NOT duplicate(workflow_id)
THEN → Profiler Agent
ELSE → END (lưu cold lead pool) hoặc retry scan
```

#### KPI gợi ý

- Lead thô / ngày
- Tỷ lệ lead hot / tổng lead
- Chi phí API quét / lead

---

### 2. Profiler Agent — Phân tích & Phân loại

**Sứ mệnh:** Biến lead thô thành "bệnh án" SME — tech stack, tín hiệu tài chính, điểm fit và gói sản phẩm đề xuất.

#### Trách nhiệm

| Làm                                                                | Không làm                         |
| ------------------------------------------------------------------ | --------------------------------- |
| Scrape website công ty, đọc báo cáo công khai (nếu có)             | Viết nội dung Keigo               |
| Phân loại legacy vs modern stack                                   | Gửi proposal                      |
| Tính `fit_score` và chọn `recommended_package` từ 4 Case Study RAG | Quyết định gửi mail (thuộc HITL)  |

#### Công cụ được phép

- MCP Crawl4AI — scrape corporate site
- MCP japan-corp-api — registry, Indeed Japan signals
- AWS Bedrock (Sonnet 4.6, escalate Opus 4.8) — suy luận & tổng hợp hồ sơ
- pgvector RAG — so khớp pain point với Case Study catalog

#### Deliverable

- `profile` object đầy đủ trên Shared State
- Cập nhật Workflow Monitor: node Profiler → Done

#### Điều kiện chuyển tiếp

```
IF profile.fit_score >= 60
THEN → Keigo Copywriter
ELSE IF profile.fit_score >= 40
THEN → cold nurture pool (không vào outbound ngay)
ELSE → archive + log reason
```

#### KPI gợi ý

- Hồ sơ profiled / ngày
- Độ chính xác fit_score (human feedback sau meeting)
- Thời gian trung bình node Profiler

---

### 3. Keigo Copywriter — Soạn thảo Outbound

**Sứ mệnh:** Viết email/tin nhắn tiếp cận bằng tiếng Nhật kinh doanh chuẩn mực, cá nhân hóa 100% dựa trên pain point và case study phù hợp.

#### Trách nhiệm

| Làm                                                                | Không làm                           |
| ------------------------------------------------------------------ | ----------------------------------- |
| Viết subject + body Keigo theo `tone_profile` từ Knowledge Base    | Gửi mail trực tiếp                  |
| Trích dẫn case study & đề xuất Free PoC 1 tuần                     | Tạo slide proposal                  |
| Ghi `copywriter_rationale` (giải thích vì sao chọn gói/case này)   | Sửa fit_score của Profiler          |
| Tự viết lại khi HITL reject (Self-Refine Loop, `revision_count++`) | Thay đổi thông tin factual về khách |

#### Công cụ được phép

- Bedrock Claude Opus 4.8 — generation Keigo
- RAG Case Studies (4 gói: Simple ERP, NTT AI, Automation, Logistics Agent)
- Prompt Master từ màn hình Knowledge Base

#### Deliverable

- `outreach.pitch_mail_draft` + `outreach.subject_line`
- Trạng thái `pipeline_status = "drafted"` → chuyển HITL

#### Điều kiện chuyển tiếp

```
ALWAYS → HITL Interceptor (mail approval)
  ON approved  → Outbound Sender
  ON rejected  → Self-Refine Loop → Keigo Copywriter (max 3 revisions)
  ON edited    → lưu bản human edit → Outbound Sender
```

#### HITL Touchpoint #1 — Mail Approval

- Thông báo: Slack webhook **và** queue trên Dashboard `/approvals`
- Reviewer xem: `copywriter_rationale`, pain point, draft Keigo
- Hành động: Approve / Reject / Edit inline → `approvals.mail_status`

#### KPI gợi ý

- Mail draft / ngày
- Tỷ lệ approve lần đầu
- Số vòng Self-Refine trung bình

---

### 4. Pitch Architect — Thiết kế Tài liệu Proposal

**Sứ mệnh:** Tự động tạo bộ slide sales 10–15 trang "đo ni đóng giày" khi khách phản hồi quan tâm hoặc trước Genba Meeting.

#### Trách nhiệm

| Làm                                              | Không làm                   |
| ------------------------------------------------ | --------------------------- |
| Chọn template slide theo `recommended_package`   | Thương lượng hợp đồng       |
| Điền tên khách, logo, case study ngành tương ứng | Gửi proposal mà chưa HITL   |
| Xuất `.pptx` hoặc preview Markdown               | Sửa nội dung mail đã gửi    |
| Ghi `architect_rationale`                        | Tham dự họp Zoom thay human |

#### Công cụ được phép

- Template PPTX có sẵn (seeders)
- Markdown → PPTX pipeline
- RAG Case Studies + logo asset store
- Bedrock — narrative slide bullets

#### Deliverable

- `proposal.slide_deck_path`, `proposal.slide_count`
- Trigger HITL #2 trên Dashboard

#### Điều kiện kích hoạt

```
IF execution.customer_response == "interested"
   OR pipeline_status == "interested" (manual flag từ human)
THEN → Pitch Architect
```

#### HITL Touchpoint #2 — Proposal Review

- Split-screen: rationale + preview slide
- Approve → human mang deck vào **Genba Meeting**
- Reject → Architect regenerate với `reviewer_notes`

#### KPI gợi ý

- Proposal generated / tuần
- Thời gian từ "interested" → proposal ready

---

## Node phụ trợ (không phải Revenue Agent nhưng có trách nhiệm rõ)

### HITL Interceptor

| Trách nhiệm                    | Implementation                                 |
| ------------------------------ | ---------------------------------------------- |
| Pause LangGraph tại checkpoint | LangGraph `interrupt_before`                   |
| Push approval request          | `POST` webhook Slack + SSE Dashboard           |
| Resume graph sau quyết định    | `approvals.py` → cập nhật State → `routing.py` |

### Outbound Sender

| Trách nhiệm                                       | Implementation                   |
| ------------------------------------------------- | -------------------------------- |
| Chỉ gửi khi `approvals.mail_status == "approved"` | Guard trong execution node       |
| Gửi qua Mail Server công ty (Workspace/Outlook)   | MCP hoặc direct API — tránh spam |
| Ghi `execution.sent_at`, `message_id`             | Phục vụ theo dõi phản hồi        |

### Self-Refine Loop

Khi mail bị reject, graph quay lại Keigo Copywriter với `mail_reviewer_notes`. Tối đa **3** vòng; vượt ngưỡng → escalate human viết tay trên Dashboard.

---

## Routing & Conditional Edges

Logic tập trung tại `backend/app/graph/edges/routing.py`. LangGraph compile: [05-agent-graph-flow.md](./05-agent-graph-flow.md).

**Ngưỡng fit_score (Profiler → downstream):**

| fit_score | Route              | pipeline_status side |
| --------- | ------------------ | -------------------- |
| ≥ 60      | `keigo_copywriter` | → outbound funnel    |
| 40–59     | `nurture_pool`     | `nurturing`          |
| < 40      | `archive`          | `archived`           |

```python
# Pseudocode — đồng bộ routing.py & 05-agent-graph-flow
def route_after_discovery(state) -> str:
    d = state.discovery
    if not d.company_name or d.company_name == "不明":
        return "archive"
    if state._duplicate:
        return END  # LangGraph: kết thúc thread
    if d.lead_temperature in ("hot", "warm"):
        return "profiler"
    return "cold_pool"

def route_after_profiler(state) -> str:
    score = state.profile.fit_score
    if score >= 60:
        return "keigo_copywriter"
    if score >= 40:
        return "nurture_pool"
    return "archive"

def route_after_copywriter(state) -> str:
    return "critic_gate"  # Critic Gate kiểm tra trước HITL ([08])

def route_after_critic(state) -> str:        # [08-trust-and-autonomy]
    c = state.critic
    if c.gate_status == "block":
        return "keigo_copywriter" if state.outreach.revision_count < 3 else "human_escalation"
    if c.gate_status == "needs_human":
        return "hitl_mail_gate"
    return "compliance_guard"                # pass + low-risk → auto-send (vẫn sampling-audit)

def route_after_hitl_mail(state) -> str:
    status = state.approvals.mail_status
    revision = state.outreach.revision_count
    if status in ("approved", "edited"):
        return "compliance_guard"            # qua guard trước khi gửi
    if status == "rejected" and revision < 3:
        return "keigo_copywriter"            # kèm approvals.reject_reasons
    if status == "rejected":
        return "human_escalation"
    return "hitl_mail_gate"  # pending — graph interrupted

def route_after_compliance(state) -> str:    # [09-security-compliance]
    if state.compliance.suppression_hit or not state.compliance.legal_footer_included:
        return "human_escalation"            # giữ lại, không gửi
    return "outbound_sender"

def route_after_outbound(state) -> str:
    return "wait_response"

def route_after_wait_response(state) -> str:
    resp = state.execution.customer_response
    if resp and resp != "no_reply":
        return "conversation_handler"        # khách reply → SDR hội thoại ([09])
    eng = state.engagement
    if eng and eng.sequence_step < eng.max_touches and not eng.stop_reason:
        return "followup_scheduler"          # chưa reply, còn touch → nhắc ([09])
    return END                               # hết touch / declined / timeout

def route_after_conversation(state) -> str:  # [09-engagement-engine]
    conv = state.conversation
    if conv.booking_status == "confirmed" or "interested" in conv.intent:
        return "pitch_architect"
    if "decline" in conv.intent:
        return "archive"
    return "hitl_mail_gate"                   # reply gửi ra cũng qua gate (ngưỡng chặt)

def route_after_proposal_hitl(state) -> str:
    status = state.approvals.proposal_status
    if status == "approved":
        return "notify_closer"  # Genba Meeting — ngoài graph
    if status == "rejected":
        return "pitch_architect"
    return "hitl_proposal_gate"
```

---

## Vai trò con người (HITL Matrix)

| Giai đoạn           | AI làm (~80%)               | Human làm (~20%)                        |
| ------------------- | --------------------------- | --------------------------------------- |
| Discovery → Profile | Quét, scrape, chấm điểm     | Canh Dashboard, điều chỉnh keyword scan |
| Outbound draft      | Viết Keigo + Critic Gate (grounding, Keigo QA) | **Duyệt mail** khi `needs_human` / rủi ro cao |
| Gửi mail            | Auto-send (segment low-risk, đạt critic) | Hậu kiểm mẫu (sampling audit) |
| Follow-up / reply   | Follow-up cadence + SDR hội thoại | Duyệt reply nhạy cảm (giá/HĐ/pháp lý) |
| Proposal            | Gen slide 10–15 trang       | **Duyệt proposal**; sửa slide nếu cần   |
| Closing             | —                           | **Genba Meeting**, lắng nghe, ký HĐ     |

> **Tự chủ tiệm tiến ([08-trust-and-autonomy](./08-trust-and-autonomy.md)):** con người chuyển từ *in-the-loop* (duyệt từng mail) sang *on-the-loop* (giám sát + xử lý ngoại lệ + hậu kiểm mẫu). Critic Gate + risk tier quyết định mail nào cần người; quyền tắt auto-send thuộc Planner `safety_gate`.

Chiến lược ngân sách (< 100 man/năm): ưu tiên Premium sàn matching + API Agent thay văn phòng Sales Tokyo truyền thống — phù hợp Overview.

---

## Observability & trách nhiệm báo cáo

Mỗi Agent emit event lên SSE (`backend/app/api/sse.py`) để Dashboard hiển thị:

| Event             | Payload tối thiểu                        |
| ----------------- | ---------------------------------------- |
| `agent.started`   | `workflow_id`, `agent_name`, `timestamp` |
| `agent.completed` | `deliverable_summary`, `duration_ms`     |
| `agent.failed`    | `error_code`, `retry_count`              |
| `hitl.requested`  | `approval_type`, `preview_snippet`       |

Live Activity Feed ví dụ: *"10:15 — Senses Agent phát hiện 1 request trên PRONI"* — map 1:1 với responsibility của từng node.

---

## Mapping code ↔ design

| Design (tài liệu này) | Code path                                           |
| --------------------- | --------------------------------------------------- |
| Shared State          | `backend/app/graph/state.py`                        |
| Graph compile         | `backend/app/graph/graph.py`                        |
| Agent nodes           | `backend/app/graph/nodes/*.py`                      |
| Routing               | `backend/app/graph/edges/routing.py`                |
| HITL API              | `backend/app/api/v1/endpoints/approvals.py`         |
| Trigger graph         | `backend/app/api/v1/endpoints/agents.py`            |
| MCP tools             | `mcp-servers/scraper`, `mcp-servers/japan-corp-api` |

---

## Tài liệu liên quan

- [README.md](../README.md) — Mục lục & checklist triển khai
- [control-dashboard.md](../UI/control-dashboard.md) — UI giám sát trách nhiệm từng Agent
- [03-agent-prompts.md](./03-agent-prompts.md) — System prompt từng Agent
- [04-agent-tools-mcp.md](./04-agent-tools-mcp.md) — MCP & tools
- [05-agent-graph-flow.md](./05-agent-graph-flow.md) — Compile graph & HITL interrupt
- [08-trust-and-autonomy.md](./08-trust-and-autonomy.md) — Critic Gate & tự chủ tiệm tiến (mở rộng `grounding`/`critic`/`autonomy`)
- [09-engagement-engine.md](./09-engagement-engine.md) — Follow-up & SDR (mở rộng `engagement`/`conversation`)
- [10-learning-flywheel.md](./10-learning-flywheel.md) — Calibrate `fit_score`, bandit, memory
- [09-security-compliance.md](../09-security-compliance.md) — Compliance Guard (mở rộng `compliance`)
- [11-lead-sources.md](./11-lead-sources.md) — Nguồn lead P1 (houjin.info/Excel), contact discovery, pre-filter
