# 02 — Approvals & HITL Reviewer (Wireframe)

Màn hình **Central HITL Reviewer** — nơi con người duyệt mail Keigo và proposal slide trước khi gửi ra ngoài hoặc mang vào Genba Meeting. Thay thế việc duyệt rời rạc trên Slack/Discord (vẫn nhận thông báo phụ, nhưng **quyết định chính thức** trên Dashboard).

> **API & resume graph:** [06-agent-api-contract.md § Approvals](../agents/06-agent-api-contract.md#approvals-api-hitl)  
> **Graph interrupt:** [05-agent-graph-flow.md § HITL](../agents/05-agent-graph-flow.md#hitl-interrupt--resume)  
> **Trách nhiệm HITL:** [02-agent-responsibility.md](../agents/02-agent-responsibility.md)  
> **Dashboard tổng quan:** [control-dashboard.md](./control-dashboard.md) · **Mục lục:** [README.md](../README.md)

**Workflow:** `Outbound B2B Sales Flow v2.6`

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | ---------------- |
| Reviewer thấy gì trước khi gửi mail? | Split-screen mail + rationale + profile |
| Approve / Reject / Edit map API thế nào? | Bảng hành động → `POST /approvals/{id}` |
| Self-Refine 3 vòng hiển thị ra sao? | Badge `revision_count`, lịch sử reject |
| Proposal (Phase 2) khác mail thế nào? | Preview PPTX + `approval_type=proposal` |
| Realtime cập nhật queue? | SSE `hitl.requested` / `hitl.resolved` |

---

## Hai điểm chặn HITL

| # | Node graph | `approval_type` | Phase | Sau khi approve |
| - | ---------- | ----------------- | ----- | ---------------- |
| **1** | `hitl_mail_gate` | `mail` | **P1** | `outbound_sender` → gửi email |
| **2** | `hitl_proposal_gate` | `proposal` | **P2** | `notify_closer` → task Genba Meeting |

```mermaid
flowchart LR
    K[Keigo Copywriter] --> H1[hitl_mail_gate]
    H1 -->|approved / edited| O[Outbound Sender]
    H1 -->|rejected| K
    H1 -->|rejected x3| E[human_escalation]

    W[wait_response] -->|interested| P[Pitch Architect]
    P --> H2[hitl_proposal_gate]
    H2 -->|approved| N[notify_closer]
    H2 -->|rejected| P
```

---

## Routing & URL (Next.js App Router)

| Route | Màn hình | Ghi chú |
| ----- | -------- | ------- |
| `/approvals` | Queue tổng | Tab Mail / Proposal; filter & sort |
| `/approvals?type=mail&status=pending` | Deep link từ nav badge | |
| `/approvals/[workflowId]` | Chi tiết duyệt | Auto-detect mail vs proposal từ state |
| `/workflow/[workflowId]` | Graph visualizer | Link “Xem luồng” từ panel trái |

**Nav badge:** `Approvals ({n})` — `n = GET /approvals?status=pending` → `meta.total`.

---

## Màn hình 1: Approval Queue (danh sách)

### Layout

```
+----------------------------------------------------------------------------------------------------------+
| [SAMPLE CO AI]  Dashboard  |  Workflow  |  Approvals (5)  |  Knowledge  |  Settings        [User]   |
+----------------------------------------------------------------------------------------------------------+
|  HITL REVIEW QUEUE                                    [ Mail (3) ] [ Proposal (2) ]  [ Chỉ pending ▼ ] |
+----------------------------------------------------------------------------------------------------------+
|  +------+---------------------------+--------+----------+----------+----------------------------------+ |
|  | Loại | Công ty                   | Fit    | Revision | Chờ từ   | Hành động nhanh                  | |
|  +------+---------------------------+--------+----------+----------+----------------------------------+ |
|  | ✉️   | 株式会社小笠原製作所      | 82 🔥  | 0/3      | 12 phút  | [ Mở review ]                    | |
|  | ✉️   | 山本物流株式会社           | 71     | 1/3      | 2 giờ    | [ Mở review ]  ⚠️ Self-Refine   | |
|  | 📄   | 西濃パートナー株式会社      | 68     | 0        | 1 ngày   | [ Mở review ]                    | |
|  +------+---------------------------+--------+----------+----------+----------------------------------+ |
|  Trống: "Không có mục chờ duyệt — Keigo đang soạn thư mới..."                                            |
+----------------------------------------------------------------------------------------------------------+
|  LIVE: 10:15 hitl.requested — 小笠原製作所 (mail)  |  09:40 agent.completed — keigo_copywriter       |
+----------------------------------------------------------------------------------------------------------+
```

### Cột & nguồn dữ liệu

| Cột UI | API field | Ghi chú |
| ------ | --------- | ------- |
| Loại | `approval_type` | `mail` → ✉️, `proposal` → 📄 |
| Công ty | `company_name` | |
| Fit | `profile_summary.fit_score` | Badge 🔥 nếu ≥ 80 |
| Revision | `revision_count` | Chỉ mail; max 3 → escalation |
| Chờ từ | `requested_at` | Relative time (JST) |
| Pain (tooltip) | `profile_summary.pain_points_raw` | Hover |

**API:** `GET /api/v1/approvals?type=mail|proposal&status=pending`

**Sort mặc định:** `requested_at ASC` (FIFO — ưu tiên lead chờ lâu).

**Filter:** `type`, `status`, `lead_temperature` (optional query nếu backend hỗ trợ).

---

## Critic Gate — pre-flight (trước khi vào queue)

Trước khi một mail tới được queue người duyệt, nó đi qua **Critic Gate** — verifier kiểm chứng factual-grounding + Keigo QA ([08-trust-and-autonomy.md](../agents/08-trust-and-autonomy.md)). Kết quả Critic Gate hiển thị dạng **banner đầu màn Mail Review** để reviewer biết AI đã tự kiểm tới đâu:

```
+----------------------------------------------------------------------------------------------------------+
|  CRITIC GATE   grounding ❌ (2 violations)   Keigo 88/100   risk tier: medium   gate: needs_human ⚠️     |
|  violations: [roi_overclaim] "30%削減" thiếu nguồn  ·  [wrong_case_study] CS-007 không khớp ngành        |
+----------------------------------------------------------------------------------------------------------+
```

| Banner | State field | Hiển thị |
| ------ | ----------- | -------- |
| Grounding | `grounding.grounded` (bool) | ✅ grounded / ❌ + đếm `grounding.violations[]` |
| Violations | `grounding.violations[]` | List `reject_reasons` + đoạn vi phạm (link tới câu trong body) |
| Keigo score | `critic.keigo_score` (0–100) | Badge `NN/100`; cảnh báo nếu thấp |
| Risk tier | `autonomy.risk_tier` (high\|medium\|low) | Chip màu theo tier |
| Trạng thái cổng | `critic.gate_status` (pass\|block\|needs_human) | Chip trạng thái gate |

**Phân luồng:**

- `gate_status = needs_human` **hoặc** `autonomy.risk_tier = high` → **vào queue người** (màn Mail Review bên dưới).
- `gate_status = pass` + low-risk + `autonomy.decision_mode = auto` → **auto-send**, không vào queue người (xem § Hậu kiểm).
- `gate_status = block` → trả về `keigo_copywriter` viết lại, không tới người (chặn cứng).

> Banner là **read-only context**: reviewer vẫn Duyệt / Sửa / Từ chối như thường; Critic Gate chỉ lọc trước để giảm tải.

---

## Tự chủ tiệm tiến & Hậu kiểm (audit)

Hệ thống cho phép **tự chủ tiệm tiến**: với segment đã chứng minh ổn định (`autonomy.risk_tier = low`, `gate_status = pass`), mail được **auto-send** (`autonomy.decision_mode = auto`) mà không chặn ở người. Để giữ an toàn, một phần ngẫu nhiên được **hậu kiểm** sau khi đã gửi.

**Tab/queue “Hậu kiểm”** (tách biệt với queue duyệt-trước):

```
+----------------------------------------------------------------------------------------------------------+
|  HẬU KIỂM (audit)   — mail ĐÃ auto-send, random X% để người kiểm tra sau (KHÔNG chặn gửi)               |
+----------------------------------------------------------------------------------------------------------+
|  | Công ty           | Đã gửi   | risk | Keigo | gate | Kết luận kiểm                                  | |
|  | 株式会社A         | 10:02    | low  | 91    | pass | [ Đạt ] [ Có lỗi ▼ reject_reasons ]            | |
+----------------------------------------------------------------------------------------------------------+
|  Nếu tỉ lệ lỗi vượt ngưỡng → segment rollback `decision_mode: auto → human`                              |
+----------------------------------------------------------------------------------------------------------+
```

| Khác biệt | Queue duyệt-trước | Queue Hậu kiểm |
| --------- | ----------------- | -------------- |
| Thời điểm | TRƯỚC khi gửi | SAU khi đã gửi |
| Chặn gửi? | Có — chờ người | **Không** — chỉ kiểm mẫu |
| Phạm vi | `needs_human` / high-risk | Random X% mail `auto` (`autonomy.audit_sampled = true`) |
| Hành động khi có lỗi | Reject → viết lại | Ghi lỗi (`reject_reasons`) → thống kê |
| Hệ quả tích luỹ | — | Vượt ngưỡng lỗi → **rollback segment về `human`** |

- Mail được chọn hậu kiểm đánh dấu `autonomy.audit_sampled = true`.
- Reviewer chấm “Đạt” / “Có lỗi” + chọn `reject_reasons` (cùng enum) để gom thống kê.
- Chi tiết ngưỡng & taxonomy: [08-trust-and-autonomy.md](../agents/08-trust-and-autonomy.md).

---

## Màn hình 2: Mail Review (split-screen) — Phase 1 MVP

Mở từ queue hoặc toast SSE `hitl.requested` với `approval_type=mail`.

### Layout

```
+----------------------------------------------------------------------------------------------------------+
| ← Quay lại queue    Mail Review — 株式会社小笠原製作所          [ Xem Workflow ]  revision 0/3  🔥 Hot  |
+----------------------------------------------------------------------------------------------------------+
|  PANEL TRÁI (Context)                    |  PANEL PHẢI (Nội dung duyệt)                              |
|  ----------------------------------------|-----------------------------------------------------------|
|  DISCOVERY                               |  Subject (editable)                                       |
|  • Nguồn: PRONI                          |  [ FAX受注データ入力業務の効率化について（ご参考）        ] |
|  • Nhu cầu: FAX→Excel 手入力             |                                                           |
|  • Pain: FAX→Excel, 入力ミス             |  Body — Keigo (textarea / rich text, JP font)              |
|                                          |  +-----------------------------------------------------+  |
|  PROFILE (Profiler)                      |  | 拝啓                                                |  |
|  • Ngành: 製造業                         |  | 小笠原様                                              |  |
|  • Fit: 82/100                           |  | ... (pitch_mail_draft)                              |  |
|  • Legacy: fax_workflow, excel_manual    |  +-----------------------------------------------------+  |
|  • Gói đề xuất: 老舗中小企業の業務自動化   |  Ký tự: 1,240  |  Tone: kyoto_formal ▼ (readonly P1)     |
|  • Case Study: CS-003 [xem chi tiết]     |                                                           |
|                                          |  [ Preview HTML ] [ Diff với bản trước ] (nếu revision>0) |
|  COPYWRITER RATIONALE                      |                                                           |
|  "CS-003 老舗向け。FAX受注の転記ミス削減   |                                                           |
|   を PoC 1週間で実証..."                  |                                                           |
|                                          |                                                           |
|  METADATA                                  |                                                           |
|  • workflow_id: 550e8400-...               |                                                           |
|  • Node: hitl_mail_gate (PAUSED)         |                                                           |
|  • approval_version: 1                   |                                                           |
+----------------------------------------------------------------------------------------------------------+
|  Ghi chú reviewer (optional, bắt buộc khi Reject):                                                       |
|  [ PoC期間は1週間と明記。京都口調維持。                                                              ] |
+----------------------------------------------------------------------------------------------------------+
|        [ 🔴 Từ chối — AI viết lại ]     [ ✏️ Lưu chỉnh sửa & Gửi ]     [ 🟢 Duyệt & Gửi mail ]          |
+----------------------------------------------------------------------------------------------------------+
```

### Panel trái — State fields

| Block | Fields từ `ClientProfileObject` |
| ----- | ------------------------------- |
| Discovery | `discovery.*` |
| Profile | `profile.*` — link Case Study theo `referenced_case_study_id` / `recommended_case_study_id` |
| Rationale | `outreach.copywriter_rationale` |
| Case Study card | Pull `GET /knowledge/case-studies/{id}` hoặc embed từ queue `preview` |

**API load:** `GET /api/v1/workflows/{workflow_id}` (full state) — song song `GET /approvals` item nếu cần preview nhẹ.

### Panel phải — Chỉnh sửa

| Mode | UI | API `decision` |
| ---- | -- | -------------- |
| Chỉ xem | Read-only textarea | `approved` |
| Sửa subject/body | Editable fields | `edited` + `edited_content` |
| Từ chối | Bắt buộc `reject_reasons` (multi-select) + `mail_reviewer_notes` | `rejected` |

**Nút “Duyệt & Gửi”:** `POST /approvals/{workflow_id}`

```json
{
  "approval_type": "mail",
  "decision": "approved",
  "approval_version": 1
}
```

**Nút “Lưu chỉnh sửa & Gửi”:**

```json
{
  "approval_type": "mail",
  "decision": "edited",
  "edited_content": {
    "subject_line": "...",
    "pitch_mail_draft": "..."
  },
  "approval_version": 1
}
```

**Nút “Từ chối — AI viết lại”:** `decision: rejected` → graph resume → `keigo_copywriter` → quay lại queue sau khi draft xong (SSE `hitl.requested` lần 2).

Khi Từ chối, reviewer **bắt buộc chọn `reject_reasons`** (multi-select) từ enum có cấu trúc — ngoài `mail_reviewer_notes` tự do — để Keigo viết lại đúng hướng và để gom thống kê lỗi:

| `reject_reasons` | Ý nghĩa |
| ---------------- | ------- |
| `wrong_fact` | Sai dữ kiện / số liệu không có nguồn |
| `roi_overclaim` | Phóng đại ROI / hiệu quả |
| `keigo_tone` | Sai văn phong Keigo / tone không phù hợp |
| `wrong_case_study` | Dẫn sai / không phù hợp case study |
| `cta_weak` | CTA yếu, thiếu lời mời rõ ràng |
| `too_pushy` | Quá thúc ép, thiếu tế nhị JP |
| `length` | Quá dài / quá ngắn |
| `personalization_shallow` | Cá nhân hoá hời hợt, generic |
| `other` | Khác (mô tả trong notes) |

```json
{
  "approval_type": "mail",
  "decision": "rejected",
  "reject_reasons": ["roi_overclaim", "wrong_case_study"],
  "mail_reviewer_notes": "ROI数値をCS-003実績に合わせる",
  "approval_version": 1
}
```

---

## Màn hình 3: Proposal Review — Phase 2

```
+----------------------------------------------------------------------------------------------------------+
| ← Queue    Proposal Review — 山本物流株式会社              [ Tải .pptx ]  [ Xem Workflow ]  12 slides |
+----------------------------------------------------------------------------------------------------------+
|  PANEL TRÁI                              |  PANEL PHẢI                                               |
|  • profile + outreach summary            |  [ Slide 1 of 12 — thumbnail strip ]                        |
|  • architect_rationale                   |  +-----------------------------------------------------+  |
|  • embedded_case_studies: CS-004         |  |  Preview slide (PDF.js / Office Online embed)       |  |
|  • customer_response: interested         |  +-----------------------------------------------------+  |
|  • Đề xuất meeting: (notes human)        |  [ ◀ ] [ ▶ ]  Slide 3/12                                  |
+----------------------------------------------------------------------------------------------------------+
|  Ghi chú (bắt buộc nếu Reject): [ スライド8のROI数値をCS-004実績に合わせる ]                            |
+----------------------------------------------------------------------------------------------------------+
|              [ 🔴 Từ chối — AI tạo lại ]              [ 🟢 Duyệt — sẵn sàng Genba ]                      |
+----------------------------------------------------------------------------------------------------------+
```

| Hành động | `decision` | Graph tiếp theo |
| --------- | ---------- | --------------- |
| Duyệt | `approved` | `notify_closer` — tạo task Slack + Dashboard “Genba” |
| Từ chối | `rejected` + notes | `pitch_architect` regenerate |
| Edit inline | **Không** trong P2 MVP | Chỉ reject + notes; sửa file offline rồi upload (future) |

**API:** `approval_type: "proposal"`, `proposal_status` trong state mirror `approvals.proposal_status`.

**Download:** `proposal.slide_deck_path` — signed URL S3 hoặc `GET /workflows/{id}/proposal/download`.

---

## Duyệt reply hội thoại (SDR)

Khi khách trả lời, agent SDR xử lý hội thoại; **reply gửi ra cũng qua queue duyệt** nhưng với **ngưỡng chặt hơn** mail outbound — vì rủi ro cam kết cao hơn ([09-engagement-engine.md](../agents/09-engagement-engine.md)).

```
+----------------------------------------------------------------------------------------------------------+
| ← Queue    Reply Review — 株式会社小笠原製作所        intent: [pricing] [contract]   booking: pending    |
+----------------------------------------------------------------------------------------------------------+
|  THREAD (hội thoại)                      |  REPLY do SDR soạn (chờ duyệt)                            |
|  ----------------------------------------|-----------------------------------------------------------|
|  ▸ 10:02 outbound — Keigo mail            |  [ ご返信ありがとうございます。お見積りの件...           ] |
|  ▸ 14:30 khách: 「料金を教えてください」  |  conversation.intent: pricing → ⚠️ cần người duyệt        |
+----------------------------------------------------------------------------------------------------------+
|              [ 🔴 Từ chối — SDR viết lại ]            [ 🟢 Duyệt & Gửi reply ]                            |
+----------------------------------------------------------------------------------------------------------+
```

| Trường | State field | Hiển thị |
| ------ | ----------- | -------- |
| Intent khách | `conversation.intent[]` | Chip; câu hỏi **giá / hợp đồng / pháp lý luôn cần người** |
| Trạng thái booking | `conversation.booking_status` | Chip (pending / booked / declined) |
| Thread | `conversation.*` | Lịch sử reply 2 chiều |

**Ngưỡng chặt hơn:** reply chứa intent nhạy cảm (`pricing`, `contract`, legal…) **không bao giờ** auto-send — luôn vào queue người, kể cả khi Critic Gate `pass`. Follow-up touch nhẹ (nhắc lịch, cảm ơn) có thể theo cơ chế tự chủ tiệm tiến như mail outbound.

---

## Self-Refine & Human Escalation (UI)

| `revision_count` | UI hint | Hành vi |
| ---------------- | ------- | ------- |
| 0 | — | Lần duyệt đầu |
| 1–2 | Banner ⚠️ “AI đã viết lại — xem Diff” | Hiển thị `mail_reviewer_notes` lịch sử từ `approval_submissions` |
| 3 | Banner 🔴 “Đã vượt 3 vòng — Escalation” | Nút Reject disabled; chỉ **Edit & Gửi** hoặc **Escalation task** |

**Diff view (revision > 0):**

- So sánh `pitch_mail_draft` hiện tại vs bản trước (lưu trong `approval_submissions` audit).
- Highlight đoạn Keigo AI sửa theo `reviewer_notes`.

**Escalation (`human_escalation` node):**

```
+--------------------------------------------------+
|  ESCALATION — Cần người viết / gửi thủ công      |
|  workflow: 550e8400-...                          |
|  [ Mở Gmail compose ] [ Đánh dấu đã gửi thủ công ]|
|  [ Archive workflow ]                            |
+--------------------------------------------------+
```

`Đánh dấu đã gửi thủ công` → `PATCH` state `execution` + archive hoặc resume tùy product rule (ghi trong implementation ticket).

---

## Map hành động UI → API

| Nút UI | `decision` | Body bắt buộc | Response mong đợi |
| ------ | ---------- | -------------- | ----------------- |
| Duyệt & Gửi (mail) | `approved` | `approval_type`, `approval_version` | `next_node: outbound_sender`, `pipeline_status: sent` |
| Lưu chỉnh sửa & Gửi | `edited` | `edited_content` | Giống approved |
| Từ chối — AI viết lại | `rejected` | `reject_reasons` (multi-select), `mail_reviewer_notes` | `next_node: keigo_copywriter` hoặc `human_escalation` |
| Duyệt proposal | `approved` | `approval_type: proposal` | `next_node: notify_closer` |
| Từ chối proposal | `rejected` | `reviewer_notes` | `next_node: pitch_architect` |

**Headers mọi submit:**

- `Authorization: Bearer ...`
- `Idempotency-Key: {uuid}` — chống double-click

**Lỗi UI:**

| HTTP | Code | UX |
| ---- | ---- | -- |
| 409 | `APPROVAL_VERSION_CONFLICT` | Toast “Đã có người duyệt” → refresh state |
| 422 | `INVALID_DECISION` | Inline validation (thiếu notes khi reject) |
| 404 | `WORKFLOW_NOT_FOUND` | Redirect queue |

**Loading:** Disable 3 nút + spinner; optimistic không dùng — chờ `200` rồi navigate queue.

---

## SSE & thông báo

| Event | Hành vi UI |
| ----- | ---------- |
| `hitl.requested` | Badge +1; toast “Mail chờ duyệt: {company_name}”; optional sound |
| `hitl.resolved` | Refresh `GET /approvals`; nếu đang mở đúng `workflow_id` → redirect queue |
| `agent.completed` (keigo) | Activity feed — không mở modal |

**Hook:** `useSSE({ event_types: 'hitl.requested,hitl.resolved' })` — invalidate React Query key `['approvals']`.

**Slack (phụ):** Webhook gửi link `https://app.sample.example.com/approvals/{workflow_id}` — action trên Slack **không** resume graph (tránh drift); reviewer mở Dashboard.

---

## Component Frontend (gợi ý)

| Component | Path gợi ý | Props / data |
| --------- | ---------- | ------------ |
| `ApprovalsLayout` | `app/approvals/layout.tsx` | Nav badge context |
| `ApprovalsQueue` | `components/approvals/ApprovalsQueue.tsx` | `type`, `status` |
| `ApprovalQueueRow` | `.../ApprovalQueueRow.tsx` | item từ `GET /approvals` |
| `MailReviewSplit` | `.../MailReviewSplit.tsx` | `workflow_id` |
| `ProposalReviewSplit` | `.../ProposalReviewSplit.tsx` | Phase 2 |
| `KeigoEditor` | `.../KeigoEditor.tsx` | JP font, char count |
| `CopywriterRationale` | `.../CopywriterRationale.tsx` | markdown |
| `RevisionDiff` | `.../RevisionDiff.tsx` | `revision_count > 0` |
| `ApprovalActionBar` | `.../ApprovalActionBar.tsx` | submit + validation |
| `useApprovalSubmit` | `hooks/useApprovalSubmit.ts` | Idempotency-Key, 409 retry |

Types: generate từ OpenAPI — `ApprovalSubmitRequest`, `ApprovalQueueItem` ([06](../agents/06-agent-api-contract.md)).

---

## Trạng thái màn hình chi tiết

```mermaid
stateDiagram-v2
    [*] --> Loading: open /approvals/[id]
    Loading --> Ready: GET workflow 200
    Loading --> NotFound: 404
    Ready --> Submitting: click action
    Submitting --> Success: POST 200
    Submitting --> Conflict: POST 409
    Submitting --> ValidationError: POST 422
    Success --> [*]: redirect queue
    Conflict --> Ready: refresh state
    ValidationError --> Ready: fix form
```

---

## Quy tắc UX (văn hóa JP B2B)

1. **Không gửi tự động** khi chưa bấm Duyệt — nút primary luôn là “Duyệt & Gửi”, không “Gửi ngay”.
2. **Preview Keigo** dùng font JP (Noto Sans JP / Hiragino); chiều rộng ~720px giống email client.
3. **Tone profile** hiển thị rõ (`kyoto_formal` / `tokyo_pragmatic`) — Phase 1 readonly; Phase 2 cho override trước regenerate.
4. **PoC 1 tuần** — validator cảnh báo (không chặn) nếu body thiếu cụm 無償PoC / 1週間.
5. **Timestamp** hiển thị **JST** (`Asia/Tokyo`).

---

## Lộ trình UI

| Phase | Phạm vi màn hình |
| ----- | ---------------- |
| **P1** | Queue mail + Mail Review split + Self-Refine banner + SSE |
| **P2** | Tab Proposal + Proposal Review + interest flag shortcut từ queue |

**Checklist:** [README.md § Checklist — API & UI](../README.md#checklist-triển-khai).

---

## Tài liệu liên quan

- [control-dashboard.md](./control-dashboard.md) — HITL queue trên Dashboard + nav
- [06-agent-api-contract.md](../agents/06-agent-api-contract.md) — Approvals API, SSE
- [05-agent-graph-flow.md](../agents/05-agent-graph-flow.md) — Interrupt & Self-Refine
- [02-agent-responsibility.md](../agents/02-agent-responsibility.md) — HITL matrix
- [03-agent-prompts.md](../agents/03-agent-prompts.md) — Keigo tone & few-shot
- [08-trust-and-autonomy.md](../agents/08-trust-and-autonomy.md) — Critic Gate, tự chủ tiệm tiến, reject taxonomy
- [09-engagement-engine.md](../agents/09-engagement-engine.md) — Xử lý reply hội thoại (SDR), follow-up touch
- [README.md](../README.md) — Mục lục design docs
