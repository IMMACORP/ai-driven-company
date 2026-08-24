# 10 — Learning Flywheel (Outcome → Calibrate → Win-RAG → Bandit)

Tài liệu thiết kế **lớp học hỏi** — biến cỗ máy từ "công cụ gửi mail" thành "hệ thống bán hàng tự mạnh lên". Sức mạnh thật của multi-agent ở đây **không** nằm ở 5 agent giỏi, mà ở chỗ **outcome thật (reply / meeting / ký) chảy ngược** về hiệu chỉnh scoring, chọn case study, soạn mail và scan.

> Mở rộng [07-planner.md](./07-planner.md) (PDCA). Bám: [02](./02-agent-responsibility.md), [03](./03-agent-prompts.md), [08](./08-trust-and-autonomy.md), [09](./09-engagement-engine.md).

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | --------------- |
| `fit_score` có đáng tin không? | *Calibration từ outcome* |
| Lấy gì làm few-shot cho Keigo? | *Win-RAG (mail đã thắng)* |
| Volume thấp thì tối ưu kiểu gì? | *Bandit thay A/B* |
| Nhớ lịch sử khách thế nào? | *Account & Playbook memory* |

---

## 0. Outcome capture (nền móng)

Mọi thứ học được bắt đầu từ việc **ghi nhận kết quả** ở mọi mốc funnel.

```jsonc
// Bảng outcomes (append-only) — gắn workflow_id + 法人番号
{
  "workflow_id": "...", "corporate_number": "...",
  "stage": "replied",            // sent | replied | meeting_booked | proposal_sent | won | lost
  "label": "interested",
  "segment_key": "manufacturing|CS-003|kyoto_formal",
  "touch_index": 2,
  "occurred_at": "..."
}
```

Nguồn: SSE events ([05](./05-agent-graph-flow.md)), webhook reply ([09](./09-engagement-engine.md)), human flag (`/interest`), human nhập kết quả Genba meeting (won/lost + lý do).

---

## 1. Calibrate `fit_score`

Hiện `fit_score` là **một con số LLM thô**, chưa hiệu chỉnh ([02](./02-agent-responsibility.md)). Nâng cấp:

- **Phân rã sub-score** (Profiler trả): `pain_match`, `budget_signal`, `timing`, `legacy_fit`, `reachability` — minh bạch & tinh chỉnh được.
- **Calibration layer**: huấn luyện một mô hình nhẹ (logistic regression) ánh xạ sub-score → xác suất `reply` / `meeting` thực tế, cập nhật định kỳ từ `outcomes`. `fit_score` hiển thị = xác suất hiệu chỉnh, không phải linh cảm LLM.
- **Cold-start**: chưa đủ data → dùng heuristic + catalog (như hiện tại); chuyển dần sang calibrated khi đủ mẫu. Giám sát `calibration_drift` (predicted vs actual).

Ngưỡng routing `fit ≥ 60 / 40–59 / < 40` ([02 § Routing](./02-agent-responsibility.md#routing--conditional-edges)) trở thành **tham số do Planner chỉnh** theo outcome, không hard-code.

---

## 2. Win-RAG (few-shot động từ chiến thắng của chính mình)

RAG hiện chỉ có 4 case study **tĩnh** ([03](./03-agent-prompts.md)). Bổ sung kho **ví dụ đã thắng của chính ta**:

- Embed các `outreach` + `conversation` dẫn tới `replied`/`meeting`/`won`, gắn `segment_key`.
- Khi Keigo soạn mail cho một lead → retrieve top-k mail-thắng **cùng segment** làm few-shot động (bên cạnh case study tĩnh).
- "Mail nào từng convert công ty FAX/製造 ~50 người?" → nạp đúng ví dụ đó. Đây là lợi thế **cộng dồn**: càng chạy càng mạnh.

```
Keigo context = [case_study_chunks (tĩnh)] + [win_examples top-k theo segment (động)]
```

Bảng `win_examples(segment_key, content, embedding vector(1024), outcome_stage, weight)` — `weight` ưu tiên outcome sâu hơn (won > meeting > reply).

---

## 3. Planner = Multi-Armed Bandit (không phải A/B nặng)

Ở ngân sách < 100 man, volume thấp → A/B test thiếu sức mạnh thống kê. Dùng **bandit (Thompson sampling)** — hiệu quả mẫu hơn nhiều.

> **Hai nhịp:** bandit cập nhật posterior **liên tục** (nhẹ); còn **review chiến lược lớn theo PDCA chạy mỗi 3 tháng (quý)** — gom đủ dữ liệu một quý rồi mới chỉnh `scan_params`/`thresholds`/`keigo_overrides`/`rollout` ([07-planner § PDCA](./07-planner.md#planner--pdca-workflow)).

| Arm (lựa chọn để tối ưu) | Reward |
| ------------------------ | ------ |
| subject line variant | open / reply |
| tone (`kyoto_formal` vs `tokyo_pragmatic`) | reply |
| case study cho segment ranh giới | reply / meeting |
| **scan segment/keyword** (Senses) | lead_hot → reply |

- **Đóng vòng về Senses**: segment/keyword nào convert thì tăng `rollout_fraction` để cào thêm — đây chính là *"Senses tự mở rộng hướng tiếp cận"* trong Overview, nay có **ngân sách exploration** và reward rõ ràng (không trôi vào spam).
- Tích hợp `planner_strategies` / `planner_runs` ([07-planner](./07-planner.md)): mỗi arm là một strategy nhỏ; `outcome` (`pass`/`review`/`rollback`) lái cập nhật posterior.

```jsonc
// Bảng bandit_arms
{ "arm_key": "subject|cs003|v_question", "context": "manufacturing|CS-003",
  "alpha": 14, "beta": 6, "trials": 20, "last_updated": "..." }
```

Guardrail: exploration bị giới hạn `safety_gate` ([07-planner § Safety](./07-planner.md#safety--hitl)) — thay đổi `keigo_overrides` hoặc `rollout_fraction > 20%` vẫn cần người duyệt.

---

## 4. Memory (xuyên workflow)

Pipeline hiện chỉ có state **per-workflow**; thiếu trí nhớ dài hạn.

| Loại | Nội dung | Dùng để |
| ---- | -------- | ------- |
| **Account memory** | Toàn bộ lịch sử chạm 1 công ty (theo `法人番号`) | Tái tiếp cận sau vài tháng **không** bị "cold" lại; tránh trùng/loãng |
| **Playbook memory** | Phân tích won/lost theo segment, góc thắng/thua | Planner rút playbook; Keigo chọn góc |

`account_memory(corporate_number, touch_history jsonb, last_contacted_at, do_not_recontact_until, outcome_summary)`. Trước khi Senses spawn workflow mới → tra account memory để quyết định re-engage / suppress / đổi góc.

---

## 5. Offline eval của mô hình outcome

- Backtest calibration & bandit trên lịch sử trước khi áp (Planner "Check" phase, [07-planner](./07-planner.md)).
- Giám sát drift: predicted vs actual reply-rate; nếu lệch → cảnh báo, không tự áp.
- Liên kết prompt-regression eval ([08-trust-and-autonomy](./08-trust-and-autonomy.md)).

---

## State / Storage — phần mở rộng

Bảng mới (gợi ý, gắn [data/07-database-schema.md](../data/07-database-schema.md)):

| Bảng | Nội dung |
| ---- | -------- |
| `outcomes` | Append-only mọi mốc funnel + segment_key |
| `win_examples` | Mail/đối thoại thắng + embedding (Win-RAG) |
| `bandit_arms` | Posterior từng arm |
| `account_memory` | Lịch sử chạm theo 法人番号 |
| `fit_calibration_runs` | Tham số mô hình + drift |

Per-workflow: thêm `workflow.segment_key`, `profile.subscores`.

---

## API & UI

- `GET /dashboard/planner/kpi` mở rộng: reply-rate theo segment/arm, calibration drift, bandit posteriors.
- `GET /accounts/{corporate_number}` — account memory (lịch sử chạm, outcome).
- `POST /workflows/{id}/outcome` — human nhập kết quả Genba (won/lost + lý do).
- Internal job `kpi-rollup` ([06](./06-agent-api-contract.md)) mở rộng: cập nhật calibration + bandit posterior + win_examples embed.

---

## KPIs (meta — đo chính cỗ máy học)

- `calibration_error` (predicted vs actual)
- `win_rag_lift` (reply-rate có vs không có few-shot động)
- `bandit_regret` / `time_to_best_arm`
- `reengagement_win_rate` (account memory có hiệu quả không)

---

## Tài liệu liên quan

- [07-planner.md](./07-planner.md) — PDCA & strategy/run (bandit kế thừa)
- [08-trust-and-autonomy.md](./08-trust-and-autonomy.md) — reject/edit → tín hiệu học
- [09-engagement-engine.md](./09-engagement-engine.md) — sequence/góc → arm
- [02-agent-responsibility.md](./02-agent-responsibility.md) — fit_score & routing
- [data/07-database-schema.md](../data/07-database-schema.md) — bảng mới
