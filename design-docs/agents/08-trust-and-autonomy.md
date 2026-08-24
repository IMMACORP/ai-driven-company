# 08 — Trust & Autonomy (Critic Gate + Tự chủ tiệm tiến)

Tài liệu thiết kế **lớp niềm tin** cho AI Revenue Squad: một Critic Gate tự động (kiểm chứng fact + QA Keigo) đặt **trước** HITL, cùng cơ chế **tự chủ tiệm tiến** để chuyển con người từ *in-the-loop* (duyệt từng mail) sang *on-the-loop* (giám sát + xử lý ngoại lệ).

> Bám: [02-agent-responsibility.md](./02-agent-responsibility.md) (State Contract), [03-agent-prompts.md](./03-agent-prompts.md) (Keigo prompt), [05-agent-graph-flow.md](./05-agent-graph-flow.md) (graph), [07-planner.md](./07-planner.md) (PDCA).

**Workflow:** `Outbound B2B Sales Flow v2.6`

---

## Mục đích

Overview hứa *"hàng trăm email cá nhân hóa mỗi ngày"* nhưng [02](./02-agent-responsibility.md) bắt con người duyệt **từng** mail. Ở quy mô thật, con người trở thành nút thắt — đúng thứ cỗ máy muốn loại bỏ.

Giải pháp **không** phải bỏ kiểm soát, mà là **xây niềm tin đo được**: máy tự kiểm tra chặt trước, con người chỉ chạm vào phần thật sự rủi ro.

| Câu hỏi | Trả lời tại đây |
| -------- | --------------- |
| Làm sao dám auto-send mà không sai fact? | *Factual-grounding verifier* |
| Làm sao đảm bảo Keigo chuẩn mực? | *Keigo QA (rule + LLM judge)* |
| Khi nào máy tự gửi, khi nào cần người? | *Tự chủ tiệm tiến + risk tier* |
| Reject của người dùng để làm gì? | *Reject taxonomy → Planner & prompt* |
| Sửa prompt có làm hỏng ngầm không? | *Prompt-regression eval* |

---

## Vị trí trong graph

Critic Gate là node `critic_gate` **chèn giữa** `keigo_copywriter` và `hitl_mail_gate`.

```mermaid
flowchart LR
    K[keigo_copywriter] --> CG{critic_gate}
    CG -->|block: sai fact / keigo| K
    CG -->|pass + rủi ro cao / chưa đủ tin| H[hitl_mail_gate]
    CG -->|pass + low-risk + đủ tin| AS[auto_send → outbound_sender]
    H -->|approved / edited| AS
```

Nguyên tắc: **không bao giờ** auto-send khi Critic Gate `block`; **luôn** qua người khi rủi ro cao hoặc độ tin thấp; chỉ auto-send khi *vừa* đạt critic *vừa* đủ điều kiện tự chủ (mục dưới).

---

## Critic Gate — hai tầng kiểm tra

### Tầng 1 — Factual-grounding verifier (chống bịa)

Đòn bẩy quan trọng nhất: **mọi mệnh đề** trong mail phải truy vết được về nguồn trong State.

Luồng:
1. **Claim extraction** (LLM, nhiệt độ 0): tách draft thành danh sách claim nguyên tử (số liệu, đặc điểm khách, ROI, cam kết PoC…).
2. **Grounding check** (rule + match): mỗi claim phải khớp một trong:
   - `discovery.*` / `profile.*` (fact về khách),
   - `roi_metrics` của `referenced_case_study_id` trong catalog ([03](./03-agent-prompts.md)) — số ROI **chỉ** lấy từ đây,
   - thông tin công ty Sample Co từ ENV/knowledge base.
3. Claim không có nguồn → `violation: ungrounded_claim`. Số ROI lệch catalog → `violation: roi_mismatch`.

```jsonc
// State: grounding namespace (Critic Gate ghi)
"grounding": {
  "claims": [
    { "text": "FAX受注50件/日の手入力", "grounded": true, "source": "discovery.pain_points_raw" },
    { "text": "売上25%向上", "grounded": true, "source": "CS-004.roi_metrics" }
  ],
  "violations": [],            // ["ungrounded_claim", "roi_mismatch", ...]
  "grounded": true
}
```

### Tầng 2 — Keigo QA (rule trước, LLM judge sau)

Phần lớn quy tắc trong prompt Keigo ([03](./03-agent-prompts.md)) hiện để LLM **tự giác**. Critic Gate biến chúng thành kiểm tra cứng:

| Check (rule, tất định) | Vi phạm |
| ---------------------- | ------- |
| Cấm 「必ず」「100%」「絶対」 và cường điệu | `forbidden_expression` |
| Có 拝啓/敬具 (kyoto) hoặc đúng khung tone | `tone_structure` |
| Độ dài 400–650 ký tự JP | `length_out_of_range` |
| Không trộn tiếng Anh ngoài danh từ riêng | `language_mix` |
| Đúng 1 CTA | `multiple_cta` |
| Có placeholder chữ ký `{{sender_name}}` | `missing_signature` |

Sau rule, một **LLM judge** (Claude, nhiệt độ 0) chấm điểm 敬語 chuẩn xác / sắc thái / tự nhiên theo rubric, trả `keigo_score` 0–100 + `issues[]`.

```jsonc
"critic": {
  "keigo_score": 88,
  "rule_violations": [],
  "judge_issues": [],
  "gate_status": "pass",          // pass | block | needs_human
  "confidence": 0.91              // hợp nhất grounding + keigo + segment trust
}
```

### Quyết định gate

```
IF grounding.violations OR critic.rule_violations OR keigo_score < 70
    → gate_status = "block"  → quay lại keigo_copywriter (Self-Refine, đính kèm violations)
ELSE IF risk_tier == "high" OR confidence < τ_auto
    → gate_status = "needs_human"  → hitl_mail_gate
ELSE
    → gate_status = "pass"  → auto_send (xem Tự chủ tiệm tiến)
```

Self-Refine khi `block`: violations được nạp vào `reviewer_notes` như chỉ thị máy — Keigo sửa **chính xác** điểm trượt, không cần người. Vẫn áp trần 3 vòng → `human_escalation`.

---

## Tự chủ tiệm tiến (Progressive Autonomy)

Con người chỉ duyệt phần rủi ro; phần còn lại auto-send **có kiểm soát**.

### Risk tier (tất định, rẻ)

| Tier | Điều kiện | Mặc định |
| ---- | --------- | -------- |
| `high` | fit_score ≥ 85, enterprise/telecom (CS-002), hoặc giá trị deal lớn, hoặc segment mới chưa có lịch sử duyệt | luôn qua người |
| `medium` | SME thường, segment đã có lịch sử nhưng < N lần duyệt nhất quán | qua người cho tới khi đủ tin |
| `low` | segment đã được người duyệt ≥ N lần với tỉ lệ approve cao, không edit lớn | đủ điều kiện auto-send |

### Mô hình niềm tin theo segment

Hệ thống theo dõi, cho mỗi *(segment × case study × tone)*: tỉ lệ approve-lần-đầu, tỉ lệ edit, độ lớn edit. Khi vượt ngưỡng (vd ≥ 20 mail, approve-rate ≥ 95%, edit nhỏ) → segment đó hạ xuống `low` và bật auto-send.

```jsonc
"autonomy": {
  "risk_tier": "low",
  "decision_mode": "auto",        // auto | human
  "trust_segment_key": "manufacturing|CS-003|kyoto_formal",
  "audit_sampled": false          // true nếu lọt vào mẫu kiểm tra
}
```

### Sampling audit (lưới an toàn)

Kể cả mail auto-send, **random X%** (vd 10%) vẫn được đưa vào hàng đợi `/approvals` **để hậu kiểm** (không chặn gửi — đánh giá sau). Nếu hậu kiểm phát hiện lỗi vượt ngưỡng cho một segment → tự động **rút segment đó về `human`** (rollback niềm tin) và cảnh báo. Đây là cơ chế giữ chất lượng mà không duyệt 100%.

> Quyền tắt tự chủ là của Planner / safety_gate ([07-planner § Safety & HITL](./07-planner.md#safety--hitl)): vùng `keigo_overrides` hoặc thay đổi mạnh luôn ép `manual_approval_required`.

---

## Reject taxonomy (có cấu trúc)

`approvals.mail_reviewer_notes` hiện là free-text. Bổ sung trường phân loại để biến reject/edit thành **nhiên liệu học**:

```jsonc
"approvals": {
  "mail_status": "rejected",
  "reject_reasons": ["wrong_case_study", "cta_weak"],   // enum chuẩn hóa
  "mail_reviewer_notes": "...(tự do, tùy chọn)"
}
```

Enum gợi ý: `wrong_fact` · `roi_overclaim` · `keigo_tone` · `wrong_case_study` · `cta_weak` · `too_pushy` · `length` · `personalization_shallow` · `other`.

Dùng cho: (1) Planner điều chỉnh strategy/prompt; (2) thống kê lỗi theo agent/segment; (3) edit của người → ví dụ few-shot tốt (xem [10-learning-flywheel.md](./10-learning-flywheel.md)).

---

## Prompt-regression eval (chặn hỏng ngầm)

Knowledge Base UI cho phép sửa prompt theo version ([03](./03-agent-prompts.md), [06](./06-agent-api-contract.md)). Mỗi lần đổi `prompt_versions` → chạy eval **trước khi** set `is_current`:

1. **Golden set**: ~30–50 lead mẫu (đa segment) + nhãn kỳ vọng (Senses: phân loại đúng; Keigo: đạt grounding + keigo_score ≥ ngưỡng).
2. Chạy prompt mới trên golden set → so với baseline version.
3. **LLM-as-judge** + rule chấm; nếu điểm tụt > ngưỡng → **chặn promote**, cảnh báo Dashboard.

Lưu kết quả vào `prompt_eval_runs` (gắn `prompt_key` + version). Đây là CI cho prompt — không có nó, mỗi lần chỉnh prompt là đánh bạc.

---

## State Contract — phần mở rộng

Thêm các namespace (mirror tại `backend/app/graph/state.py`, đồng bộ [02 § State Contract](./02-agent-responsibility.md#shared-state-contract)):

- `grounding` — Critic Gate (Tầng 1) ghi
- `critic` — Critic Gate (Tầng 2 + quyết định) ghi
- `autonomy` — router tự chủ ghi
- `approvals.reject_reasons` — HITL ghi

---

## Node & routing (mở rộng [05](./05-agent-graph-flow.md))

| Node | File | Input | Output |
| ---- | ---- | ----- | ------ |
| `critic_gate` | `nodes/critic_gate.py` | `outreach`, `discovery`, `profile` | `grounding.*`, `critic.*`, `autonomy.*` |

```python
def route_after_critic(state) -> str:
    c = state.critic
    if c.gate_status == "block":
        return "keigo_copywriter" if state.outreach.revision_count < 3 else "human_escalation"
    if c.gate_status == "needs_human":
        return "hitl_mail_gate"
    return "outbound_sender"   # auto-send (có thể vẫn sampling-audit)
```

`keigo_copywriter → critic_gate → (block|needs_human|pass)`. Edge `keigo → hitl_mail_gate` cũ được thay bằng đi qua `critic_gate`.

---

## API & UI

- `GET /approvals` item bổ sung block `critic` + `grounding` để Reviewer thấy **pre-flight đã pass gì** (grounding ✅, keigo_score, violations) — giảm thời gian duyệt.
- `GET/PUT /settings/autonomy` — ngưỡng `τ_auto`, `N`, `audit_sample_pct`, bật/tắt auto-send theo segment.
- `GET /dashboard/autonomy` — % auto-send, approve-rate, segment đang ở tier nào, kết quả sampling audit.
- `POST /knowledge/prompts/{key}` chạy `prompt_eval` trước promote; trả `eval_run_id`.

UI Approvals ([UI/02-approvals-hitl.md](../UI/02-approvals-hitl.md)) thêm banner "Critic: ✅ grounded · Keigo 88 · low-risk" và (nếu auto-send) tab "Hậu kiểm (audit)".

---

## Prompts (key DB)

- `prompts.critic.grounding_v1` — claim extraction + grounding (nhiệt độ 0, JSON).
- `prompts.critic.keigo_judge_v1` — rubric chấm 敬語/tone (nhiệt độ 0, JSON `{score, issues[]}`).

Hyperparameters: cả hai nhiệt độ **0**, max tokens 1024 — ưu tiên ổn định.

---

## KPIs

- `auto_send_rate` (mục tiêu tăng an toàn theo thời gian)
- `grounding_violation_rate` (mục tiêu → 0)
- `keigo_qa_pass_rate`, `first_pass_approve_rate`
- `audit_defect_rate` (lỗi phát hiện khi hậu kiểm — phải thấp)
- `human_review_load` (số mail/người/ngày — mục tiêu giảm)

---

## Tài liệu liên quan

- [02-agent-responsibility.md](./02-agent-responsibility.md) — State Contract & HITL matrix
- [03-agent-prompts.md](./03-agent-prompts.md) — Keigo prompt & catalog ROI
- [05-agent-graph-flow.md](./05-agent-graph-flow.md) — graph & interrupt
- [09-engagement-engine.md](./09-engagement-engine.md) — follow-up & hội thoại (cũng dùng tiered HITL)
- [10-learning-flywheel.md](./10-learning-flywheel.md) — reject/edit → học
- [07-planner.md](./07-planner.md) — safety_gate điều phối tự chủ
