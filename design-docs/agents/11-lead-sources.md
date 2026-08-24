# 11 — Lead Sources: houjin.info, Excel & Contact Discovery

Tài liệu thiết kế **nguồn lead miễn phí cho Phase 1** và funnel biến chúng thành lead có kênh tiếp cận: **houjin.info** (directory công ty Nhật) + **file Excel chuẩn bị sẵn**. Vì hai nguồn này **không mất phí**, **Phase 1 chạy từ đây trước**; **PRONI/Saleshub hoãn** (triển khai sau).

> Bám: [02-agent-responsibility.md](./02-agent-responsibility.md) (Senses, State), [03-agent-prompts.md](./03-agent-prompts.md), [04-agent-tools-mcp.md](./04-agent-tools-mcp.md), [05-agent-graph-flow.md](./05-agent-graph-flow.md), [10-tooling-and-cost.md](../10-tooling-and-cost.md).

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | --------------- |
| Lấy lead miễn phí ở đâu (Phase 1)? | *houjin.info* + *Excel* |
| houjin.info chỉ có tên → lấy email kiểu gì? | *Contact discovery* (homepage → email) |
| Lọc bỏ công ty không tiềm năng thế nào? | *Pre-filter 2 tầng* |
| Quét theo thứ tự nào (kết quả quá lớn)? | *Ưu tiên kind + tỉnh + sweep theo thành phố* |

---

## 1. Nguồn A — houjin.info directory

Trang [houjin.info/search](https://www.houjin.info/search/) trả về **danh sách công ty** theo query param:

```
https://www.houjin.info/search/?name=&kind=株式会社&pref_name=愛知県&city_name=名古屋市千種区&address=
```

| Param | Ý nghĩa | Phase 1 |
| ----- | ------- | ------- |
| `kind` | Loại pháp nhân | **`株式会社`** (chỉ KK) |
| `pref_name` | Tỉnh | **`愛知県` → `東京都` → `岐阜県`** (quét hết rồi mới mở rộng) |
| `city_name` | Thành phố/quận | **Sweep từng city** trong tỉnh để chia nhỏ (kết quả pref-level quá lớn) |
| `name`, `address` | Lọc thêm (tùy chọn) | — |

### Tool `search_houjin_directory`
- Input: `{ kind, pref_name, city_name?, name?, address?, page? }`
- Output (mỗi công ty): `company_name`, `kind`, `prefecture`, `city`, `address`, `corporate_number?` (法人番号 nếu hiển thị), `directory_url`.
- **Phân trang:** lặp `page` tới hết; lưu watermark *(pref, city, page)* để **không quét lại** ([cơ chế giống Senses state](./02-agent-responsibility.md), tránh trùng giữa các lần scan).
- **Lịch sự:** rate limit + robots.txt + user-agent có link sample.example.com (qua MCP `scraper`).

> houjin.info **chỉ có thông tin cơ bản** (tên/địa chỉ/法人番号) → **không có email** → bắt buộc bước *Contact discovery* (§3).

---

## 2. Nguồn B — Excel chuẩn bị sẵn

File Excel tổng hợp lead làm sẵn (local hoặc S3). Là nguồn **ingest trực tiếp**.

### Tool `load_excel_leads`
- Input: `{ file_path | s3_uri, sheet?, mapping? }`
- Cột chuẩn (mapping linh hoạt): `company_name` (bắt buộc), `corporate_number?`, `address?`, `industry?`, `website?`, `email?`, `contact?`, `notes?`.
- Output: danh sách lead chuẩn hóa → dedupe (`dedupe_leads`) → vào pipeline.
- Lead Excel **có sẵn `website`/`email`** → bỏ qua Contact discovery; **thiếu** → chạy Contact discovery như houjin.

---

## 3. Contact Discovery (tìm homepage → email)

Vì houjin/Excel-thiếu-web chỉ có tên+địa chỉ, cần tìm kênh tiếp cận **trước khi** vào outbound.

### `find_company_homepage` (tier hóa — free trước)
- Input: `{ company_name, address, corporate_number? }`
- **Tầng 1 (free):** `lookup_corporate_registry` (gBizINFO) thường trả sẵn `website_url` → **dùng luôn, không search**.
- **Tầng 2 (fallback):** chỉ khi null → web search `"会社名 住所 公式サイト"` → ứng viên top → **validate** (loại directory/SNS: facebook, houjin.info, mapion, town-page…; title chứa tên công ty) → `homepage_url` + `confidence`.
- **Search API (cập nhật 2026 — free đã hết):** Google **Custom Search JSON API đóng khách mới** (2025) + toggle **"Search the entire web" bị deprecate** → CSE chỉ dùng nếu là **khách cũ** có engine entire-web sẵn. **Brave Search API bỏ free tier** (02/2026, metered $5/1k, cần thẻ). **Bing** đã khai tử. → **Free thực tế chỉ còn gBizINFO `website_url` (tầng 1)**; tầng 2 search là **tùy chọn trả phí**, không bắt buộc P1.
- ⚠️ **Cache bắt buộc theo `corporate_number`** → không search lại. Volume thấp (P1 `SEND_BATCH_LIMIT=50/run`) nên chi phí search nhỏ.

### Trích email/contact (dùng `crawl_corporate_site` sẵn có)
- Crawl `/`, `/company`, `/contact`, `/お問い合わせ` → trích `mailto:`, signals ngành/quy mô.
- **Thực tế JP:** nhiều SME chỉ có **お問い合わせフォーム**, không email công khai → set:
  - `contact_channel = "email"` (có mailto) → vào outbound SMTP bình thường ([04](./04-agent-tools-mcp.md))
  - `contact_channel = "form"` (chỉ form) → **P1: vào pipeline** (Keigo soạn nháp → HITL); `outbound_sender` đánh dấu `execution.delivery="manual_form_required"` để người duyệt **gửi qua form thủ công** — **không auto-SMTP** (quyết định product M2; xưa "xếp riêng")
  - `contact_channel = "none"` (không homepage/không kênh) → `archive`/`cold_pool`

---

## 4. Pre-filter — loại công ty không tiềm năng (2 tầng)

Chạy **trước enrichment đắt** (Profiler/LLM) để tiết kiệm. ICP (Ideal Customer Profile) & blacklist **tunable** trên Dashboard (giống hot_keywords).

### Tầng 1 — rẻ, trên dữ liệu directory/Excel (tất định)
- Dedupe theo `corporate_number`/tên ([09-sec](../09-security-compliance.md)).
- Loại theo rule: `kind ≠ 株式会社`; tên/ngành rõ ràng không liên quan (vd 病院・学校・宗教法人・農協・公社…); hit `suppression_list` (competitor / existing customer / đã contact).

### Tầng 2 — sau Contact discovery
- Loại nếu: `contact_channel = none`; ngành **không khớp ICP** (vd cần SME 製造/物流/老舗 có legacy/DX, loại ngành ngoài phạm vi); quy mô quá nhỏ (vài người) hoặc enterprise quá lớn (khác playbook).
- Tín hiệu quy mô/ngành lấy từ site crawl + `lookup_corporate_registry` (gBizINFO, free).

Lead qua được 2 tầng → `senses_structurer` → `route_after_discovery` → Profiler ([05](./05-agent-graph-flow.md)).

---

## 5. Funnel tổng thể

```mermaid
flowchart TB
    H[houjin scan: kind=株式会社, pref 愛知/東京/岐阜, sweep city] --> C[candidates: tên+địa chỉ+法人番号]
    X[excel import: load_excel_leads] --> C
    C --> F1{pre-filter tầng 1: dedupe + rule + suppression}
    F1 -->|loại| AR[archive]
    F1 -->|qua| CD[contact discovery: find_homepage + crawl email]
    CD -->|contact_channel=none| AR
    CD -->|form| HM[human/future: outreach qua form]
    CD -->|email| F2{pre-filter tầng 2: ICP + quy mô}
    F2 -->|loại| AR
    F2 -->|qua| S[senses_structurer → discovery.* → Profiler...]
```

---

## 6. State & enum mở rộng

`discovery` (Senses ghi) thêm:
- `source_platform`: thêm **`houjin`** | **`excel`** (ngoài proni/saleshub/linkedin/web/manual)
- `directory_url?` (houjin detail), `homepage_url?`, `contact_channel?`: `"email"|"form"|"none"`

Đồng bộ: [02 § State Contract](./02-agent-responsibility.md#shared-state-contract), enum `source_platform` ([06](./06-agent-api-contract.md), [data/07](../data/07-database-schema.md)).

---

## 7. Node & entry point (mở rộng [05](./05-agent-graph-flow.md))

| Node / job | File | Vai trò |
| ---------- | ---- | ------- |
| `houjin_scan` (Senses Batch) | `graph/senses_batch_graph.py` | Sweep pref→city→page, watermark, spawn candidates |
| `excel_import` (job) | `nodes/ingest.py` | Load Excel → normalize → dedupe |
| `contact_discovery` | `nodes/contact_discovery.py` | homepage + email/contact_channel (cho lead thiếu web) |
| `prefilter` | `edges/routing.py` (rule) | 2 tầng loại lead, trước Profiler |

Entry: `POST /internal/jobs/senses-scan` (cron, P1 quét houjin) + `POST /agents/senses/scan` (thủ công, `platforms:["houjin"]`); `POST /agents/leads/import-excel` cho Excel ([06](./06-agent-api-contract.md)).

---

## 8. Ưu tiên Phase & chi phí

| | Phase 1 (ngay) | Sau |
| --- | --- | --- |
| Nguồn chính | **houjin.info + Excel** (free) | PRONI/Saleshub (trả phí) |
| Lý do | Miễn phí → giảm áp lực ngân sách, kiểm chứng pipeline trước | Mở rộng khi đã chứng minh chuyển đổi |

- houjin.info + Excel: **free**. Chi phí phát sinh chỉ là **search API homepage discovery** (~$5/1000, có cache) + crawl infra + LLM (đã routing rẻ, [10-tooling-and-cost](../10-tooling-and-cost.md)).
- → Cập nhật: **bỏ PRONI/Saleshub khỏi P1** ([07-deployment](../07-deployment.md), [10-tooling-and-cost § 1](../10-tooling-and-cost.md)).

---

## Tài liệu liên quan

- [02-agent-responsibility.md](./02-agent-responsibility.md) — Senses & State Contract
- [03-agent-prompts.md](./03-agent-prompts.md) — Senses prompt & pre-filter
- [04-agent-tools-mcp.md](./04-agent-tools-mcp.md) — `search_houjin_directory`, `find_company_homepage`, `load_excel_leads`
- [05-agent-graph-flow.md](./05-agent-graph-flow.md) — Senses Batch & entry points
- [09-security-compliance.md](../09-security-compliance.md) — dedupe 法人番号, suppression
- [10-tooling-and-cost.md](../10-tooling-and-cost.md) — nguồn lead & chi phí
