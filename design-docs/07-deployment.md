# 07 — Deployment & CI/CD

Tài liệu mô tả **triển khai local → staging → production** cho AI Revenue Squad: Docker Compose, biến môi trường, AWS (Fargate + RDS + Bedrock), Vercel Frontend, migrations, cron jobs và pipeline CI/CD.

Bám [01-architect.md](./01-architect.md), [06-agent-api-contract.md](./agents/06-agent-api-contract.md), [schemas/README.md](../schemas/README.md).

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | ---------------- |
| Chạy local thế nào? | Docker Compose + `.env.local` |
| Production topology? | Vercel + ECS Fargate + RDS pgvector |
| ENV bắt buộc? | Bảng *Environment variables* |
| Migrate DB khi deploy? | Job `db-migrate` trong CI |
| Cron Senses scan? | EventBridge → `/internal/jobs/*` |

---

## Topology theo môi trường

```mermaid
flowchart TB
    subgraph Local [Local — docker-compose]
        FE_L[Next.js :3000]
        BE_L[FastAPI :8000]
        PG_L[(Postgres pgvector :5432)]
        MCP_L[MCP stdio child processes]
        FE_L --> BE_L
        BE_L --> PG_L
        BE_L --> MCP_L
    end

    subgraph Prod [Production]
        FE_P[Vercel — Dashboard]
        BE_P[ECS Fargate — backend]
        RDS[(RDS PostgreSQL 16 + pgvector)]
        BR[AWS Bedrock]
        SM[Secrets Manager]
        EB[EventBridge Cron]
        FE_P -->|HTTPS API + SSE| BE_P
        BE_P --> RDS
        BE_P --> BR
        BE_P --> SM
        EB -->|POST internal jobs| BE_P
    end
```

| Thành phần | Local | Staging | Production |
| ---------- | ----- | ------- | ---------- |
| Frontend | `localhost:3000` | Vercel Preview | Vercel Production |
| Backend | Docker `backend` | ECS Fargate (1 task) | ECS Fargate (2+ tasks) |
| Database | `pgvector/pgvector:pg16` | RDS `db.t4g.small` | RDS `db.t4g.medium`+ |
| MCP | stdio spawn từ backend | Cùng task Fargate | Cùng task (P1) |
| Bedrock | AWS creds dev profile | Staging account | Prod account |
| Secrets | `.env` file | Secrets Manager | Secrets Manager |

**Ngân sách tham chiếu:** < 100 man/năm ([00-Overview.md](./00-Overview.md)) — ưu tiên RDS single-AZ nhỏ, Fargate 0.5 vCPU / 1GB, Vercel Hobby/Pro.

---

## Docker Compose (local)

File gợi ý: `docker-compose.yml` (repo root).

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg16
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: postgres
      POSTGRES_DB: ai_revenue
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres"]
      interval: 5s
      timeout: 5s
      retries: 5

  backend:
    build:
      context: .
      dockerfile: backend/Dockerfile
    ports:
      - "8000:8000"
    env_file:
      - .env.local
    environment:
      DATABASE_URL: postgresql+asyncpg://postgres:postgres@postgres:5432/ai_revenue
      APP_ENV: local
      CORS_ORIGINS: http://localhost:3000
    volumes:
      - ./backend:/app/backend
      - ./mcp-servers:/app/mcp-servers
      - ./schemas:/app/schemas
    depends_on:
      postgres:
        condition: service_healthy
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile.dev
    ports:
      - "3000:3000"
    environment:
      NEXT_PUBLIC_API_URL: http://localhost:8000/api/v1
      NEXT_PUBLIC_SSE_URL: http://localhost:8000/events/stream
    volumes:
      - ./frontend:/app
      - /app/node_modules
    depends_on:
      - backend

volumes:
  pgdata:
```

### Khởi động lần đầu

```bash
cp .env.example .env.local
docker compose up -d postgres
# Migrate + seed
for f in schemas/migrations/*.sql; do
  docker compose exec -T postgres psql -U postgres -d ai_revenue < "$f"
done
for f in schemas/seeders/00*.sql; do
  docker compose exec -T postgres psql -U postgres -d ai_revenue < "$f"
done
docker compose up backend frontend
```

Backend startup: gọi `PostgresSaver.setup()` (LangGraph checkpoints) + optional `scripts/embed_case_studies.py`.

---

## Environment variables

### `.env.example` (commit vào repo — không secret)

```bash
# ── App ──
APP_ENV=local                    # local | staging | production
LOG_LEVEL=INFO
CORS_ORIGINS=http://localhost:3000

# ── Database ──
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/ai_revenue

# ── AWS Bedrock (Claude 4.x routing — xem 10-tooling-and-cost.md) ──
AWS_REGION=ap-northeast-1
AWS_ACCESS_KEY_ID=                 # local dev only; prod uses IAM role
AWS_SECRET_ACCESS_KEY=
# Routing theo agent: Haiku (Senses/Critic/SDR-classify), Sonnet (Profiler/SDR/Pitch/Keigo-QA), Opus (Keigo/Planner)
BEDROCK_MODEL_OPUS=anthropic.claude-opus-4-8
BEDROCK_MODEL_SONNET=anthropic.claude-sonnet-4-6
BEDROCK_MODEL_HAIKU=anthropic.claude-haiku-4-5
BEDROCK_EMBED_MODEL_ID=amazon.titan-embed-text-v2:0   # hoặc cohere.embed-multilingual-v3 (JP)
BEDROCK_USE_BATCH=true              # Batch API (-50%) cho Senses scan / grounding / follow-up
BEDROCK_USE_PROMPT_CACHE=true       # cache catalog + few-shot tĩnh (~90% rẻ phần cache)

# ── Sample Co outbound (Titan Email: SMTP gửi + IMAP nhận) ──
SENDER_LEGAL_NAME=サンプル合同会社
SENDER_NAME=
OUTBOUND_FROM_EMAIL=
TITAN_EMAIL=                        # mailbox đầy đủ (login)
TITAN_PASSWORD=                     # Secrets Manager — app password nếu 2FA
SMTP_HOST=smtp.titan.email
SMTP_PORT=465                       # 465 SSL hoặc 587 STARTTLS
IMAP_HOST=imap.titan.email
IMAP_PORT=993                       # IMAP SSL (KHÔNG dùng POP3)

# ── MCP / Lead sources ──
# P1 nguồn MIỄN PHÍ (houjin.info + Excel) — xem 11-lead-sources.md; PRONI/Saleshub hoãn (P2+)
HOUJIN_INFO_BASE=https://www.houjin.info/search/
HOUJIN_RATE_LIMIT_RPM=20
HOUJIN_PREF_PRIORITY=愛知県,東京都,岐阜県   # quét hết rồi mở rộng
EXCEL_LEADS_PATH=                  # local path hoặc s3://... cho load_excel_leads
SEARCH_API_KEY=                    # homepage discovery — Google CSE (gBizINFO trước, search fallback + cache); KHÔNG Bing
GOOGLE_CSE_ID=                     # Programmable Search Engine ID
GBIZINFO_API_TOKEN=               # free
PRONI_API_KEY=                    # P2+
SALESHUB_API_KEY=                 # P2+
MCP_JAPAN_CORP_COMMAND=uv run /app/mcp-servers/japan-corp-api/server.py
MCP_SCRAPER_COMMAND=uv run /app/mcp-servers/scraper/server.py
SCRAPER_RATE_LIMIT_RPM=30

# ── Internal jobs ──
INTERNAL_JOB_KEY=                  # X-Internal-Job-Key header
SENSES_SCAN_CRON=*/15 * * * *      # every 15 min (doc reference)
INBOUND_POLL_CRON=*/2 * * * *      # IMAP poll Titan mỗi 2 phút (reply/bounce)
PLANNER_PDCA_CRON=0 0 1 */3 *      # PDCA review mỗi 3 tháng (quý) — adjust strategy

# ── HITL / Webhooks ──
SLACK_WEBHOOK_URL=
# Titan KHÔNG có inbound webhook → dùng IMAP poller (SMTP_/IMAP_ ở trên); không cần WEBHOOK_INBOUND_EMAIL_SECRET
# GOOGLE_WORKSPACE_CREDENTIALS_JSON=  # chỉ nếu fallback Google Workspace thay Titan

# ── Calendar / booking (09-engagement-engine) ──
GOOGLE_CALENDAR_CREDENTIALS=        # SDR đặt lịch meeting — path or SM ref

# ── Deliverability / compliance (09-security-compliance) ──
# SPF / DKIM / DMARC cấu hình ở DNS của domain gửi (không phải ENV)
OUTBOUND_DAILY_CAP=                 # trần mail/ngày/domain (deliverability)
SEND_BATCH_LIMIT=50                 # trần mail/1 lần chạy (Planner safety_gate.max_send_per_run)
SENDER_LEGAL_FOOTER=               # footer 特電法 (tên/địa chỉ/opt-out) chèn cuối mail

# ── Observability / cost (08-observability) ──
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=
LEAD_COST_CAP_JPY=                 # trần chi phí / lead — cost circuit breaker
DAILY_BUDGET_JPY=                  # trần ngân sách / ngày
ANNUAL_BUDGET_MAN=100              # ngân sách năm (man) — tham chiếu 00-Overview

# ── Autonomy / Critic Gate (08-trust-and-autonomy) ──
AUTONOMY_TAU_AUTO=                 # ngưỡng confidence auto-send (τ_auto)
AUTONOMY_TRUST_MIN_SAMPLES=        # số mẫu tối thiểu trước khi nới tự chủ
AUTONOMY_AUDIT_SAMPLE_PCT=         # % auto-send lấy mẫu audit ngược

# ── Frontend (Next.js) ──
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_SSE_URL=http://localhost:8000/events/stream
```

### Phân loại theo môi trường

| Biến | Local | Staging/Prod |
| ---- | ----- | ------------ |
| `DATABASE_URL` | Compose postgres | RDS connection string (SSL) |
| AWS creds | `.env` / profile | **IAM Task Role** (Fargate) |
| API keys PRONI/Saleshub | `.env.local` | Secrets Manager → inject ECS |
| `INTERNAL_JOB_KEY` | dev static | random 32+ bytes in SM |
| `CORS_ORIGINS` | localhost | `https://app.sample.example.com` |

**Không commit:** `.env.local`, `.env.production`, service account JSON.

---

## Backend Dockerfile (production)

File: `backend/Dockerfile`

```dockerfile
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml backend/uv.lock* ./
RUN pip install uv && uv sync --frozen --no-dev

COPY backend/app ./app
COPY mcp-servers ./mcp-servers
COPY schemas ./schemas

ENV PYTHONPATH=/app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
```

**Lưu ý LangGraph:** `--workers 1` trên Fargate task — graph state in-process; scale **horizontal** bằng nhiều task + sticky session **không** cần (state trong Postgres).

**Crawl4AI:** image cần Chromium deps — Phase 1 có thể dùng slim + `playwright install` layer riêng trong `mcp-servers/scraper/Dockerfile` nếu tách sidecar.

---

## Frontend (Vercel)

| Setting | Value |
| ------- | ----- |
| Framework | Next.js 15 |
| Root directory | `frontend/` |
| Build | `npm run build` |
| Env | `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SSE_URL` |

**SSE qua Vercel:** Browser connect trực tiếp tới **API domain** (Fargate/ALB), không qua Vercel proxy — cấu hình CORS trên backend.

**Preview deploy:** `NEXT_PUBLIC_API_URL` → staging API URL.

---

## AWS Production (recommended P1)

```mermaid
flowchart LR
    User[User Browser]
    Vercel[Vercel CDN]
    ALB[ALB HTTPS]
    ECS[ECS Fargate Service]
    RDS[(RDS Postgres 16)]
    Bedrock[Bedrock ap-northeast-1]
    SM[Secrets Manager]
    EB[EventBridge]

    User --> Vercel
    User --> ALB
    Vercel --> ALB
    ALB --> ECS
    ECS --> RDS
    ECS --> Bedrock
    ECS --> SM
    EB --> ALB
```

### RDS PostgreSQL

| Thuộc tính | Gợi ý |
| ---------- | ----- |
| Engine | PostgreSQL **16** |
| Extension | `vector`, `pg_trgm` — chạy [001_extensions.sql](../schemas/migrations/001_extensions.sql) sau create |
| Instance | `db.t4g.small` (P1) → scale khi > 50 workflow/ngày |
| Storage | 20 GB gp3, autoscale |
| Backup | 7 ngày |
| Multi-AZ | Tắt P1; bật production critical |

Connection string:

```text
postgresql+asyncpg://USER:PASS@HOST:5432/ai_revenue?ssl=require
```

### ECS Fargate

| Setting | P1 MVP |
| ------- | ------ |
| CPU / Memory | 512 CPU / 1024 MB |
| Desired count | 1 |
| Health check | `GET /health` |
| Log | CloudWatch Logs `/ecs/ai-revenue-backend` |
| Task role | `bedrock:InvokeModel`, `secretsmanager:GetSecretValue` |

Secrets inject qua ECS task definition `secrets` block → env vars.

### ALB & DNS

| Record | Target |
| ------ | ------ |
| `api.sample.example.com` (hoặc internal) | ALB → Fargate |
| HTTPS | ACM certificate |

### Bedrock

- Region: **`ap-northeast-1`** (Tokyo — latency JP)
- Models: Claude 4.x routing (Haiku 4.5 / Sonnet 4.6 / Opus 4.8) + Titan Embed v2 — chú ý 4.x **bỏ `temperature`**, dùng `effort` ([10-tooling-and-cost.md](./10-tooling-and-cost.md))
- IAM policy tối thiểu: `bedrock:InvokeModel` trên model ARNs cụ thể

---

## Database migrate trên deploy

### Chiến lược

1. **Migrations SQL** (`schemas/migrations/`) — idempotent where possible (`IF NOT EXISTS`)
2. **LangGraph checkpoints** — `AsyncPostgresSaver.setup()` mỗi deploy backend
3. **Seeders** — chỉ staging/manual; production: seed lần đầu + embed job
4. **Embed job** — sau seed chunks, chạy `scripts/embed_case_studies.py`

### CI job `db-migrate`

```yaml
# .github/workflows/deploy-backend.yml (rút gọn)
jobs:
  migrate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run migrations
        env:
          DATABASE_URL: ${{ secrets.STAGING_DATABASE_URL }}
        run: |
          for f in schemas/migrations/*.sql; do
            psql "$DATABASE_URL" -f "$f"
          done
```

**Production:** migrate trước `ecs deploy`; rollback = restore RDS snapshot (không auto-down migration).

---

## CI/CD (GitHub Actions)

```text
.github/workflows/
├── ci.yml                 # PR: lint, test, openapi export
├── deploy-frontend.yml    # push main → Vercel
└── deploy-backend.yml     # push main → ECR → ECS
```

### `ci.yml` — Pull Request

```yaml
name: CI
on:
  pull_request:
    branches: [main]

jobs:
  backend:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: pgvector/pgvector:pg16
        env:
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: ai_revenue
        ports: ["5432:5432"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install uv && cd backend && uv sync
      - run: |
          for f in schemas/migrations/*.sql; do
            PGPASSWORD=postgres psql -h localhost -U postgres -d ai_revenue -f "$f"
          done
      - run: cd backend && uv run pytest
      - run: cd backend && uv run python -c "from app.main import app; import json; print(json.dumps(app.openapi()))" > openapi.json
      - uses: actions/upload-artifact@v4
        with: { name: openapi, path: backend/openapi.json }

  frontend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: "20" }
      - run: cd frontend && npm ci && npm run lint && npm run build
```

### `deploy-backend.yml` — Main branch

1. Build & push image → **ECR**
2. Run `db-migrate` (production secrets)
3. Update ECS service → new task definition
4. Wait `services-stable`

### `deploy-frontend.yml`

- Vercel Git integration **hoặc** `vercel deploy --prod` với token
- Post-deploy: smoke `GET /` + `GET /api/v1/health` qua staging

---

## Scheduled jobs (cron)

Theo [05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) và [06-agent-api-contract.md](./agents/06-agent-api-contract.md).

| Job | Schedule | Endpoint | Phase |
| ----- | -------- | -------- | ----- |
| Senses scan | `*/15 * * * *` | `POST /internal/jobs/senses-scan` | P1 |
| Inbound poll (IMAP Titan) | `*/2 * * * *` | `POST /internal/jobs/inbound-poll` — bắt reply/bounce, resume (Titan không có webhook) | P2 |
| Wait-response poll | `0 9 * * *` (JST) | `POST /internal/jobs/wait-response-poll` | P2 |
| Follow-up dispatch | `0 * * * *` | `POST /internal/jobs/followup-dispatch` — quét `next_followup_at <= now`, resume sequence (09-engagement-engine) | P2 |
| KPI rollup | `0 0 * * *` | `POST /internal/jobs/kpi-rollup` | P1 |
| Embed win examples | `0 3 * * *` | `POST /internal/jobs/embed-win-examples` — win-RAG (10-learning-flywheel) | P2 |
| Learning rollup | `0 4 * * *` | `POST /internal/jobs/learning-rollup` — calibrate + bandit rollup (10-learning-flywheel) | P2 |
| **Planner PDCA review** | `0 0 1 */3 *` | `POST /planner/strategies/{id}/apply` sau review — **mỗi 3 tháng** adjust strategy (07-planner) | P2 |
| Cost rollup / alert | `0 5 * * *` | `POST /internal/jobs/cost-rollup` — budget rollup + alert (08-observability) | P1 |
| Embed missing chunks | `0 2 * * 0` | script / internal | P1 |

**Follow-up cadence:** `wait-response-poll` (daily) phát hiện reply; `followup-dispatch` (hourly) resume sequence theo `next_followup_at` — xem [09-engagement-engine.md](./agents/09-engagement-engine.md).

**AWS EventBridge:** HTTP target → ALB `/internal/jobs/senses-scan`, `/internal/jobs/inbound-poll` (IMAP, mỗi 2 phút)… với header `X-Internal-Job-Key`.

**Local:** `docker compose` profile `scheduler` + [Ofelia](https://github.com/mcuadros/ofelia) hoặc cron host gọi `curl`.

---

## MCP deployment modes

| Mode | Khi dùng | Ghi chú |
| ---- | -------- | ------- |
| **stdio child** (P1 default) | Backend spawn MCP qua `MCP_*_COMMAND` | Đơn giản, 1 Fargate task |
| **SSE sidecar** | Scale MCP độc lập | 2 containers / task hoặc service riêng |
| **Local dev** | stdio | [04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) |

Production P1: giữ **stdio** — giảm network hop, đủ cho startup workload.

---

## Health & readiness

| Endpoint | Mục đích | Public |
| -------- | -------- | ------ |
| `GET /health` | Liveness — process up | ✅ ALB |
| `GET /ready` | Postgres + Bedrock ping + MCP list | Internal |
| `GET /api/v1/tools/health` | Dashboard Integrations | Auth required |

ECS: liveness → `/health`; readiness → `/ready` (fail nếu DB down).

---

## Storage & files

| Loại | Local | Prod |
| ---- | ----- | ---- |
| Proposal `.pptx` | `./storage/proposals/` volume | S3 `s3://sample-ai-revenue/proposals/` |
| LangGraph state | Postgres | RDS |
| Logs | stdout | CloudWatch |

Env: `STORAGE_BACKEND=local|s3`, `S3_BUCKET=`, `AWS_REGION=`.

---

## Phase rollout deployment

| Phase | Deploy thêm | Tắt feature flag |
| ----- | ----------- | ---------------- |
| **P1** | Senses (**nguồn free: houjin.info + Excel + contact discovery + pre-filter**), Keigo, HITL mail, KPI cron, Critic Gate + compliance guard, observability cơ bản | Profiler real, outbound mail, proposal, **PRONI/Saleshub (hoãn)** |
| **P2** | Titan SMTP gửi + IMAP inbound poller, full graph, follow-up dispatch + SDR conversation, learning flywheel (win-RAG/bandit/calibrate) | — |

Backend config: `GRAPH_PHASE=1|2|3` hoặc feature flags trong `config.py` ([05 § Phase flags](./agents/05-agent-graph-flow.md)).

---

## Rollback

| Thành phần | Cách rollback |
| ---------- | ------------- |
| Backend | ECS → previous task definition revision |
| Frontend | Vercel → previous deployment |
| Database | RDS snapshot restore (break-glass); tránh down-migration |
| Secrets | Secrets Manager version staging label |

---

## Security checklist (deploy)

- [ ] RDS không public; chỉ ECS security group
- [ ] `INTERNAL_JOB_KEY` ≥ 32 bytes random
- [ ] IAM least privilege Bedrock + S3
- [ ] Secrets Manager — không ENV plaintext trên task definition console
- [ ] CORS chỉ domain Vercel production
- [ ] `/docs` OpenAPI tắt khi `APP_ENV=production`
- [ ] Webhook HMAC verify ([06 § Webhooks](./agents/06-agent-api-contract.md))
- [ ] Footer 特電法 + opt-out hoạt động trên mọi outbound ([09-security-compliance.md](./09-security-compliance.md))
- [ ] Idempotent send ledger (`send_log`) chống gửi trùng ([09-security-compliance.md](./09-security-compliance.md))

---

## Checklist triển khai

Xem [README.md § Checklist triển khai](./README.md#checklist-triển-khai) — **Deploy local**, **Staging**, **Production**.

---

## Tài liệu liên quan

- [README.md](./README.md) — Mục lục & checklist
- [01-architect.md](./01-architect.md) — Tech stack & folder structure
- [05-agent-graph-flow.md](./agents/05-agent-graph-flow.md) — Cron, internal jobs
- [06-agent-api-contract.md](./agents/06-agent-api-contract.md) — URLs, auth, webhooks
- [04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) — MCP env & health
- [08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md) — Critic Gate, tự chủ tiệm tiến, prompt eval
- [09-engagement-engine.md](./agents/09-engagement-engine.md) — Follow-up cadence, SDR conversation, meeting booking
- [10-learning-flywheel.md](./agents/10-learning-flywheel.md) — win-RAG, bandit, calibrate, memory
- [08-observability.md](./08-observability.md) — Tracing, cost circuit breaker, metrics
- [09-security-compliance.md](./09-security-compliance.md) — 特電法/APPI, suppression, deliverability, idempotent send
- [schemas/README.md](../schemas/README.md) — Migrations & pgvector
- [data/07-database-schema.md](./data/07-database-schema.md) — ERD & thiết kế bảng
