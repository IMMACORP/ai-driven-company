# 09 — Engagement Engine (Follow-up Cadence + SDR hội thoại)

Tài liệu thiết kế **lớp tiếp cận** lấp hai lỗ hổng doanh thu lớn nhất của pipeline hiện tại:

1. **Single-shot** — gửi 1 mail rồi `wait_response` 14 ngày rồi archive. Thực tế B2B: phần lớn reply đến từ **touch thứ 2–4**.
2. **Vực thẳm ở "interested"** — `wait_response` chỉ phân loại interested/declined rồi nhảy sang proposal, trong khi reply thật là đa lượt ("giá bao nhiêu?", "gửi tài liệu", "công ty làm gì?").

> Bám: [02-agent-responsibility.md](./02-agent-responsibility.md), [05-agent-graph-flow.md](./05-agent-graph-flow.md), [06-agent-api-contract.md](./06-agent-api-contract.md), [08-trust-and-autonomy.md](./08-trust-and-autonomy.md).

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | --------------- |
| Không reply thì sao? | *Follow-up cadence* (chuỗi nhắc đa góc) |
| Khách reply đa lượt thì ai xử lý? | *SDR conversation agent* |
| Đặt lịch họp thế nào? | *Meeting booking* (calendar) |
| Có spam khách không? | *Trần touch + stop conditions + tiered HITL* |

---

## Phần A — Follow-up Cadence Engine

### Mô hình sequence

Một `sequence` gồm các `step` có độ trễ và **góc tiếp cận khác nhau** (không lặp lại nội dung):

| Step | Delay (từ touch trước) | Góc | Case study |
| ---- | ---------------------- | --- | ---------- |
| 1 | 0 | Pain chính + PoC miễn phí | recommended |
| 2 | 3 ngày | Social proof / ROI số cụ thể | đổi góc cùng CS hoặc CS phụ |
| 3 | 7 ngày | Câu hỏi ngắn / hạ rào cản ("15 phút online") | — |
| 4 | 14 ngày | Break-up mail lịch sự (đóng vòng) | — |

Mỗi step vẫn đi qua **Keigo → Critic Gate → (auto/HITL)** như [08](./08-trust-and-autonomy.md). Follow-up thường rủi ro thấp hơn → tỉ lệ auto-send cao hơn.

### Stop conditions (chống spam — bắt buộc)

Dừng ngay sequence khi: khách reply (bất kỳ ý định nào) · `opt_out` / suppression hit ([09-security-compliance](../09-security-compliance.md)) · đạt `max_touches` · bounce cứng · human dừng tay.

```jsonc
"engagement": {
  "sequence_id": "default_4touch",
  "sequence_step": 2,
  "touches": [
    { "step": 1, "channel": "email", "sent_at": "2026-06-04T10:05:00+09:00", "message_id": "..." }
  ],
  "next_followup_at": "2026-06-07T10:00:00+09:00",
  "max_touches": 4,
  "stop_reason": null            // replied | opted_out | max_reached | bounced | human
}
```

### Graph — thay nhánh no-reply

`wait_response` cũ: no_reply → archive. Mới: no_reply → `followup_scheduler` (nếu còn step) → đặt `next_followup_at` → graph ngủ tới hạn (cron resume) → quay lại Keigo cho step kế.

```mermaid
flowchart LR
    OS[outbound_sender] --> WR{wait_response}
    WR -->|reply| CH[conversation_handler]
    WR -->|no_reply & còn step| FS[followup_scheduler]
    FS -->|tới hạn next_followup_at| K[keigo_copywriter step+1]
    K --> CG[critic_gate] --> OS
    WR -->|hết step / declined| AR[archive]
```

Cron `wait-response-poll` ([06 § Internal jobs](./06-agent-api-contract.md)) quét workflow `awaiting_reply` có `next_followup_at <= now` → `ainvoke` resume.

> **Trần mỗi lần chạy:** mỗi lượt dispatch (cold mail mới + follow-up) gửi tối đa **`SEND_BATCH_LIMIT = 50`** mail (`safety_gate.max_send_per_run`, [07-planner](./07-planner.md)). Vượt 50 → để lại lần chạy kế (ưu tiên FIFO theo `next_followup_at`).

---

## Phần B — SDR Conversation Agent

Thay vì phân loại 1 lần, một agent hội thoại xử lý **đối thoại đa lượt** tới khi đặt được lịch họp (hoặc chốt declined).

### Trách nhiệm

| Làm | Không làm |
| --- | --------- |
| Phân loại intent từng reply (đa nhãn) | Tự cam kết giá / hợp đồng |
| Trả lời FAQ / xử lý phản đối (RAG case study) | Bịa năng lực, số liệu |
| Đề xuất khung giờ họp + đặt lịch | Thay con người trong Genba meeting |
| Soạn reply Keigo → Critic Gate → (tiered HITL) | Gửi reply chưa qua gate |

### Intent taxonomy (đa nhãn)

`interested` · `request_info` · `pricing_question` · `objection` · `not_now` (nurture lại) · `wrong_person` (xin giới thiệu đúng người) · `referral` · `decline` · `ooo_autoreply` (bỏ qua).

### Luồng

```mermaid
flowchart LR
    IN[IMAP poller inbound-poll] --> RES[entity resolve → workflow_id]
    RES --> CL[classify intent + extract câu hỏi]
    CL -->|decline / not_now| RT[archive / nurture_pool]
    CL -->|interested + đủ điều kiện| BK[propose_meeting → booking]
    CL -->|câu hỏi / phản đối| RP[draft reply Keigo + RAG]
    RP --> CG[critic_gate] --> GATE{tiered HITL}
    GATE --> SEND[reply gửi đi] --> WR[wait_response]
    BK -->|đã chốt slot| PA[pitch_architect → proposal]
```

### Meeting booking

- Đề xuất 2–3 khung giờ (JST) từ `availability` của closer (tích hợp Google/Outlook Calendar).
- Khách chọn → tạo sự kiện + gửi xác nhận Keigo → set `pipeline_status=interested`, kích `pitch_architect`.
- **Không** auto-commit lịch nếu mơ hồ — hỏi lại hoặc chuyển người.

```jsonc
"conversation": {
  "thread": [ { "role": "customer", "text": "...", "at": "..." }, { "role": "sdr", "text": "...", "at": "..." } ],
  "intent": ["pricing_question"],
  "objections": ["budget", "timing"],
  "proposed_slots": ["2026-06-12T14:00+09:00", "2026-06-13T10:00+09:00"],
  "booking_status": "proposed"   // none | proposed | confirmed | declined
}
```

---

## Safety & HITL

- **Mọi reply gửi ra** vẫn qua Critic Gate + tiered HITL ([08](./08-trust-and-autonomy.md)). Hội thoại càng tới gần chốt deal → ngưỡng `τ_auto` càng cao (ưu tiên người).
- Câu hỏi về giá/hợp đồng/pháp lý → **luôn** `needs_human`.
- Trần touch + stop conditions là bắt buộc trước khi bật outbound thật.

---

## State Contract — phần mở rộng

- `engagement` — `followup_scheduler` ghi (sequence, touches, lịch)
- `conversation` — `conversation_handler` ghi (thread, intent, booking)
- `pipeline_status` thêm: `nurturing_followup` (đang trong chuỗi nhắc)

---

## Node mới (mở rộng [05](./05-agent-graph-flow.md))

| Node | File | Vai trò |
| ---- | ---- | ------- |
| `followup_scheduler` | `nodes/followup.py` | Lên lịch + sinh step kế (không LLM ở phần lịch) |
| `conversation_handler` | `nodes/conversation.py` | Classify intent, draft reply, booking |

---

## API & UI

- Inbound qua **IMAP poller** `POST /internal/jobs/inbound-poll` ([06](./06-agent-api-contract.md), Titan không có webhook): phân loại intent đa nhãn → resume `conversation_handler`.
- `GET /workflows/{id}/conversation` — toàn bộ thread + intent + trạng thái booking.
- `GET/PUT /settings/sequences` — định nghĩa sequence (step, delay, góc, max_touches).
- `POST /workflows/{id}/booking` — xác nhận slot → tạo calendar event.
- Dashboard: thêm cột "Touch n/4" và "Đang hội thoại" cho Workflow Monitor; queue Approvals lọc theo `reply` vs `cold mail`.

---

## Prompts (key DB)

- `prompts.followup.gen_v1` — sinh mail nhắc theo step/góc (kế thừa tone Keigo, đính `previous_touches` để không lặp).
- `prompts.sdr.classify_v1` — phân loại intent + trích câu hỏi/phản đối (nhiệt độ 0, JSON).
- `prompts.sdr.reply_v1` — soạn reply Keigo dựa trên intent + RAG case study + lịch trống.

---

## KPIs

- `reply_rate_by_touch` (touch 1..4 — chứng minh giá trị follow-up)
- `multi_touch_reply_share` (% reply đến sau touch 1)
- `conversation_to_meeting_rate`
- `meeting_booking_rate`, `avg_turns_to_meeting`
- `opt_out_rate` (giám sát — phải thấp)

---

## Tài liệu liên quan

- [08-trust-and-autonomy.md](./08-trust-and-autonomy.md) — Critic Gate cho mọi reply/follow-up
- [09-security-compliance.md](../09-security-compliance.md) — opt-out, suppression, trần gửi
- [10-learning-flywheel.md](./10-learning-flywheel.md) — sequence/góc nào convert → bandit
- [05-agent-graph-flow.md](./05-agent-graph-flow.md) — wait_response & cron resume
- [06-agent-api-contract.md](./06-agent-api-contract.md) — webhook inbound & internal jobs
