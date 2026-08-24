# 08 — Observability, Cost Control & Eval

Tài liệu thiết kế **lớp quan sát & kiểm soát chi phí** cho AI Revenue Squad. Một hệ multi-agent chạy trên LLM mà không có trace mức node, ngân sách cứng và eval thì không thể vận hành thực chiến — lỗi/chi phí trôi vô hình tới khi quá muộn.

> Bám: [agents/05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) (SSE events), [agents/06-agent-api-contract.md](./agents/06-agent-api-contract.md) (API/SSE), [07-deployment.md](./07-deployment.md) (ngân sách < 100 man/năm). Thay thế mục `08-observability.md` trong "Tài liệu dự kiến bổ sung".

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | --------------- |
| Node nào chậm/đắt/lỗi? | *Tracing mức node* |
| Tiêu hết ngân sách thì sao? | *Cost circuit breaker* |
| Chất lượng có tụt ngầm không? | *Quality monitors & eval* |
| Khi nào báo động? | *Alerting* |

---

## 1. Tracing mức node

Mỗi node phát một span (token in/out, latency, model, tool calls, lỗi). Tích hợp **LangSmith / Langfuse** (LangGraph hỗ trợ sẵn), bổ sung cho SSE events ([05](./agents/05-agent-graph-flow.md)) vốn chỉ ở mức UI.

```jsonc
// span chuẩn / node
{
  "workflow_id": "...", "node": "keigo_copywriter", "trace_id": "...",
  "model": "anthropic.claude-opus-4-8", "tokens_in": 1820, "tokens_out": 640,
  "cost_jpy": 4.2, "latency_ms": 4200, "tool_calls": ["rag_search_case_studies"],
  "status": "ok", "retry_count": 0
}
```

Lưu `node_traces` (gắn [data/07-database-schema.md](./data/07-database-schema.md)) + export ra tracing backend. Mỗi `workflow_id` ráp lại thành cây trace đầy đủ.

---

## 2. Metrics (3 lớp)

| Lớp | Ví dụ | Nguồn |
| --- | ----- | ----- |
| **Funnel** | discovered → profiled → sent → replied → meeting → won | `outcomes` ([agents/10](./agents/10-learning-flywheel.md)) |
| **Agent** | latency/cost/lỗi mỗi node, throughput | `node_traces` |
| **Cost** | JPY/ngày, JPY/lead, JPY/reply, % ngân sách năm | rollup |

Job `kpi-rollup` ([06](./agents/06-agent-api-contract.md)) tổng hợp về `kpi_daily_rollup` + `cost_daily_rollup`.

---

## 3. Cost circuit breaker (ngân sách cứng)

Ngân sách < 100 man/năm ([07-deployment](./07-deployment.md)) phải **enforce**, không chỉ hiển thị %.

- **Per-lead cap**: trần JPY/workflow; vượt → dừng, route `human_escalation` + cảnh báo.
- **Daily budget breaker**: chạm trần ngày → tạm dừng Senses scan + auto-send (HITL vẫn chạy), cảnh báo.
- **Annual guard**: cảnh báo ở 70%/85%/95% ngân sách năm.
- Bandit exploration ([agents/10](./agents/10-learning-flywheel.md)) bị giới hạn trong ngân sách còn lại.

```jsonc
"cost_guard": { "lead_cost_jpy": 38, "lead_cap_jpy": 80,
  "daily_spent_jpy": 9200, "daily_cap_jpy": 12000, "annual_budget_pct": 82 }
```

UI: card "Chi phí API Cloud" trên Dashboard ([UI/control-dashboard.md](./UI/control-dashboard.md)) hiển thị breaker + ngưỡng.

---

## 4. Quality monitors (chống tụt ngầm)

Liên kết các gate/eval đã định nghĩa, giám sát liên tục:

- `grounding_violation_rate`, `keigo_qa_pass_rate`, `audit_defect_rate` ([agents/08](./agents/08-trust-and-autonomy.md))
- `calibration_error`, `bandit_regret` ([agents/10](./agents/10-learning-flywheel.md))
- `reply_rate_by_touch` ([agents/09](./agents/09-engagement-engine.md))
- **Prompt-regression eval** chạy mỗi khi đổi `prompt_versions` ([agents/08 § Prompt-regression](./agents/08-trust-and-autonomy.md)) — chặn promote nếu điểm tụt.

---

## 5. Alerting

| Sự kiện | Kênh | Mức |
| ------- | ---- | --- |
| MCP/tool down (`tool.failed`) | Slack + Dashboard đỏ | cao |
| Mail send fail / bounce spike | Slack | cao |
| Budget breaker kích hoạt | Slack | cao |
| Quality monitor vượt ngưỡng | Slack + Dashboard | trung bình |
| Sampling audit defect ([agents/08](./agents/08-trust-and-autonomy.md)) | Dashboard | trung bình |

Dùng SSE event types sẵn có (`tool.failed`, `workflow.failed`, `agent.failed`) + thêm `budget.breaker`, `quality.regression`.

---

## 6. Health & readiness (gắn [07-deployment](./07-deployment.md))

`GET /health` (liveness) · `GET /ready` (Postgres + Bedrock + MCP) · `GET /api/v1/tools/health` (Integrations) · `GET /dashboard/observability` (trace summary, cost, quality monitors).

---

## Storage — phần mở rộng

| Bảng | Nội dung |
| ---- | -------- |
| `node_traces` | Span mỗi node (token/cost/latency) |
| `cost_daily_rollup` | Chi phí theo ngày/agent/model |
| `prompt_eval_runs` | Kết quả prompt-regression eval |

---

## Tài liệu liên quan

- [agents/05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) — SSE events & error handling
- [agents/06-agent-api-contract.md](./agents/06-agent-api-contract.md) — KPI/health API, internal jobs
- [agents/08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md) — quality gate & prompt eval
- [agents/10-learning-flywheel.md](./agents/10-learning-flywheel.md) — outcome metrics
- [07-deployment.md](./07-deployment.md) — ngân sách, health checks
- [UI/control-dashboard.md](./UI/control-dashboard.md) — KPI/cost cards
