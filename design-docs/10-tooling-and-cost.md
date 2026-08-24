# 10 — Tooling & Cost (Bộ công cụ triển khai & chi phí)

Tài liệu **nguồn sự thật** cho bộ công cụ thực tế để triển khai AI Revenue Squad: nguồn lead, model routing, email, embeddings, hạ tầng — kèm chi phí đối chiếu ngân sách **< 100 man/năm** (~83,000 ¥/tháng cho *cả* sàn + API + hạ tầng).

> Bám: [01-architect.md](./01-architect.md), [03-agent-prompts.md](./agents/03-agent-prompts.md) (prompt/model), [04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) (tools), [07-deployment.md](./07-deployment.md) (ENV), [09-security-compliance.md](./09-security-compliance.md) (deliverability).

Quy ước: ~160 ¥/USD.

---

## 1. Nguồn lead (Senses)

> **Phase 1 ưu tiên nguồn MIỄN PHÍ** (houjin.info + Excel); **PRONI/Saleshub hoãn** (trả phí, triển khai sau). Thiết kế chi tiết: [agents/11-lead-sources.md](./agents/11-lead-sources.md).

| Nguồn | Phase | Thực tế | Chi phí | Rủi ro |
| ----- | ----- | ------- | ------- | ------ |
| **houjin.info** | **P1** | Directory công ty JP — search theo `kind`/`pref_name`/`city_name`; chỉ có tên/địa chỉ/法人番号 → cần *contact discovery* | **Free** (crawl) | Thấp–TB (robots/rate) |
| **Excel chuẩn bị sẵn** | **P1** | File lead làm sẵn (local/S3) → ingest trực tiếp | **Free** | Thấp |
| **gBizINFO / 法人番号** | P1 | API chính phủ **miễn phí** — enrichment + khóa định danh canonical ([09-sec](./09-security-compliance.md)) | Free (token) | Thấp |
| **Crawl4AI** | P1 | OSS self-host (Chromium headless) — crawl homepage, trích email | Free + hạ tầng | Block/CAPTCHA |
| Homepage discovery | P1 | gBizINFO `website_url` trước (free) → **Google CSE** fallback (bỏ Bing) | **~$5/1000 query** (có cache) | Thấp |
| **PRONI Aimitsu** | *Sau* | Sàn matching — **trả phí làm vendor để NHẬN yêu cầu**; crawl listing = vi phạm ToS | Vendor/premium **vài chục nghìn ¥/tháng** | Cao (ToS) |
| **Saleshub** | *Sau* | Nền tảng matching — trả phí tiếp cận | Tương tự | Cao (ToS) |
| Indeed Japan | Sau | Tín hiệu tuyển DX/IT (proxy nhu cầu) | Publisher program | TB |

**Nguyên tắc:** P1 chạy nguồn free trước để kiểm chứng pipeline + giảm áp lực ngân sách. houjin/Excel chỉ có thông tin cơ bản → funnel **contact discovery (homepage→email) + pre-filter 2 tầng** trước khi vào Profiler ([11-lead-sources](./agents/11-lead-sources.md)). PRONI/Saleshub = **inbound qua account trả phí** — mở rộng sau khi đã chứng minh chuyển đổi.

---

## 2. AI backbone — model routing (thay `claude-3-5-sonnet` đã cũ)

### Model hiện tại (giá / 1M token)

| Model | ID (Anthropic) | ID (Bedrock) | Input | Output |
| ----- | -------------- | ------------ | ----- | ------ |
| **Claude Opus 4.8** | `claude-opus-4-8` | `anthropic.claude-opus-4-8` | $5 | $25 |
| **Claude Sonnet 4.6** | `claude-sonnet-4-6` | `anthropic.claude-sonnet-4-6` | $3 | $15 |
| **Claude Haiku 4.5** | `claude-haiku-4-5` | `anthropic.claude-haiku-4-5` | $1 | $5 |

> Fable 5 (`claude-fable-5`, $10/$50) chỉ khi cần năng lực cao nhất — thường không cần ở đây.

### Routing theo agent (đòn bẩy chi phí lớn nhất)

| Agent / node | Model | Lý do |
| ------------ | ----- | ----- |
| Senses structurer + dedupe | **Haiku 4.5** + **Batch API** | Khối lượng lớn, đơn giản → rẻ nhất |
| Profiler | **Sonnet 4.6** (escalate Opus cho ca khó) | Suy luận vừa phải |
| **Keigo Copywriter** | **Opus 4.8** | Kính ngữ JP = chất lượng quyết định; 4.8 viết ấm, tự nhiên hơn rõ |
| Critic — grounding verifier | **Haiku 4.5** (structured output `strict`) | Trích claim + đối chiếu, deterministic; batchable |
| Critic — Keigo QA judge | **Sonnet 4.6** | Chấm 敬語 cần JP mạnh |
| SDR hội thoại | **Sonnet 4.6** (escalate Opus) | Interactive, latency-sensitive |
| Pitch Architect | **Sonnet 4.6** | Sinh slide narrative |
| Planner (PDCA/bandit) | **Opus 4.8** | Chiến lược, volume thấp |

> Cấu hình theo agent canonical: [03-agent-prompts § Cấu hình model](./agents/03-agent-prompts.md#cấu-hình-model--routing).

### ⚠️ Gotcha bắt buộc biết
Opus 4.8 / Sonnet 4.6 / Opus 4.7 **đã bỏ `temperature`/`top_p`/`top_k`** — gửi vào sẽ **400**. Điều khiển độ sâu/ổn định bằng **`output_config.effort`** (`low`/`medium`/`high`) + adaptive thinking, **không** dùng temperature. (Bảng temperature cũ đã được thay trong [03](./agents/03-agent-prompts.md).)

### Hai đòn bẩy chi phí bắt buộc dùng

- **Prompt caching** (~90% rẻ hơn phần cache): cache phần tĩnh đứng đầu prefix — system prompt + few-shot + catalog 4 case study. Ngưỡng cache tối thiểu: Opus/Haiku ≥ 4096 token, Sonnet ≥ 2048.
- **Batch API** (giảm **50%**, async < 24h): cho Senses scan theo cron, grounding verify hàng loạt, sinh follow-up — phần không cần realtime.

### Embeddings (RAG / pgvector)
Anthropic **không** có model embedding → giữ **Bedrock Titan Embed v2 (1024-dim)** (đúng thiết kế) hoặc **Cohere embed-multilingual-v3** (tốt cho tiếng Nhật). Rất rẻ. Khớp `vector(1024)` ([data/07](./data/07-database-schema.md)).

### Bedrock ap-northeast-1 (Tokyo) vs Anthropic API trực tiếp

| | Bedrock (Tokyo) | Anthropic API |
| --- | --- | --- |
| Model ID | có prefix `anthropic.` | không prefix |
| Messages API, prompt caching, Batch, effort, thinking | ✅ | ✅ |
| Data residency JP, IAM, billing AWS | ✅ (khớp thiết kế) | — |
| Managed Agents / server-side tools / server-side fallback / Files API | ❌ | ✅ |

→ **Khuyến nghị Bedrock ap-northeast-1** — đúng thiết kế, data residency JP, latency thấp. Hệ tự host LangGraph nên không cần Managed Agents → không mất tính năng.

---

## 3. Email / outbound — Titan Email (SMTP + IMAP)

**Chốt:** dùng **Titan Email** (`secureserver.titan.email`) — mailbox hosting tiêu chuẩn, **không có API/webhook**. Tích hợp = **SMTP gửi + IMAP nhận** (không dùng POP3 — tải về + xóa, mất audit).

| | Host | Port | Auth |
| --- | --- | --- | --- |
| SMTP (gửi) | `smtp.titan.email` | 465 (SSL) / 587 (STARTTLS) | email đầy đủ + password (app password nếu 2FA) |
| IMAP (nhận) | `imap.titan.email` | 993 (SSL) | như trên |

Hệ quả kiến trúc:

- **Không webhook inbound** → luồng reply chạy bằng **IMAP poller nội bộ** (`/internal/jobs/inbound-poll`, mỗi 2 phút) thay cho `POST /webhooks/inbound-email`; poller normalize rồi resume `wait_response`/`conversation_handler` — logic graph **không đổi** ([06](./agents/06-agent-api-contract.md), [09-engagement](./agents/09-engagement-engine.md)).
- **`send_outbound_email` = SMTP** (`smtp.titan.email`), set `Message-ID` + `In-Reply-To`/`References` (threading) + `List-Unsubscribe` (特電法). Idempotent qua **`send_log`** (SMTP không tự dedup) — [09-sec](./09-security-compliance.md).
- **Map reply → workflow** theo `In-Reply-To`/`References` = `execution.message_id` đã lưu.
- **Bounce** = parse mail DSN (`multipart/report; delivery-status`) trong hộp thư → suppress. **Không có FBL** cho complaint.
- ⚠️ **Trần quy mô thật:** Titan giới hạn **gửi/ngày/mailbox** (thường ~vài trăm, account mới thấp hơn) → throttle (`OUTBOUND_DAILY_CAP`), warm-up, nhiều mailbox/domain nếu cần scale. Bắt buộc **SPF + DKIM + DMARC**.

Deliverability + bounce + send-limit chi tiết: [09-security-compliance § Deliverability](./09-security-compliance.md#4-deliverability--channel).

---

## 4. Hạ tầng & công cụ còn lại

| Lớp | Công cụ | Build/Buy |
| --- | ------- | --------- |
| Calendar/booking (SDR) | Google Calendar API / Microsoft Graph | Buy (free tier) |
| Orchestration | LangGraph + FastAPI | OSS |
| State/DB | PostgreSQL 16 + pgvector + LangGraph PostgresSaver | RDS `db.t4g.small` (P1) |
| Hosting | ECS Fargate (backend) + Vercel (Next.js) | [07-deployment](./07-deployment.md) |
| MCP servers | `japan-corp-api`, `scraper` | **Tự build** |
| Observability | **Langfuse** (self-host OSS) / LangSmith | [08-observability](./08-observability.md) |
| Secrets | AWS Secrets Manager | — |
| Notify/HITL | Slack / Discord webhook | Buy (free) |
| Compliance | suppression/opt-out/send_log (tự build) | [09-sec](./09-security-compliance.md) |

---

## 5. Ước tính chi phí/tháng vs ngân sách (~83,000 ¥)

Giả định: vài trăm lead/ngày, Keigo dùng Opus 4.8 + caching + batch routing.

| Hạng mục | Ước tính/tháng |
| -------- | -------------- |
| PRONI + Saleshub (account trả phí) | **Vài chục nghìn ¥** (phần lớn) |
| Claude API (Bedrock, caching + batch + routing Haiku/Sonnet/Opus) | ~20,000–50,000 ¥ |
| RDS + Fargate + Vercel | ~5,000–15,000 ¥ |
| Embeddings + Langfuse + misc | ~vài nghìn ¥ |

**Kết luận:** với Keigo chạy Opus 4.8 ở vài trăm mail/ngày, riêng sàn + API có thể **chạm/vượt** 83k ¥/tháng. Ba cách giữ trong ngân sách:

1. **Keigo dùng Sonnet 4.6** thay Opus (giảm ~½ chi phí mail) — chấp nhận văn hơi kém hơn.
2. **Caching + Batch triệt để** cho mọi phần tĩnh/không-realtime.
3. **Giảm volume**, tập trung lead `hot` fit cao (đúng tinh thần "tinh nhuệ" của [Overview](./00-Overview.md)).
4. **`SEND_BATCH_LIMIT=50`/lần chạy** (Phase 1 + nguồn free houjin/Excel) giữ volume & chi phí thấp lúc đầu; PDCA mỗi 3 tháng mới nới dần ([07-planner](./agents/07-planner.md)).

> Chỉ số theo dõi đúng là **cost/reply**, không phải cost/mail — gửi 500 mail rẻ mà 0 reply thì đắt hơn 50 mail Opus có 5 meeting. Enforce trần qua **cost circuit breaker** ([08-observability](./08-observability.md#3-cost-circuit-breaker-ngân-sách-cứng)).

---

## 6. Stack tinh gọn MVP (P1)

`Bedrock(Tokyo) + routing Haiku/Sonnet/Opus + caching + Batch` · `houjin.info + Excel + gBizINFO (free, P1) — PRONI/Saleshub hoãn` · `Titan Email (SMTP gửi + IMAP poller nhận, không webhook)` · `LangGraph + FastAPI + Postgres/pgvector trên Fargate/RDS` · `Langfuse self-host` · `Slack webhook`.

---

## Tài liệu liên quan

- [01-architect.md](./01-architect.md) — Tech stack & folder structure
- [03-agent-prompts.md](./agents/03-agent-prompts.md) — Cấu hình model & routing
- [04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) — MCP/tools & ENV
- [07-deployment.md](./07-deployment.md) — ENV, Bedrock, cron
- [08-observability.md](./08-observability.md) — Cost circuit breaker
- [09-security-compliance.md](./09-security-compliance.md) — Deliverability & channel
- [data/07-database-schema.md](./data/07-database-schema.md) — pgvector / embeddings
