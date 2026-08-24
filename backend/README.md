# Backend — FastAPI + LangGraph Engine

Python 3.12 + [uv](https://docs.astral.sh/uv/). Xem [01-architect](../design-docs/01-architect.md),
[06-agent-api-contract](../design-docs/agents/06-agent-api-contract.md),
[07-deployment](../design-docs/07-deployment.md).

## Chạy local (không Docker)

```bash
cd backend
uv sync --extra dev
cp ../.env.example ../.env.local   # điền DATABASE_URL, AWS creds nếu cần
uv run python run.py               # Windows: ép SelectorEventLoop cho psycopg async
```

> Trên Windows phải chạy qua `run.py`. Nếu chạy thẳng `uvicorn app.main:app
> --reload` thì LangGraph checkpointer (psycopg async) bị skip do
> `ProactorEventLoop` — xem log `Graph runtime startup skipped`. Linux/macOS
> chạy lệnh nào cũng được.

- `GET /health` → liveness (luôn 200)
- `GET /ready` → readiness (Postgres + Bedrock); 503 nếu DB down
- `GET /api/v1/ping` → sanity cho FE codegen
- `GET /docs` → Swagger (tắt khi `APP_ENV=production`)

## Test

```bash
uv run pytest
```

## Embed case studies (M0.2)

Sau khi migrate + seed (`schemas/`), nạp vector cho RAG chunks:

```bash
uv run python scripts/embed_case_studies.py        # chỉ chunk chưa embed
uv run python scripts/embed_case_studies.py --force # re-embed tất cả
```

## Export OpenAPI (cho FE codegen)

```bash
uv run python -c "from app.main import app; import json; print(json.dumps(app.openapi()))" > openapi.json
```

## Cấu trúc (M0)

```
app/
├── main.py            # FastAPI app + lifespan (PostgresSaver.setup) + /health /ready
├── core/
│   ├── config.py      # pydantic-settings (env)
│   ├── database.py    # async engine + session + ping_db
│   └── bedrock.py     # ping_bedrock (readiness)
└── api/v1/
    ├── router.py      # aggregate /api/v1 (endpoints thêm dần từ M1)
    └── endpoints/     # workflows / approvals / agents / dashboard (M1+)
scripts/embed_case_studies.py
tests/test_health.py
```
