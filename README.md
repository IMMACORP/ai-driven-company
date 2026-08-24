# ai-driven-company — AI Revenue Squad

Engine **FastAPI + LangGraph** (backend) + **Next.js 15 / React 19** (frontend), dùng
**PostgreSQL 16 + pgvector** cho graph state, RAG case studies và lead pools. LLM routing qua
**AWS Bedrock** (Claude 4.x + Titan embed).

- Backend: `backend/` — Python 3.12, quản lý bằng [uv](https://docs.astral.sh/uv/). Xem [backend/README.md](backend/README.md).
- Frontend: `frontend/` — Next.js (App Router), TailwindCSS 4.
- Database: `schemas/migrations/` + `schemas/seeders/`. Xem [schemas/README.md](schemas/README.md).

---

## Yêu cầu môi trường

| Thành phần | Version | Ghi chú |
| --- | --- | --- |
| Docker + Docker Compose | mới | Bắt buộc cho Postgres (image `pgvector/pgvector:pg16`) |
| Python | **3.12+** | `uv` tự fetch đúng version nếu host chưa có |
| uv | mới nhất | `pip install uv` |
| Node.js | **20+** (LTS) | cho frontend Next.js 15 |
| PostgreSQL client (`psql`) | tùy chọn | có thể migrate qua `docker exec` thay vì cài host |

---

## Cấu hình env

```bash
cp .env.example .env.local
```

Mặc định trong `.env.example` dùng port Docker **5433 / 8001 / 3001** (tránh trùng Postgres 5432, API 8000, Next 3000).
Chạy native chỉ Postgres trong Docker: giữ `DATABASE_URL` port **5433**; backend/frontend host vẫn có thể **8000 / 3000**.
Để bật LLM/embed thật cần điền `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` (Bedrock); để trống
thì backend vẫn chạy, chỉ readiness `bedrock:false`.

**Gửi mail outbound thật (Demo approve → SMTP):** trong `.env.local` đặt:

```env
TITAN_EMAIL=your-mailbox@yourdomain.com
TITAN_PASSWORD=your-app-password
SENDER_NAME=山田 太郎 (Taro Yamada)
OUTBOUND_FROM_EMAIL=your-mailbox@yourdomain.com
DEMO_CONTACT_EMAIL=your-inbox@example.com
```

Không đặt `SMTP_ALLOW_MOCK=true` (mặc định `false`) — backend sẽ gửi qua Titan SMTP thật.
`DEMO_CONTACT_EMAIL` đặt trong `.env.local` ở **repo root**; chỉ cần **restart backend** (FE lấy qua `GET /config/public`).
Chỉ bật `SMTP_ALLOW_MOCK=true` khi dev không có mailbox.

> ⚠️ `docker compose env_file` **không** strip inline comment sau `=`. Giữ comment ở dòng riêng,
> không viết `KEY=value # comment`.

---

## Cách 1 — Docker Compose (toàn bộ stack)

Build và chạy cả 3 service (postgres + backend + frontend):

```bash
docker compose up --build
```

- Backend: http://localhost:8001 (`/docs` Swagger, `/health`, `/ready`)
- Frontend: http://localhost:3001
- Postgres (host): `localhost:5433`

Sau khi container `postgres` healthy, nạp schema + seed (chạy 1 lần):

```bash
for f in schemas/migrations/*.sql; do
  docker exec -i ai-driven-company-postgres-1 psql -U postgres -d ai_revenue -v ON_ERROR_STOP=1 < "$f"
done
for f in schemas/seeders/00*.sql; do
  docker exec -i ai-driven-company-postgres-1 psql -U postgres -d ai_revenue -v ON_ERROR_STOP=1 < "$f"
done
```

> 💡 **Sau proxy chặn TLS tới pypi.org:** lệnh `docker compose up --build` có thể fail khi build image
> backend (`pip install uv` báo `SSL: UNSAFE_LEGACY_RENEGOTIATION_DISABLED`). Khi đó dùng **Cách 2**:
> chỉ chạy Postgres trong Docker, backend/frontend chạy native trên host.

### Nginx + domain (production)

Lỗi API khi gắn domain thường do FE vẫn gọi `http://localhost:8001` hoặc thiếu CORS.

**1. `.env.local` trên server** (thay domain thật):

```env
APP_ENV=production
CORS_ORIGINS=https://your-domain.example.com
PUBLIC_BASE_URL=https://your-domain.example.com
NEXT_PUBLIC_API_URL=/api/v1
NEXT_PUBLIC_SSE_URL=/events/stream
```

**2. Nginx** — mẫu `deploy/nginx.conf.example` (proxy `/` → `:3001`, `/api/v1` + `/events/stream` → `:8001`).

**3. Rebuild frontend** (Next đọc `NEXT_PUBLIC_*` lúc start):

```bash
docker compose up -d --build
```

**4. Kiểm tra:** mở DevTools → Network — request API phải là `https://your-domain.example.com/api/v1/...`, không phải `localhost`.

---

## Cách 2 — Native (Postgres trong Docker, backend/frontend trên host)

Đây là recipe đã verify trên Windows và an toàn khi mạng có proxy TLS-intercepting.

### 1. Postgres trong Docker

```bash
docker compose up -d postgres
```

### 2. Nạp schema + seed

```bash
for f in schemas/migrations/*.sql; do
  docker exec -i ai-driven-company-postgres-1 psql -U postgres -d ai_revenue -v ON_ERROR_STOP=1 < "$f"
done
for f in schemas/seeders/00*.sql; do
  docker exec -i ai-driven-company-postgres-1 psql -U postgres -d ai_revenue -v ON_ERROR_STOP=1 < "$f"
done
```

(Nếu có `psql` trên host, có thể thay bằng `psql "$DATABASE_URL" -f <file>` — xem [schemas/README.md](schemas/README.md).)

### 3. Backend

```bash
pip install uv                 # nếu host chưa có uv
cd backend
uv sync --extra dev            # uv tự fetch Python 3.12 nếu cần
uv run python run.py           # KHÔNG chạy thẳng `uvicorn` trên Windows — xem ghi chú
```

> **Windows:** phải chạy qua `run.py` (ép `SelectorEventLoop`). Chạy thẳng `uvicorn app.main:app --reload`
> sẽ làm LangGraph checkpointer (psycopg async) bị skip do `ProactorEventLoop` (log `Graph runtime startup skipped`).
> Linux/macOS chạy lệnh nào cũng được:
>
> ```bash
> uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
> ```

### 4. (Tùy chọn) Embed case studies cho RAG

Sau khi migrate + seed, cần AWS Bedrock creds:

```bash
cd backend
uv run python scripts/embed_case_studies.py          # chỉ chunk chưa embed
uv run python scripts/embed_case_studies.py --force  # re-embed tất cả
```

### 5. Frontend

```bash
cd frontend
npm install
npm run dev                    # http://localhost:3000
```

---

## Verify chạy đúng

| Endpoint | Kỳ vọng |
| --- | --- |
| `GET http://localhost:8000/health` | `200` (liveness, luôn ok) |
| `GET http://localhost:8000/ready` | `database:true, bedrock:<true nếu có AWS creds>` |
| `GET http://localhost:8000/api/v1/ping` | `pong` |
| `GET http://localhost:8000/docs` | Swagger (tắt khi `APP_ENV=production`) |
| `http://localhost:3000` | UI frontend `200` |

---

## Build production

```bash
# Backend image
docker build -f backend/Dockerfile -t ai-revenue-backend .

# Frontend
cd frontend && npm run build && npm run start
```

---

## Lệnh hữu ích

```bash
# Backend test
cd backend && uv run pytest

# Lint
cd backend && uv run ruff check .
cd frontend && npm run lint

# Export OpenAPI rồi sinh type cho FE
cd backend && uv run python -c "from app.main import app; import json; print(json.dumps(app.openapi()))" > openapi.json
cd frontend && npm run generate:api
```
