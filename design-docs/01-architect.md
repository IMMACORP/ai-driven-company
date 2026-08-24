Để hiện thực hóa đội ngũ **AI Revenue Squad** hoạt động tự động, có khả năng tự sửa lỗi và tích hợp điểm chặn phê duyệt của con người (HITL), chúng ta cần một kiến trúc hệ thống chú trọng vào **Quản lý trạng thái (State Management)** thay vì chỉ gọi API dạng chuỗi tuần tự đơn giản.

> **Mục lục:** [README.md](./README.md) · Nghiệp vụ: [00-Overview.md](./00-Overview.md)


---

### 🏗️ KIẾN TRÚC HỆ THỐNG (AGENTIC ARCHITECTURE)

Hệ thống sẽ vận hành theo mô hình **Stateful Graph (Đồ thị có trạng thái)**. Một "State" chung (chứa thông tin khách hàng, lịch sử phân tích, dự thảo email) sẽ được truyền qua các Agent. Mỗi Agent giống như một nút (Node) trên đồ thị, đọc State, thực thi nhiệm vụ thông qua các công cụ (Tools), cập nhật lại State và chuyển tiếp đến Node tiếp theo dựa trên các điều kiện logic (Conditional Edges).


```mermaid
graph TD
    %% Base Infrastructure
    subgraph Data_Sources [Nguồn dữ liệu đầu vào]
        A[Sàn Matching: PRONI / Saleshub] -->|Scraped Data| B(Senses Agent)
        A2[LinkedIn / Web Doanh nghiệp] -->|Raw HTML| B
    end

    subgraph Agent_Orchestration [Tầng điều phối - LangGraph]
        B -->|1. Phát hiện Lead| State{Shared State / Data Object}
        State -->|2a. Kiểm tra strategy| P(Planner Agent)
        P -->|2b. Áp dụng threshold / rollout| C(Profiler Agent)
        C -->|Sử dụng MCP Tool| Tools[Web Scrapers / Corporate DB API]
        Tools -->|Trả kết quả| C
        C -->|3. Cập nhật hồ sơ doanh nghiệp| State
        
        State -->|4. Tạo nội dung tiếp cận| D(Keigo Copywriter)
        D -->|5. Dự thảo Pitch Mail / Proposal| State
    end

    subgraph Human_In_The_Loop [Tầng phê duyệt - HITL]
        State -->|6. Kích hoạt Interceptor| E{FastAPI Backend}
        E -->|7. Gửi Webhook| F[Slack App]
        F -->|8. Bạn bấm APPROVE / REJECT| E
        E -->|9. Cập nhật trạng thái duyệt| State
    end

    subgraph Execution [Tầng thực thi]
        State -->|10. Nếu Approved| G(Outbound Sender)
        G -->|Gửi Mail / Message| H[Khách hàng SME Nhật]
    end

    %% Styling
    style State fill:#f9f,stroke:#333,stroke-width:2px
    style F fill:#bbf,stroke:#333,stroke-width:2px
    style H fill:#bfb,stroke:#333,stroke-width:2px

```

---

### 🛠️ TECH STACK


Sơ đồ kiến trúc Tech Stack đã được tinh giản tối đa bằng **Mermaid.js**:

```mermaid
graph TD
    %% Tầng UI/UX (Next.js)
    subgraph UI_Layer [Tầng UI/UX - Unified Next.js App]
        A[Next.js 15 Web App Dashboard] -->|1. Xem Pipeline & Duyệt HITL trực quan| A
        A -->|2. Cấu hình Prompt & Kho tri thức RAG| A
    end

    %% Tầng Backend & Điều phối (Hợp nhất thành 1 Service Python để tối giản)
    subgraph App_Layer [Tầng Nghiệp Vụ & Điều Phối - Python Core]
        B[FastAPI Web Server] <-->|SSE / WebSockets: Cập nhật trạng thái Agent Realtime| A
        C[LangGraph Engine] <-->|Quản lý Trạng thái & Vòng lặp Agent| B
    end

    %% Tầng AI & Giao tiếp Công cụ
    subgraph AI_Tool_Layer [Tầng LLM Gateway & MCP Tools]
        D[AWS Bedrock Gateway] <-->|Model Agnostic API| C
        D -->|Claude 4.x routing — Keigo dùng Opus 4.8| D1[Anthropic Claude]
        
        E[MCP Server] <-->|Giao thức kết nối công cụ tiêu chuẩn| C
        E -->|Scraping Tool| E1[Crawl4AI]
        E -->|Platform APIs| E2[PRONI / Saleshub / LinkedIn APIs]
    end

    %% Tầng Lưu trữ (Một DB duy nhất cho startup)
    subgraph Storage_Layer [Tầng Lưu Trữ Tối Giản]
        F[(PostgreSQL DB)] <-->|LangGraph Checkpointer: Lưu vết trạng thái Graph| C
        F -->|pgvector: Lưu kho tri thức RAG Case Studies| F
    end

    %% Thiết lập màu sắc trực quan
    classDef layer fill:#f8fafc,stroke:#cbd5e1,stroke-width:2px,stroke-dasharray: 5 5;
    classDef frontend fill:#eff6ff,stroke:#1d4ed8,stroke-width:1px;
    classDef backend fill:#f0fdf4,stroke:#16a34a,stroke-width:1px;
    classDef llm fill:#faf5ff,stroke:#7c3aed,stroke-width:1px;
    classDef db fill:#fff1f2,stroke:#e11d48,stroke-width:1px;

    class UI_Layer,App_Layer,AI_Tool_Layer,Storage_Layer layer;
    class A frontend;
    class B,C backend;
    class D,D1,E,E1,E2 llm;
    class F db;

```

> **Lưu ý kiến trúc:** Lõi 5-Agent (Senses → Planner → Profiler → Copywriter → Architect) được bao bọc bởi **4 lớp cắt ngang (cross-cutting layers)**: (a) **lớp niềm tin / Critic Gate** — factual-grounding + Keigo QA ([agents/08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md)); (b) **lớp tiếp cận** — follow-up cadence + SDR conversation + meeting booking ([agents/09-engagement-engine.md](./agents/09-engagement-engine.md)); (c) **lớp học hỏi** — learning flywheel: calibrate fit_score, win-RAG, bandit Planner ([agents/10-learning-flywheel.md](./agents/10-learning-flywheel.md)); (d) **lớp tuân thủ + observability** — 特電法/APPI, suppression, idempotent send ([09-security-compliance.md](./09-security-compliance.md)) cùng tracing/metrics/cost circuit breaker ([08-observability.md](./08-observability.md)). Các lớp này quấn quanh đồ thị LangGraph chứ không thay thế luồng State chính.

---

### Folder Structure
```text
ai-driven-company/
├── .github/workflows/       # CI/CD Pipelines (Deploy lên AWS Fargate/Vercel)
├── schemas/                 # PostgreSQL + pgvector (migrations & seeders)
│   ├── migrations/          # 001_extensions … 010_rls_optional
│   ├── seeders/             # Case Studies CS-001..004, prompts, keywords
│   └── README.md            # Chạy migrate/seed — ERD: design-docs/data/07-database-schema.md
│
├── design-docs/             # Tài liệu thiết kế — bắt đầu tại README.md
├── frontend/                # Next.js 15 (Unified Dashboard)
│   ├── src/
│   │   ├── app/             # App Router
│   │   │   ├── layout.tsx
│   │   │   ├── page.tsx     # Dashboard Overview (KPIs, Agent Status)
│   │   │   ├── workflow/    # Màn hình giám sát LangGraph trực quan
│   │   │   ├── approvals/   # Màn hình duyệt thư/slide (HITL Interface)
│   │   │   └── knowledge/   # Quản lý Prompt và Kho tri thức RAG
│   │   ├── components/      # UI Components (Shadcn UI + Tailwind)
│   │   │   ├── ui/          # Core components (button, card, dialog...)
│   │   │   └── shared/      # WorkflowGraphVisualizer, LiveActivityFeed...
│   │   ├── hooks/           # Custom hooks (useSSE for realtime update)
│   │   └── types/           # TypeScript interfaces (Đồng bộ với JSON State)
│   ├── package.json
│   └── tailwind.config.js
│
├── backend/                 # Python Core (FastAPI + LangGraph Engine)
│   ├── app/
│   │   ├── api/             # Tầng API Gateway (FastAPI)
│   │   │   ├── v1/
│   │   │   │   ├── endpoints/agents.py    # Trigger Graph, lấy trạng thái
│   │   │   │   ├── endpoints/approvals.py # Nhận lệnh gật/lắc (HITL) từ Next.js
│   │   │   │   └── sse.py                 # Luồng đẩy data realtime lên Frontend
│   │   │   └── main.py
│   │   │
│   │   ├── core/            # Cấu hình hệ thống
│   │   │   ├── config.py    # Quản lý ENV (AWS Bedrock Keys, DB URL)
│   │   │   └── database.py  # Kết nối PostgreSQL (SQLAlchemy / SQLModel)
│   │   │
│   │   └── graph/           # Trái tim của hệ thống: LangGraph Engine
│   │       ├── state.py     # Định nghĩa Shared State (ClientProfileObject)
│   │       ├── graph.py     # Tổng hợp và biên dịch Đồ thị (Compile Graph)
│   │       ├── nodes/       # Các Agent độc lập (Các nút của đồ thị)
│   │       │   ├── senses.py        # 1. Quét & Phát hiện Lead thô
│   │       │   ├── planner.py       # 1a. Planner Agent / PDCA
│   │       │   ├── profiler.py      # 2. Phân tích & Làm giàu dữ liệu
│   │       │   ├── copywriter.py    # 3. Soạn thư Keigo chuẩn Nhật
│   │       │   ├── architect.py     # 4. Lắp ghép Slide Proposal
│   │       │   ├── critic_gate.py   # Critic Gate: grounding + Keigo QA (08-trust-and-autonomy)
│   │       │   ├── followup.py      # Follow-up cadence scheduler (09-engagement-engine)
│   │       │   ├── conversation.py  # SDR conversation handler (09-engagement-engine)
│   │       │   └── compliance.py    # Compliance guard: suppression + idempotent send (09-security-compliance)
│   │       └── edges/       # Logic điều hướng luồng chạy
│   │           └── routing.py       # Kiểm tra điều kiện (HITL Approved? -> Go)
│   │   │
│   │   └── tools/           # Công cụ nội bộ gọi từ các Node (không qua MCP)
│   │       ├── booking.py           # Calendar/meeting booking
│   │       └── internal/            # Công cụ nội bộ chuyên biệt
│   │           └── win_rag.py       # RAG từ mail đã thắng (10-learning-flywheel)
│   │
│   └── Dockerfile           # Đóng gói chạy trên AWS ECS Fargate
│
├── mcp-servers/             # Các công cụ kết nối độc lập qua giao thức MCP
│   ├── scraper/             # Server chuyên cào dữ liệu (Crawl4AI)
│   └── japan-corp-api/      # Server chuyên kết nối API Thuế, Indeed Japan...
│
└── docker-compose.yml       # Khởi chạy toàn bộ hệ thống (Next.js + FastAPI + Postgres) tại Local
```

---

## Tài liệu liên quan

- [README.md](./README.md) — Mục lục & nguồn sự thật từng chủ đề
- [00-Overview.md](./00-Overview.md) — Vision & Sales funnel
- [agents/02-agent-responsibility.md](./agents/02-agent-responsibility.md) — State Contract & routing
- [agents/05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) — LangGraph compile
- [agents/08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md) — Critic Gate (grounding + Keigo QA), tự chủ tiệm tiến, prompt eval
- [agents/09-engagement-engine.md](./agents/09-engagement-engine.md) — Follow-up cadence, SDR conversation, meeting booking
- [agents/10-learning-flywheel.md](./agents/10-learning-flywheel.md) — Calibrate fit_score, win-RAG, bandit Planner, account/playbook memory
- [08-observability.md](./08-observability.md) — Tracing mức node, metrics, cost circuit breaker, eval
- [09-security-compliance.md](./09-security-compliance.md) — 特電法/APPI, suppression, entity resolution 法人番号, deliverability, idempotent send
- [07-deployment.md](./07-deployment.md) — Docker, AWS, ENV
- [data/07-database-schema.md](./data/07-database-schema.md) — ERD thiết kế bảng