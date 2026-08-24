# Control Dashboard — Wireframe

> **API & SSE:** [06-agent-api-contract.md](../agents/06-agent-api-contract.md) · **Agent trạng thái:** [02-agent-responsibility.md](../agents/02-agent-responsibility.md) · **Mục lục:** [README.md](../README.md)

## 🟦 MÀN HÌNH 1: CONTROL DASHBOARD (Bàn Điều Khiển Trung Tâm)

Màn hình này cung cấp cái nhìn tổng thể về hiệu suất của cả 5 Agent, tình trạng ngân sách và các điểm cần con người can thiệp (HITL).

### Layout Thiết Kế

```
+---------------------------------------------------------------------------------------------------------+
| [SAMPLE CO AI]  Dashboard  |  Workflow  |  Approvals (5)  |  Knowledge Base  |  Settings    [User Icon] |
+---------------------------------------------------------------------------------------------------------+
|  KPI OVERVIEW (Tháng này)                                                                              |
|  +--------------------+  +--------------------+  +--------------------+  +--------------------+        |
|  | Tổng số Lead Hot  |  | Tỷ lệ Chuyển đổi   |  | Doanh thu Dự kiến  |  | Chi phí API Cloud  |        |
|  | **142 Leads**      |  | **18.5%**          |  | **4,500,000 JPY**  |  | **12,500 JPY**     |        |
|  | (+12% vs tháng tr.)|  | (Mục tiêu: 15%)    |  | (Pipeline)         |  | (82% ngân sách)    |        |
|  +--------------------+  +--------------------+  +--------------------+  +--------------------+        |
+---------------------------------------------------------------------------------------------------------+
|  5-AGENT PERFORMANCE MONITOR                                                                            |
|  +---------------------------------------------------------------------------------------------------+  |
|  | Agent Name       | Status      | Nhiệm vụ chính hôm nay               | Sản phẩm đầu ra (Hôm nay) |  |
|  +------------------+-------------+--------------------------------------+---------------------------+  |
|  | 🔍 Senses Agent  | [● RUNNING] | Quét sàn PRONI, Saleshub, LinkedIn   | Lọc được 34 Lead thô      |  |
|  | 📊 Profiler Agent| [● IDLE]    | Phân tích Tech-stack 12 công ty SME  | Cập nhật 12 hồ sơ "bệnh án"| |
|  | ✍️ Keigo Writer  | [⚠️ WAITING]| Soạn 8 Pitch Mail (Chờ duyệt nội dung)| 5 Mail đã duyệt, 3 Chờ    |  |
|  | 🧭 Planner Agent | [⚠️ DECIDING]| Điều phối strategy PDCA, chỉnh rollout| 2 strategy run, 1 đề xuất  |  |
|  | 📐 Pitch Arch.   | [● IDLE]    | Gen cấu trúc slide cho 5 khách hẹn   | 5 Bộ Slide Proposal (.pptx)| |
|  +------------------+-------------+--------------------------------------+---------------------------+  |
+---------------------------------------------------------------------------------------------------------+
|  HUMAN-IN-THE-LOOP (HITL) APPROVAL QUEUE                                                                |
|  1. [Pitch Mail] Gửi Công ty Sản xuất Ogasawara (SME lâu đời) - Xem thử & Duyệt | [🟢 Approve] [🔴 Reject] |
|  2. [Proposal] Slide DX Vận tải cho Seino Partner - Xem file & Duyệt           | [🟢 Approve] [🔴 Reject] |
+---------------------------------------------------------------------------------------------------------+

```

> **Ghi chú:** Trong "5-AGENT PERFORMANCE MONITOR", **Critic Gate** (kiểm soát chất lượng tự động) chạy TRƯỚC khi vào HITL — xem [08-trust-and-autonomy.md](../agents/08-trust-and-autonomy.md).

### Các Component Cần Thiết Khác Trên Dashboard:

* **Biểu đồ Token Usage & API Cost:** Theo dõi chi phí Bedrock (Claude 4.x routing, Titan Embed) — xem [10-tooling-and-cost.md](../10-tooling-and-cost.md), ngân sách 100 man/năm.
* **Planner Strategy Panel:** Hiển thị strategy hiện tại, rollout fraction, KPI target, outcome/recommendation và nút `Approve / Pause / Rollback`.
* **Live Activity Feed:** Cập nhật dòng hoạt động liên tục của Agent dưới dạng nhật ký (Ví dụ: *“10:15 - Senses Agent phát hiện 1 request béo bở trên PRONI”*).
* **Autonomy & Trust Panel:** Tỉ lệ auto-send, approve-rate lần đầu, segment đang ở tier nào (high/medium/low), kết quả sampling audit, nút kill-switch tắt auto-send — xem [08-trust-and-autonomy.md](../agents/08-trust-and-autonomy.md).
* **Cost Circuit Breaker:** % ngân sách năm (100 man), JPY/lead, JPY/reply, trạng thái breaker (ngày/lead), cảnh báo ngưỡng 70/85/95% — xem [08-observability.md](../08-observability.md).
* **Engagement Monitor:** Số workflow theo touch (1/4..4/4), số đang hội thoại (SDR), meeting booking rate — xem [09-engagement-engine.md](../agents/09-engagement-engine.md).
* **Compliance Health:** Trạng thái SPF/DKIM/DMARC, bounce/complaint rate, số suppression, opt-out gần đây — xem [09-security-compliance.md](../09-security-compliance.md).
* **Learning Flywheel Panel:** Calibration drift của fit_score, bandit arm đang thắng, win-RAG lift — xem [10-learning-flywheel.md](../agents/10-learning-flywheel.md).

---

## 🟦 MÀN HÌNH 2: WORKFLOW MONITOR (Giám Sát Luồng Chạy - LangGraph Visualizer)

Màn hình này mô phỏng đồ thị trạng thái (Stateful Graph) của hệ thống. Bạn sẽ nhìn thấy trực quan dữ liệu của một khách hàng đang chạy đến bước nào và Agent nào đang xử lý nó.

### Layout Thiết Kẽ

```
+---------------------------------------------------------------------------------------------------------+
| Workflow: [ Outbound B2B Sales Flow v2.6 ]                                         [ Chạy thử nghiệm ] |
+---------------------------------------------------------------------------------------------------------+
|                                                                                                         |
|   +------------------+       +--------------------+       +--------------------+                        |
|   |   Senses Agent   | ----> |   Profiler Agent   | ----> |  Keigo Copywriter  |                        |
|   |  (Quét Data thô) |       | (Phân tích SME DB) |       |  (Soạn Thư Chào)   |                        |
|   +------------------+       +--------------------+       +--------------------+                        |
|        [🟢 Done]                    [🟢 Done]                    [🟡 Processing...]                    |
|                                                                      │                                  |
|                                                                      ▼                                  |
|                                                           +--------------------+                        |
|                                                           | HITL INTERCEPTOR   |                        |
|                                                           | (Chờ bạn phê duyệt)|                        |
|                                                           +--------------------+                        |
|                                                                  [🔵 PAUSED]                             |
|                                                                      │                                  |
|                                              ┌───────────────────────┴───────────────────────┐          |
|                                              ▼ [Nếu bấm Approve]                             ▼ [Nếu Sửa] |
|                                   +--------------------+                          +--------------------+|
|                                   |  Outbound Sender   |                          |   Self-Refine Loop ||
|                                   | (Tự động gửi mail) |                          | (Agent tự viết lại)||
|                                   +--------------------+                          +--------------------+|
|                                                                                                         |
+---------------------------------------------------------------------------------------------------------+
|  STATE OBJECT VIEWER (Dữ liệu hiện tại của Khách hàng đang chọn)                                        |
|  {                                                                                                      |
|    "company_name": "Yamamoto Logistics KPI", "size": "45 employees",                                    |
|    "current_pain": "Xử lý chứng từ vận tải bằng tay tốn 4 tiếng/ngày",                                  |
|    "target_package": "Logistics Multi-Agent AI (Case Study 4)",                                         |
|    "generated_pitch_text": "拝啓、山本社長。貴社の物流現場での伝票入力業務の自動化について..."          |
|  }                                                                                                      |
+---------------------------------------------------------------------------------------------------------+

```

---

## 🟦 MÀN HÌNH 3: CÁC MÀN HÌNH QUẢN LÝ HỆ THỐNG THIẾT YẾU (Khuyên dùng)

Để vận hành công ty IT một cách khoa học mà không cần nhiều nhân sự, bạn cần bổ sung thêm 3 màn hình quản trị sau:

### 1. Màn hình Tập Trung Phê Duyệt (Central HITL Reviewer)

Wireframe chi tiết: **[02-approvals-hitl.md](./02-approvals-hitl.md)** — queue, split-screen mail/proposal, Self-Refine, map API.

Tóm tắt: duyệt chính thức trên Dashboard (Slack chỉ thông báo); trái = context + rationale, phải = Keigo / slide preview; **Duyệt & Gửi** / **Từ chối** / **Chỉnh sửa**.



### 2. Màn hình Quản Lý Kho Tri Thức (Knowledge Base & Prompt IDE)

Đây là nơi bạn "nạp đạn" cho AI. Khi công ty Sample Co có thêm case study mới hoặc thay đổi chiến lược giá, bạn cập nhật tại đây để các Agent tự động học theo qua giao thức MCP.

* **Component cốt lõi:**
* *Quản lý Case Study:* Nơi lưu trữ 4 Case Study lớn (Simple ERP, NTT AI, Automation, Logistics Agent).
* *Prompt Master Configuration:* Cho phép bạn điều chỉnh "tính cách" của Keigo Writer (Ví dụ: Muốn viết giọng văn trang trọng, khiêm nhường chuẩn mực Kyoto hay viết ngắn gọn, thực dụng kiểu Tokyo).



### 3. Màn hình Kết Nối Công Cụ (MCP Server Integrations)

Màn hình quản lý các kết nối API đầu vào và đầu ra của hệ thống.

* **Component cốt lõi:**
* *Đầu vào:* Trạng thái kết nối của các Tool Scraper (Cào dữ liệu) trên sàn PRONI, Saleshub, Google Maps API.
* *Đầu ra:* Kết nối với hệ thống Mail Server công ty (Google Workspace / Outlook) để gửi mail dưới danh nghĩa của bạn một cách hợp pháp và an toàn, tránh bị rơi vào hộp thư rác (Spam).

---

**Tài liệu liên quan:** [README.md](../README.md) · HITL: [02-approvals-hitl.md](./02-approvals-hitl.md) · API: [06-agent-api-contract.md](../agents/06-agent-api-contract.md) · Graph: [05-agent-graph-flow.md](../agents/05-agent-graph-flow.md) · Trust & Autonomy: [08-trust-and-autonomy.md](../agents/08-trust-and-autonomy.md) · Engagement: [09-engagement-engine.md](../agents/09-engagement-engine.md) · Learning: [10-learning-flywheel.md](../agents/10-learning-flywheel.md) · Observability: [08-observability.md](../08-observability.md) · Security & Compliance: [09-security-compliance.md](../09-security-compliance.md)