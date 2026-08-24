# 07 — Planner Agent & PDCA Design

Tài liệu này mô tả chi tiết vai trò của **Planner Agent** trong AI Revenue Squad: làm chiến lược, quản lý PDCA, đánh giá hiệu suất, và điều chỉnh pipeline dựa trên kết quả thực tế.

---

## Mục đích

Planner Agent không phải là Agent quét lead, viết mail, hay tạo proposal. Đây là Agent điều phối chiến lược giữa các Agent, giúp hệ thống không chạy rời rạc mà chạy theo vòng lặp học hỏi:

- **Plan:** xây dựng chiến lược và tham số cho Senses/Profiler/Keigo.
- **Do:** áp dụng chiến lược qua rollout, dry-run, hoặc A/B experiment.
- **Check:** đo lường KPI, so sánh với baseline, backtest trên lịch sử.
- **Act:** đề xuất hoặc thực thi thay đổi, rollback khi cần.

## Phạm vi trách nhiệm

| Làm                                     | Không làm                                          |
| --------------------------------------- | -------------------------------------------------- |
| Xây dựng strategy config cho workflow   | Quét lead trực tiếp                                |
| Ước tính KPI target / rollout threshold | Viết nội dung Keigo hoặc slide                     |
| Tổng hợp metrics / phiếu phản hồi       | Quyết định endpoint mail gửi                       |
| Chỉ định segment / fit threshold        | Thay đổi dữ liệu khách hàng thủ công               |
| Đề xuất self-refine rule / rollback     | Tự động gỡ bỏ human approval trong vùng rủi ro cao |

## Planner Agent outputs

Planner Agent sinh ra các object thiết kế chiến lược:

- `planner.strategy`:
  - `strategy_id`
  - `version`
  - `description`
  - `target_segments` (industry, lead_temperature, fit_score range, case_study_tag)
  - `scan_params` (platform priority, keyword list, crawl scope)
  - `profile_thresholds` (fit >= X, nurture band, archive band)
  - `keigo_overrides` (tone_profile, CTA style, case study focus)
  - `rollout_fraction` (ví dụ 10% lead hot, 30% lead warm)
  - `safety_gate` (manual_approval_required, max_daily_send, **`max_send_per_run` = 50**, experiment_mode)
  - `created_at`, `created_by`

> **Trần gửi mỗi lần chạy:** mặc định **`max_send_per_run = 50`** — một lần chạy outbound/follow-up dispatch chỉ gửi tối đa 50 mail (phù hợp giới hạn Titan + warm-up + kiểm soát chi phí). Lead vượt 50 → hàng đợi, gửi ở lần chạy kế. Cấu hình ENV: `SEND_BATCH_LIMIT` ([07-deployment](../07-deployment.md)).

- `planner.run`:
  - `run_id`
  - `strategy_id`
  - `workflow_ids` hoặc sample `workflow_ids`
  - `period_start` / `period_end`
  - `metrics` (open_rate, reply_rate, interested_rate, conversion_rate, avg_fit_score, cost_per_lead)
  - `baseline_metrics`
  - `outcome` (`pass` | `review` | `rollback`)
  - `recommendation` (retain / expand / revise / rollback)
  - `notes`

- `planner.advice` (optional): chỉ thị gợi ý cho từng Lead / workflow nếu cần tinh chỉnh riêng biệt.

## State & storage

### Shared State

Planner Agent không cần ghi toàn bộ `ClientProfileObject` của từng khách hàng.
Tốt nhất giữ Planner state ở một namespace riêng hoặc bảng riêng, đồng bộ thông qua workflow metadata.

**Gợi ý schema:**

- `planner_strategies`
  - `strategy_id` PK
  - `name`
  - `version`
  - `status` (`draft` | `active` | `paused` | `retired`)
  - `config_json`
  - `created_at`
  - `updated_at`
  - `created_by`

- `planner_runs`
  - `run_id` PK
  - `strategy_id` FK
  - `period_start`
  - `period_end`
  - `metrics_json`
  - `baseline_json`
  - `outcome`
  - `recommendation`
  - `notes`
  - `created_at`

### Optional per-workflow metadata

- `workflow.strategy_id`
- `workflow.strategy_version`
- `workflow.experiment_tag`
- `workflow.planner_advice`

## Planner & PDCA workflow

> **Chu kỳ PDCA = 3 tháng (quý):** vòng đánh giá & điều chỉnh strategy chính thức chạy **mỗi 3 tháng** — gom đủ dữ liệu một quý rồi mới Plan→Do→Check→Act để chỉnh `scan_params`/`profile_thresholds`/`keigo_overrides`/`rollout`. (Bandit/auto-tune nhẹ có thể chạy liên tục giữa các quý — [10-learning-flywheel](./10-learning-flywheel.md) — nhưng review chiến lược lớn theo quý.) Cron: `PLANNER_PDCA_CRON` ([07-deployment](../07-deployment.md)).

### Plan

- Lấy dữ liệu từ:
  - past runs / experiments
  - KPI dashboard
  - current marketing objective
  - human feedback
- Sinh strategy config mới.
- Nếu không đủ dữ liệu, thực hiện `dry-run` hoặc `simulate`.

### Do

- Áp dụng strategy vào:
  - `Senses Agent` scan params
  - `Profiler Agent` thresholds
  - `Keigo Copywriter` tone / case study focus
- Triển khai bằng cách update `workflow` metadata hoặc trigger job `POST /planner/strategies/{id}/apply`.

### Check

- Thu thập feedbacks từ:
  - `GET /dashboard/kpi`
  - `workflow` history
  - `approvals` và `outbound` results
- So sánh với baseline.
- Kiểm tra rủi ro: sample size, confidence, drift.

### Act

- Nếu strategy đạt:
  - `retain` hoặc `expand`
- Nếu strategy không đạt
  - `revise` với điều chỉnh nhỏ
  - `rollback` nếu KPI tụt quá ngưỡng
- Nếu risk cao
  - human approval bắt buộc trước khi apply

## KPIs Planner theo dõi

- `open_rate`
- `reply_rate`
- `positive_reply_rate`
- `conversion_rate` (interested / proposal / closed)
- `avg_fit_score`
- `cost_per_lead`
- `lead_velocity` (số lead hot/week)
- `approval_delay` (thời gian HITL duyệt)

## Safety & HITL

Planner Agent cần các rule mặc định:

- `auto_apply` chỉ khi `rollout_fraction <= 10%` và `uplift >= 10%`
- `manual_approval_required` nếu thay đổi:
  - `keigo_overrides`
  - `rollout_fraction > 20%`
  - `profile_thresholds` giảm mạnh
- `rollback` tự động nếu:
  - `reply_rate` giảm > 20% so baseline
  - `positive_reply_rate` giảm > 15%
  - `conversion_rate` giảm > 10%

## Planner prompts

Planner cần prompt templates riêng:

- Strategy generation: nhập `recent run summary`, `current KPI`, `objective`, `constraints`.
- Strategy evaluation: nhập `previous strategy`, `metrics`, `recommendation`.
- Self-refine: nhập `human feedback`, `metric drift`, `suggested action`.

## API & UI

### API

- `GET /planner/strategies`
- `POST /planner/strategies`
- `GET /planner/strategies/{id}`
- `POST /planner/strategies/{id}/apply`
- `GET /planner/runs`
- `GET /planner/runs/{id}`
- `GET /dashboard/planner/kpi`

### UI

Dashboard cần hiển thị:

- strategy hiện tại và trạng thái
- kế hoạch rollout
- KPIs theo run
- lịch sử Planner run + recommendation
- nút `Approve / Pause / Rollback`

## Implementation notes

- Planner có thể được chạy theo cron hoặc theo event khi `run_history` mới xuất hiện.
- Nếu hệ thống sử dụng LangGraph, Planner có thể là một node điều phối độc lập hoặc một microservice đọc state và viết metadata.
- Nên lưu chuỗi thay đổi strategy để audit.
- **Hiện thực hóa learning:** A/B nặng kém hiệu quả ở volume thấp (< 100 man) — dùng **multi-armed bandit (Thompson sampling)** + calibrate `fit_score` từ outcome. Chi tiết tại [10-learning-flywheel.md](./10-learning-flywheel.md) (bandit arms, win-RAG, account/playbook memory). Mỗi arm = một strategy nhỏ; `outcome` lái cập nhật posterior.

---

## Liên kết tài liệu

- `00-Overview.md` — Cấu trúc business funnel
- [`agents/10-learning-flywheel.md`](./10-learning-flywheel.md) — Bandit, calibrate, win-RAG, memory (hiện thực PDCA)
- `agents/02-agent-responsibility.md` — Trách nhiệm & State Contract
- `agents/05-agent-graph-flow.md` — Graph flow & conditional edges
- `agents/06-agent-api-contract.md` — API map
- `UI/control-dashboard.md` — Wireframe Planner panel
- `schemas/migrations/011_planner_strategies.sql` — Planner schema
- `schemas/migrations/012_planner_runs.sql` — Planner run schema
