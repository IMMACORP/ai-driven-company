# 04 — Agent Tools & MCP Contract

Tài liệu định nghĩa **schema Tool, hợp đồng MCP Server, luồng gọi từ LangGraph** cho AI Revenue Squad. Bám [01-architect.md](../01-architect.md) (2 MCP server), [02-agent-responsibility.md](./02-agent-responsibility.md) (Agent ↔ Tool map) và [03-agent-prompts.md](./03-agent-prompts.md) (raw payload → prompt).

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | ---------------- |
| Agent nào được gọi Tool nào? | Ma trận *Agent ↔ MCP Tool* |
| Input/output chuẩn của từng Tool? | JSON Schema + ví dụ |
| MCP Server chạy ở đâu, kết nối thế nào? | Kiến trúc — Docker: [07-deployment.md](../07-deployment.md) |
| Lỗi / rate limit xử lý ra sao? | Retry, fallback, observability |

**Nguyên tắc:** LangGraph node **không** gọi trực tiếp HTTP bên ngoài — mọi tích hợp đi qua MCP hoặc Internal Tool Registry trong `backend/app/tools/`.

---

## Kiến trúc tổng quan

```mermaid
flowchart TB
    subgraph LangGraph [backend/app/graph]
        S[senses.py]
        P[profiler.py]
        K[copywriter.py]
        A[architect.py]
    end

    subgraph ToolRegistry [backend/app/tools]
        TR[MCP Client + Internal Tools]
    end

    subgraph MCP [mcp-servers/]
        JC[japan-corp-api]
        SC[scraper / Crawl4AI]
    end

    subgraph External [Nguồn ngoài]
        PRONI[PRONI Aimitsu]
        SH[Saleshub]
        WEB[Corporate Websites]
        REG[法人番号 / gBizINFO]
        INDEED[Indeed Japan]
    end

    subgraph Internal [In-process]
        RAG[(pgvector RAG)]
        MAIL[Titan Email SMTP/IMAP]
        PPTX[Markdown → PPTX]
    end

    S --> TR
    P --> TR
    K --> TR
    A --> TR

    TR -->|stdio / SSE| JC
    TR -->|stdio / SSE| SC
    TR --> RAG
    TR --> MAIL
    TR --> PPTX

    JC --> PRONI
    JC --> SH
    JC --> REG
    JC --> INDEED
    SC --> WEB
    SC --> PRONI
    SC --> SH
```

### Phân lớp Tool

| Loại | Vị trí | Ví dụ |
| ---- | ------ | ----- |
| **MCP Tool** | `mcp-servers/*` — process độc lập | `scan_proni_listings`, `crawl_corporate_site` |
| **Internal Tool** | `backend/app/tools/internal/` | `rag_search_case_studies`, `render_proposal_pptx` |
| **Execution Tool** | `backend/app/tools/execution/` | `send_outbound_email` (post-HITL) |

Keigo Copywriter **chỉ** dùng Internal RAG; không gọi scraper trực tiếp.

---

## Lộ trình triển khai Tool

| Phase | MCP / Tool bắt buộc | Ghi chú |
| ----- | -------------------- | ------- |
| **1 — MVP** | **Nguồn free:** `search_houjin_directory`, `load_excel_leads`, `find_company_homepage`, `crawl_corporate_site`, `lookup_corporate_registry`; `dedupe_leads` | houjin.info + Excel ưu tiên ([11-lead-sources](./11-lead-sources.md)); PRONI/Saleshub **hoãn** |
| **2** | `rag_search_case_studies`, `send_outbound_email` | Profiler đầy đủ; Outbound sau HITL |
| **2+** | `render_proposal_pptx`; `scan_proni_listings`, `scan_saleshub_listings` (sàn trả phí) | Pitch Architect; mở rộng nguồn trả phí |

---

## MCP Server 1: `mcp-servers/japan-corp-api`

**Mục đích:** Nguồn lead B2B Nhật (sàn matching) + enrichment registry / tín hiệu tuyển dụng.

**Transport:** MCP stdio (local/docker) hoặc SSE (`MCP_JAPAN_CORP_URL`).  
**Auth ENV:**

```env
HOUJIN_INFO_BASE=https://www.houjin.info/search/   # nguồn free P1
HOUJIN_RATE_LIMIT_RPM=20
SEARCH_API_KEY=             # homepage discovery (Google CSE / Bing) — optional
PRONI_API_KEY=              # hoãn (P2+) — hoặc PRONI_SESSION_COOKIE nếu scraper-auth
SALESHUB_API_KEY=           # hoãn (P2+)
GBIZINFO_API_TOKEN=         # 法人番号公表サイト / gBizINFO (free)
INDEED_PUBLISHER_ID=        # optional
```

### Tool catalog

| Tool name | Agent | Mô tả |
| --------- | ----- | ----- |
| `search_houjin_directory` | Senses | **P1 free** — search houjin.info theo `kind`/`pref_name`/`city_name`; trả tên+địa chỉ+法人番号+`directory_url` ([11-lead-sources](./11-lead-sources.md)) |
| `lookup_corporate_registry` | Profiler, Senses | gBizINFO — vốn, năm lập, ngành, website (free) |
| `find_company_homepage` | Senses | Tìm homepage từ tên+địa chỉ (search API) → `homepage_url` + confidence ([11](./11-lead-sources.md)) |
| `scan_proni_listings` | Senses | *(P2+)* Quét tin mới PRONI Aimitsu theo keyword / ngành |
| `scan_saleshub_listings` | Senses | *(P2+)* Quét Saleshub B2B matching |
| `get_listing_detail` | Senses, Profiler | Chi tiết 1 post (company, body, budget, deadline) |
| `lookup_corporate_registry` | Profiler | Tra cứu 法人番号, ngành, vốn, năm thành lập |
| `search_indeed_signals` | Profiler | Tín hiệu tuyển DX/IT (proxy nhu cầu ẩn) |
| `dedupe_leads` | Senses | So khớp `raw_lead_id` / `company_name` với Postgres |

---

### Tool: `scan_proni_listings`

**Input schema:**

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "required": ["keywords", "since"],
  "properties": {
    "keywords": {
      "type": "array",
      "items": { "type": "string" },
      "description": "Từ [03-agent-prompts hot_keywords_cs*]"
    },
    "industries": {
      "type": "array",
      "items": { "enum": ["manufacturing", "logistics", "retail", "si_partner", "any"] }
    },
    "since": { "type": "string", "format": "date-time" },
    "limit": { "type": "integer", "default": 50, "maximum": 100 }
  }
}
```

**Output schema:**

```json
{
  "type": "object",
  "properties": {
    "platform": { "const": "proni" },
    "scanned_at": { "type": "string", "format": "date-time" },
    "listings": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["raw_lead_id", "company_name", "body", "posted_at"],
        "properties": {
          "raw_lead_id": { "type": "string" },
          "company_name": { "type": "string" },
          "body": { "type": "string" },
          "posted_at": { "type": "string", "format": "date-time" },
          "url": { "type": "string", "format": "uri" },
          "budget_hint": { "type": "string", "nullable": true },
          "deadline_hint": { "type": "string", "nullable": true },
          "industry_tag": { "type": "string", "nullable": true }
        }
      }
    },
    "meta": {
      "type": "object",
      "properties": {
        "total_fetched": { "type": "integer" },
        "api_mode": { "enum": ["official_api", "scraper_fallback"] }
      }
    }
  }
}
```

**Ví dụ response (rút gọn):**

```json
{
  "platform": "proni",
  "scanned_at": "2026-06-04T08:00:00+09:00",
  "listings": [
    {
      "raw_lead_id": "PR-2026-88421",
      "company_name": "株式会社小笠原製作所",
      "body": "FAXで受注した注文書を毎日50件程度、Excelに手入力...",
      "posted_at": "2026-06-02T09:15:00+09:00",
      "url": "https://proni.ai-mitsu.com/...",
      "budget_hint": "100万円前後",
      "deadline_hint": "来期まで",
      "industry_tag": "製造業"
    }
  ],
  "meta": { "total_fetched": 1, "api_mode": "official_api" }
}
```

**Downstream:** Mỗi listing → Senses LLM (`raw_scrape_payload` trong [03-agent-prompts](./03-agent-prompts.md)) → `discovery.*` trên State.

---

### Tool: `scan_saleshub_listings`

Cùng schema với `scan_proni_listings`, khác `platform: "saleshub"` và `raw_lead_id` prefix `SH-`.

**Fallback:** Nếu API lỗi → gọi `scraper.scrape_public_listing` với URL category đã cấu hình Dashboard.

---

### Tool: `get_listing_detail`

**Input:** `{ "platform": "proni"|"saleshub", "raw_lead_id": "string" }`  
**Output:** Full post + metadata (attachments text, contact role nếu public, không PII cá nhân).

Profiler dùng khi cần bổ sung context trước khi crawl website.

---

### Tool: `lookup_corporate_registry`

**Input:**

```json
{
  "company_name": "株式会社小笠原製作所",
  "corporate_number": "1234567890123",
  "prefecture": "大阪府"
}
```

Ít nhất một trong `company_name` hoặc `corporate_number`.

**Output:**

```json
{
  "found": true,
  "corporate_number": "1234567890123",
  "official_name": "株式会社小笠原製作所",
  "name_kana": "オガサワラセイサクショ",
  "address": "大阪府...",
  "incorporation_date": "1975-04-01",
  "capital_yen": 10000000,
  "employee_count_est": null,
  "industry_code": "3099",
  "industry_label": "その他の製造業",
  "website_url": "https://...",
  "source": "gbizinfo",
  "fetched_at": "2026-06-04T10:30:00+09:00"
}
```

**Map → State:** `profile.employee_count`, `profile.industry`, `profile.financial_signals`, flags `legacy` nếu website null hoặc scrape cũ.

**Entity resolution:** Cũng dùng để gán `corporate_number` (法人番号) làm **canonical key** chống double-contact — key này feed `check_suppression`, `dedupe_leads` và idempotency key của `send_outbound_email`. Xem [09-security-compliance.md](../09-security-compliance.md).

---

### Tool: `search_indeed_signals`

**Input:** `{ "company_name": "string", "keywords": ["DX", "ERP", "WMS"], "limit": 5 }`  
**Output:** `{ "jobs": [{ "title", "posted_at", "snippet", "url" }], "dx_hiring_score": 0-100 }`

Dùng làm tín hiệu phụ — **không** dùng làm pain point chính trong Keigo.

---

### Tool: `dedupe_leads`

**Input:** `{ "candidates": [{ "raw_lead_id", "company_name", "source_platform" }] }`  
**Output:** `{ "new_leads": [...], "duplicates": [{ "raw_lead_id", "existing_workflow_id" }] }`

Gọi **trước** khi Senses LLM xử lý batch — tiết kiệm token.

---

## MCP Server 2: `mcp-servers/scraper` (Crawl4AI)

**Mục đích:** Crawl website doanh nghiệp, listing công khai, trích xuất text có cấu trúc.

**Auth ENV:**

```env
CRAWL4AI_HEADLESS=true
CRAWL4AI_MAX_CONCURRENT=3
SCRAPER_USER_AGENT=SampleCo-RevenueBot/1.0 (+https://sample.example.com)
SCRAPER_RATE_LIMIT_RPM=30
```

### Tool catalog

| Tool name | Agent | Mô tả |
| --------- | ----- | ----- |
| `crawl_url` | Senses (fallback), Profiler | Single URL → markdown/text |
| `crawl_corporate_site` | Profiler | Multi-page: top, company, recruit, news |
| `extract_structured_profile` | Profiler | LLM-assisted extract từ crawl bundle |
| `scrape_public_listing` | Senses | Generic listing page khi API sàn lỗi |

---

### Tool: `crawl_url`

**Input:**

```json
{
  "url": "https://example.co.jp",
  "wait_for": "networkidle",
  "max_chars": 15000,
  "include_links": false
}
```

**Output:**

```json
{
  "url": "https://example.co.jp",
  "status_code": 200,
  "title": "株式会社...",
  "markdown": "# ...",
  "crawled_at": "2026-06-04T10:35:00+09:00",
  "error": null
}
```

---

### Tool: `crawl_corporate_site`

**Input:**

```json
{
  "base_url": "https://ogasawara-seisakusho.co.jp",
  "paths": ["/", "/company", "/about", "/recruit", "/news"],
  "max_pages": 5,
  "max_chars_total": 40000
}
```

**Output:**

```json
{
  "base_url": "https://...",
  "pages": [
    { "path": "/", "title": "...", "markdown": "...", "status_code": 200 }
  ],
  "aggregated_text": "...",
  "signals": {
    "found_year": "1975",
    "found_keywords": ["FAX", "Excel", "受注"],
    "tech_mentions": ["Excel", "オンプレミス"],
    "employee_hint": "45名"
  },
  "crawled_at": "ISO8601"
}
```

Profiler node: `crawl_corporate_site` → `lookup_corporate_registry` (parallel) → merge → Bedrock Profiler prompt.

---

### Tool: `extract_structured_profile`

**Input:** `{ "aggregated_text": "string", "discovery_json": { ... } }`  
**Output:** Pre-LLM struct gợi ý (optional fast path):

```json
{
  "tech_stack_candidates": ["Excel", "FAX"],
  "legacy_system_flags": ["fax_workflow", "excel_manual"],
  "industry_guess": "製造業",
  "confidence": 0.78
}
```

Profiler LLM vẫn validate và ghi `profile.*` cuối cùng.

---

### Tool: `scrape_public_listing`

**Input:** `{ "platform": "proni"|"saleshub"|"web", "listing_url": "uri", "selectors": { "optional": "css map from config" } }`  
**Output:** Cùng shape một phần tử trong `scan_*_listings.listings[]`.

---

## Internal Tools (`backend/app/tools/internal/`)

Không qua MCP — gọi trực tiếp từ Python, cùng interface `BaseTool` để LangGraph bind thống nhất.

### `load_excel_leads`

| | |
| --- | --- |
| **Agent** | Senses (nguồn free P1) |
| **Input** | `{ "file_path"\|"s3_uri": "...", "sheet": "...", "mapping": {...} }` |
| **Output** | Danh sách lead chuẩn hóa (`company_name`, `corporate_number?`, `address?`, `industry?`, `website?`, `email?`) → `dedupe_leads` → pipeline |
| **Backend** | Đọc Excel (openpyxl/pandas); lead thiếu `website/email` → chạy contact discovery ([11-lead-sources](./11-lead-sources.md)) |

### `rag_search_case_studies`

| | |
| --- | --- |
| **Agent** | Profiler, Keigo, Pitch Architect |
| **Input** | `{ "query": "string", "pain_keywords": ["FAX","WMS"], "top_k": 3 }` |
| **Output** | `{ "chunks": [{ "case_study_id": "CS-003", "title": "...", "text": "...", "score": 0.91 }] }` |
| **Backend** | pgvector trên `case_studies` table — seed từ [03-agent-prompts](./03-agent-prompts.md) |

### `render_proposal_pptx`

| | |
| --- | --- |
| **Agent** | Pitch Architect |
| **Input** | `{ "slide_outline_markdown": "...", "company_name": "...", "logo_url": "..." }` |
| **Output** | `{ "file_path": "/storage/proposals/{workflow_id}.pptx", "slide_count": 12 }` |

### `rag_search_win_examples`

| | |
| --- | --- |
| **Agent** | Keigo, SDR conversation |
| **Input** | `{ "segment": "manufacturing", "pain_keywords": ["FAX","受注"], "top_k": 3 }` |
| **Output** | `{ "examples": [{ "win_example_id": "WIN-014", "segment": "...", "subject": "...", "body": "...", "score": 0.93 }] }` |
| **Backend** | pgvector trên `win_examples` table — mail đã thắng cùng segment làm few-shot **động** cho Keigo, xem [10-learning-flywheel.md](./10-learning-flywheel.md) (win-RAG) |

### `check_suppression`

| | |
| --- | --- |
| **Agent** | Senses (ingest), Compliance guard (trước send) |
| **Input** | `{ "corporate_number": "1234567890123" }` |
| **Output** | `{ "suppressed": true, "reason": "opt_out"\|"bounce"\|"do_not_contact", "since": "ISO8601" }` |
| **Backend** | Tra `suppression_list` theo `corporate_number` — chạy ở **ingest** (Senses) và **trước send** (Outbound). Xem [09-security-compliance.md](../09-security-compliance.md) |

### `send_outbound_email` (Execution — SMTP Titan)

| | |
| --- | --- |
| **Agent** | Outbound Sender (post-HITL) |
| **Guard** | `approvals.mail_status == "approved"` + `compliance` clear |
| **Backend** | **SMTP** qua **Titan Email** (`smtp.titan.email:465`), không phải API/ESP — xem [10-tooling-and-cost.md](../10-tooling-and-cost.md) |
| **Input** | `{ "to": "...", "subject": "...", "body": "...", "workflow_id": "...", "in_reply_to": "msgid \| null" }` |
| **Headers** | Set `Message-ID` (lưu `execution.message_id`) · `In-Reply-To`/`References` (threading follow-up) · `List-Unsubscribe` + `List-Unsubscribe-Post` (特電法 → `/compliance/opt-out/{token}`) |
| **Output** | `{ "message_id": "...", "sent_at": "ISO8601" }` |
| **ENV** | `SMTP_HOST`, `SMTP_PORT`, `TITAN_EMAIL`, `TITAN_PASSWORD` (Secrets Manager), `OUTBOUND_FROM_EMAIL`, `SENDER_LEGAL_FOOTER` |
| **Idempotency** | SMTP **không tự dedup** → check `send_log` **trước** khi gửi; key = `corporate_number:campaign_id:sequence_step` — đã tồn tại `sent` là no-op trả `message_id` cũ. Xem [09-security-compliance.md](../09-security-compliance.md) |

### `poll_inbox` (Internal — IMAP Titan, thay inbound webhook)

| | |
| --- | --- |
| **Vai trò** | Bắt reply/bounce vì Titan **không có webhook** — chạy cron `/internal/jobs/inbound-poll` (mỗi ~2 phút) hoặc IMAP IDLE; **đơn luồng/mailbox** |
| **Backend** | **IMAP** (`imap.titan.email:993`); SEARCH UNSEEN từ watermark UID; **không POP3** |
| **Xử lý** | Phân loại `reply` / `bounce (DSN)` / `ooo_autoreply`; map `In-Reply-To`/`References` → `execution.message_id` → `workflow_id`; normalize payload (giống webhook cũ) → resume `wait_response`/`conversation_handler` ([06](./06-agent-api-contract.md), [09-engagement](./09-engagement-engine.md)) |
| **State** | Watermark UID hoặc move mail đã xử lý sang folder `Processed` (chống xử lý lại) |
| **Bounce** | Parse mail DSN (`multipart/report; report-type=delivery-status`) → `suppression_list` (`reason=bounced`). Không có FBL cho complaint |
| **ENV** | `IMAP_HOST`, `IMAP_PORT`, `TITAN_EMAIL`, `TITAN_PASSWORD` |

### `get_availability` + `book_meeting` (Execution)

| | |
| --- | --- |
| **Agent** | SDR conversation |
| **Input** | `get_availability`: `{ "duration_min": 30, "from": "ISO8601", "to": "ISO8601", "timezone": "Asia/Tokyo" }` · `book_meeting`: `{ "slot_start": "ISO8601", "duration_min": 30, "attendee_email": "...", "workflow_id": "..." }` |
| **Output** | `get_availability`: `{ "slots": [{ "start": "ISO8601", "end": "ISO8601" }] }` · `book_meeting`: `{ "event_id": "...", "meet_url": "...", "booked_at": "ISO8601" }` |
| **Backend** | Calendar (Google / Outlook) — đặt lịch họp cho SDR conversation, xem [09-engagement-engine.md](./09-engagement-engine.md) |
| **ENV** | `GOOGLE_CALENDAR_CREDENTIALS` |

---

## Ma trận Agent ↔ Tool

| Tool | Senses | Profiler | Keigo | Architect | Outbound |
| ---- | :----: | :------: | :---: | :-------: | :------: |
| `scan_proni_listings` | ✅ | — | — | — | — |
| `scan_saleshub_listings` | ✅ | — | — | — | — |
| `get_listing_detail` | ✅ | ✅ | — | — | — |
| `dedupe_leads` | ✅ | — | — | — | — |
| `scrape_public_listing` | ✅ | — | — | — | — |
| `crawl_url` | ⚠️ | ✅ | — | — | — |
| `crawl_corporate_site` | — | ✅ | — | — | — |
| `extract_structured_profile` | — | ✅ | — | — | — |
| `lookup_corporate_registry` | — | ✅ | — | — | — |
| `search_indeed_signals` | — | ✅ | — | — | — |
| `rag_search_case_studies` | — | ✅ | ✅ | ✅ | — |
| `rag_search_win_examples` | — | — | ✅ | — | — |
| `render_proposal_pptx` | — | — | — | ✅ | — |
| `check_suppression` | ✅ | — | — | — | ✅ |
| `send_outbound_email` | — | — | — | — | ✅ |
| `get_availability` | — | — | — | — | — |
| `book_meeting` | — | — | — | — | — |

⚠️ Senses chỉ dùng `crawl_url` khi API sàn fail (fallback).

**Agent mới (lớp engagement):**
- **SDR conversation** dùng `get_availability` / `book_meeting` (đặt lịch họp) và `rag_search_win_examples` (few-shot động) — xem [09-engagement-engine.md](./09-engagement-engine.md).
- **Compliance guard** dùng `check_suppression` ở ingest (Senses) và trước mỗi lần send (Outbound) — xem [09-security-compliance.md](../09-security-compliance.md).
- **Critic Gate** xem [08-trust-and-autonomy.md](./08-trust-and-autonomy.md) — chấm điểm trước HITL/send (không thêm tool ngoài).

---

## Luồng gọi Tool theo Node

### Senses Agent (`nodes/senses.py`)

```mermaid
sequenceDiagram
    participant Cron as Scheduler / Cron
    participant S as senses.py
    participant JC as japan-corp-api
    participant SC as scraper
    participant LLM as Bedrock
    participant DB as PostgreSQL

    Cron->>S: trigger scan
    S->>JC: scan_proni_listings(keywords, since)
    S->>JC: scan_saleshub_listings(keywords, since)
    alt API error
        S->>SC: scrape_public_listing(fallback URLs)
    end
    S->>JC: dedupe_leads(candidates)
    loop each new_lead
        S->>LLM: structure raw → discovery JSON
        S->>DB: persist workflow + checkpoint
    end
```

**Pseudocode:**

```python
async def senses_node(state, tools):
    keywords = config.load_hot_keywords()  # từ 03-agent-prompts YAML
    since = state.get("last_scan_at") or default_since_24h()

    proni = await tools.call("scan_proni_listings", keywords=keywords, since=since)
    saleshub = await tools.call("scan_saleshub_listings", keywords=keywords, since=since)
    candidates = proni["listings"] + saleshub["listings"]

    deduped = await tools.call("dedupe_leads", candidates=candidates)
    discoveries = []
    for raw in deduped["new_leads"]:
        llm_out = await llm_structure_lead(raw)  # prompt 03
        if llm_out["discovery"]["lead_temperature"] in ("warm", "hot"):
            discoveries.append(llm_out)
    return {"discoveries": discoveries, "last_scan_at": now()}
```

---

### Profiler Agent (`nodes/profiler.py`)

```mermaid
sequenceDiagram
    participant P as profiler.py
    participant JC as japan-corp-api
    participant SC as scraper
    participant RAG as rag_search
    participant LLM as Bedrock

    P->>JC: get_listing_detail(discovery)
    par Enrichment
        P->>SC: crawl_corporate_site(website_url)
        P->>JC: lookup_corporate_registry(company_name)
        P->>JC: search_indeed_signals(company_name)
    end
    P->>SC: extract_structured_profile(aggregated)
    P->>RAG: rag_search_case_studies(pain_keywords)
    P->>LLM: profile prompt + tool outputs
    P-->>P: write profile.* + recommended_case_study_id
```

**Timeout budget:** 90s / workflow — crawl song song, cap 5 pages.

---

## LangGraph Tool Binding

```python
# backend/app/tools/registry.py (pseudocode)
from langchain_core.tools import StructuredTool

MCP_SERVERS = {
    "japan-corp": {"command": "uv", "args": ["run", "mcp-servers/japan-corp-api/server.py"]},
    "scraper": {"command": "uv", "args": ["run", "mcp-servers/scraper/server.py"]},
}

def bind_agent_tools(agent_name: str) -> list[StructuredTool]:
    allowed = AGENT_TOOL_MATRIX[agent_name]
    mcp_tools = load_mcp_tools(MCP_SERVERS, filter=allowed)
    internal_tools = load_internal_tools(filter=allowed)
    return mcp_tools + internal_tools
```

Node chỉ nhận subset đã bind — LLM **không** gọi được tool ngoài whitelist (security).

---

## Error handling & Retry

| Mã lỗi | Ý nghĩa | Hành vi |
| ------ | ------- | ------- |
| `MCP_TIMEOUT` | Tool > 30s (crawl 60s) | Retry 1x, sau đó skip item |
| `MCP_RATE_LIMIT` | 429 từ sàn / scraper | Exponential backoff 2s, 8s, 32s; max 3 |
| `MCP_AUTH_FAILED` | API key hết hạn | Emit SSE `tool.failed`; Dashboard MCP Integrations đỏ |
| `SCRAPE_BLOCKED` | robots / CAPTCHA | Log + fallback registry only |
| `DEDupe_ALL` | Toàn batch trùng | End node bình thường, KPI 0 lead mới |

**Observability:** Mỗi tool call log:

```json
{
  "event": "tool.completed",
  "tool": "crawl_corporate_site",
  "workflow_id": "...",
  "duration_ms": 4200,
  "success": true
}
```

→ Live Activity Feed trên [control-dashboard.md](../UI/control-dashboard.md).

---

## Bảo mật & Compliance

| Quy tắc | Chi tiết |
| ------- | -------- |
| **Secrets** | Chỉ ENV / AWS Secrets Manager — không commit `.env` |
| **PII** | Không lưu SĐT cá nhân, email cá nhân từ listing; chỉ company-level |
| **robots.txt** | Scraper tuân thủ; user-agent có link sample.example.com |
| **Rate limit** | Global 30 req/min scraper; PRONI theo plan Premium |
| **Audit** | Bảng `tool_invocations(workflow_id, tool_name, input_hash, output_hash, ts)` |
| **Suppression** | `check_suppression` theo `corporate_number` ở ingest + trước send; idempotent send qua ledger `send_log` → [09-security-compliance.md](../09-security-compliance.md) |
| **Deliverability** | Cấu hình SPF / DKIM / DMARC cho domain gửi (`OUTBOUND_FROM_EMAIL`); calendar dùng `GOOGLE_CALENDAR_CREDENTIALS` → [09-security-compliance.md](../09-security-compliance.md) |

---

## Cấu trúc thư mục triển khai

```text
mcp-servers/
├── japan-corp-api/
│   ├── server.py              # MCP entry (FastMCP / official SDK)
│   ├── tools/
│   │   ├── houjin.py          # search_houjin_directory (P1 free)
│   │   ├── registry.py        # gBizINFO
│   │   ├── proni.py           # P2+
│   │   ├── saleshub.py        # P2+
│   │   ├── indeed.py
│   │   └── dedupe.py
│   ├── schemas/               # JSON Schema export → frontend types
│   └── pyproject.toml
│
├── scraper/
│   ├── server.py
│   ├── tools/
│   │   ├── crawl.py           # Crawl4AI wrapper
│   │   ├── corporate.py
│   │   ├── homepage.py        # find_company_homepage (search → validate)
│   │   └── listing.py
│   └── pyproject.toml
│
backend/app/tools/
├── registry.py
├── mcp_client.py
└── internal/
    ├── rag.py
    ├── win_rag.py             # rag_search_win_examples (win-RAG)
    ├── excel_loader.py        # load_excel_leads (P1 free)
    ├── pptx.py
    ├── smtp_sender.py         # send_outbound_email (SMTP Titan) + send_log ledger
    ├── imap_poller.py         # poll_inbox (IMAP Titan) — reply/bounce → resume
    ├── suppression.py         # check_suppression
    └── calendar.py            # get_availability + book_meeting
```

---

## Docker Compose (local)

Cấu hình đầy đủ services, ENV và MCP spawn: [07-deployment.md § Docker Compose](../07-deployment.md#docker-compose-local).

MCP có thể chạy **stdio child process** từ backend hoặc **sidecar** (SSE) — cùng contract tool, khác transport.

**Dashboard MCP Integrations** (`/settings/integrations`): health check `tools/list` mỗi 60s → trạng thái 🟢/🔴.

## Health check contract

**Endpoint (internal):** `GET /api/v1/tools/health`

```json
{
  "japan-corp-api": {
    "status": "ok",
    "tools_registered": 7,
    "last_proni_scan": "2026-06-04T08:00:00+09:00",
    "api_mode": "official_api"
  },
  "scraper": {
    "status": "ok",
    "tools_registered": 4,
    "crawl4ai_version": "0.4.x"
  },
  "internal": {
    "rag": "ok",
    "mail": "degraded"
  }
}
```

---

## Checklist triển khai

Xem [README.md § Checklist triển khai](../README.md#checklist-triển-khai) — mục **MCP & tools** và **Phase 2/3**.

---

## Tài liệu liên quan

- [02-agent-responsibility.md](./02-agent-responsibility.md) — Agent boundaries & State Contract
- [03-agent-prompts.md](./03-agent-prompts.md) — Hot keywords → `scan_*` input
- [05-agent-graph-flow.md](./05-agent-graph-flow.md) — Tool calls trong nodes
- [06-agent-api-contract.md](./06-agent-api-contract.md) — `/tools/health`
- [08-trust-and-autonomy.md](./08-trust-and-autonomy.md) — Critic Gate (chấm điểm trước HITL/send)
- [09-engagement-engine.md](./09-engagement-engine.md) — Follow-up + SDR conversation + `book_meeting` / `get_availability`
- [10-learning-flywheel.md](./10-learning-flywheel.md) — win-RAG → `rag_search_win_examples`
- [07-deployment.md](../07-deployment.md) — Docker Compose & ENV MCP
- [08-observability.md](../08-observability.md) — `tool.*` events & metrics
- [09-security-compliance.md](../09-security-compliance.md) — Suppression, idempotent send (`send_log`), 法人番号
- [README.md](../README.md) — Mục lục & checklist
- [control-dashboard.md](../UI/control-dashboard.md) — MCP Integrations UI
