# 12 — Criteria Scan: quét lead từ internet theo tiêu chí quản lý được

Tài liệu thiết kế **chức năng quét lead từ internet theo bộ tiêu chí** (quy mô công ty · thời gian thành lập · location · domain · painpoint dự đoán). Điểm mấu chốt: **bộ tiêu chí là một "tri thức" quản lý/cập nhật được** giống Prompt Master & Case Studies trên màn `/knowledge` — không hardcode.

> Bám: [11-lead-sources.md](./11-lead-sources.md) (houjin/Excel funnel), [02-agent-responsibility.md](./02-agent-responsibility.md) (Senses/State), [03-agent-prompts.md](./03-agent-prompts.md) (Prompt Master pattern), [data/07-database-schema.md](../data/07-database-schema.md).

---

## 0. Vì sao thiết kế này khả thi ngay

Hệ thống **đã có sẵn cả 2 nửa** của chức năng, chỉ chưa nối và tiêu chí đang hardcode:

| Nửa đã có | Ở đâu | Hiện trạng |
| --------- | ----- | ---------- |
| **Enrich + dự đoán painpoint từ internet** | `services/investigation_service.py` (gBizINFO → crawl homepage → `web_search` → LLM trích `pain_points/industry/employee_count/budget/timing`) | Chạy per-company sau khi đã chọn |
| **Quét theo tiêu chí (nhưng chỉ structural + hardcode)** | `graph/senses_batch.py` + `tools/internal/prefilter.py` | houjin.info theo `kind/pref/city`; ICP/blacklist **hardcode** trong Python |

`prefilter.py` docstring đã ghi: *"ICP/blacklist tunable (P1 hardcode; **sau đưa lên Dashboard như hot_keywords**)"*. Chức năng này chính là hiện thực lời hứa đó, mở rộng thành bộ tiêu chí đầy đủ.

---

## 1. Tiêu chí → tín hiệu thật

| Tiêu chí (yêu cầu) | Tín hiệu (đã thu thập được) | Vai trò trong scan |
| ------------------ | --------------------------- | ------------------ |
| **Quy mô công ty** | `employee_count` — gBizINFO registry / crawl signals (`_firmographic`) | Lọc sau enrich + trục điểm |
| **Thời gian thành lập** | gBizINFO `date_of_establishment` (設立年月日) → field mới `founded_year` | Lọc sau enrich + trục điểm |
| **Location** | prefecture/city (param houjin) + `address` | **Query discovery** (native) + lọc |
| **Domain** | `industry` (gBizINFO / suy luận tên) + TLD website | Query discovery (web) + lọc |
| **Painpoint (dự đoán)** | LLM `pain_points` từ investigation `_extract` | Dự đoán khi enrich, khớp keyword mục tiêu + trục điểm |

**Ràng buộc trung thực:** location/domain **query được lúc discovery**; size/founding/painpoint chỉ biết **sau enrich**. Nên scan chạy 2 pha — *recall* theo location/domain, rồi *precision* theo size/founding/painpoint. Đây là tổng quát hóa của prefilter 2 tầng đang có ([11 §4]).

---

## 2. Thực thể tiêu chí — "tri thức" quản lý được

Mirror **đúng** pattern Prompt Master (master + versions + `is_current` + repo cache + UI trên `/knowledge`) vì đó là nghĩa của *"quản lý & update giống tri thức hiện tại"*.

```
scan_criteria           (criteria_key PK, name, description, is_active, created_at)
scan_criteria_versions  (id, criteria_key FK, version_label, config JSONB,
                         is_current, created_by, created_at,
                         UNIQUE(criteria_key, version_label),
                         partial unique index WHERE is_current)
```

`config` JSONB — ICP có cấu trúc, **có `discovery_source` per-profile**:

```json
{
  "discovery_source": "both",           // "houjin" | "web" | "both"
  "company_size":  { "employee_min": 20, "employee_max": 500, "weight": 1.0 },
  "founded":       { "year_min": null, "year_max": 2015, "prefer_legacy": true, "weight": 0.8 },
  "location":      { "prefectures": ["愛知県","東京都","岐阜県"], "cities": [], "weight": 1.0 },
  "domain":        { "industries": ["製造","物流","小売"], "exclude_industries": [],
                     "exclude_name_keywords": ["病院","学校","宗教法人"], "weight": 1.0 },
  "painpoints":    { "keywords": ["FAX","Excel手入力","在庫","受発注"], "predict": true, "weight": 1.2 }
}
```

- **Repo** `llm/criteria_repo.py` — copy `prompt_repo.py` (cache 5' + `invalidate()` khi PUT).
- **Seed** 1 profile mặc định `icp_default` từ giá trị đang hardcode → **hành vi ngày đầu không đổi**.

---

## 3. Backend

| Việc | File | Ghi chú |
| ---- | ---- | ------- |
| CRUD tiêu chí (list/get/put, versioned + invalidate) | `api/v1/endpoints/knowledge.py` | Cạnh prompts; UI hiện trên `/knowledge` |
| Validate config | `schemas/knowledge.py` (`ScanCriteriaConfig`) | Pydantic, default an toàn |
| Repo cache | `llm/criteria_repo.py` | Như `prompt_repo` |
| Đánh giá tiêu chí | `tools/internal/criteria.py` → `evaluate_criteria(candidate, cfg) -> (passed, axis_scores, reason)` | prefilter refactor gọi vào đây; hardcode thành fallback |
| prefilter đọc DB | `tools/internal/prefilter.py` | Nạp cfg từ repo; giữ tương thích chữ ký cũ |
| Scan nhận `criteria_key` | `api/v1/endpoints/agents.py`, `services/senses_service.py` | Build pref/city từ `location`; branch theo `discovery_source` |
| Founded year | `services/investigation_service.py`, `graph/nodes/profiler.py` | map gBizINFO `date_of_establishment` → `companies.founded_year` |

**Discovery per-profile (`discovery_source`):**
- `gbizinfo` (**mặc định, đã hiện thực**) — gBizINFO `/hojin` search làm nguồn: sweep `location.prefectures` (→ mã JIS) × `domain.industries` (làm tên tìm), dedupe theo 法人番号. Search trả field gọn (tên/法人番号/địa chỉ); employee/設立/homepage **thường null** → **web bổ sung** ở pipeline (contact discovery + investigation: gBizINFO detail + crawl + LLM painpoint). Lý do chọn: houjin.info trả **403** cho scraper; gBizINFO free-token + có filter theo tiêu chí.
- `houjin` — quét houjin.info theo `location` (hiện bị 403; giữ để fallback).
- `web` — sinh query `web_search` từ `domain`+`painpoints` (Phase 2, chưa có discovery riêng → tạm route sang gBizINFO).
- `both` — gBizINFO là nguồn chính (route sang gBizINFO).

Sweep gBizINFO có cap: `_GBIZ_MAX_SEEDS=6` keyword ngành, `_GBIZ_CANDIDATE_CAP=200`, `limit=20/trang` — hợp quota free.

Mọi candidate sau discovery → **enrich** (reuse investigation) → `evaluate_criteria` → qua ngưỡng thì `create_from_seed` (như [11 §5]); trượt → `cold_leads_pool` kèm `reject_reason`.

---

## 4. Frontend

- **`/knowledge`** ([page.tsx]): thêm panel **"Scan Criteria / スキャン条件"** cạnh Case Studies & Prompts — range quy mô, range năm thành lập, multiselect tỉnh/thành, chip ngành include/exclude (như hot_keywords), chip painpoint có weight, chọn `discovery_source`. Lưu = bump version. i18n vi/ja.
- **Scan runner** (Console): action "Quét từ internet" chọn 1 criteria profile → start job (reuse `senses_scan_jobs` polling).

---

## 5. Phân pha

| | Phase 1 (làm ngay) | Phase 2 (sau) |
| --- | --- | --- |
| Thực thể tiêu chí + Knowledge UI | ✅ | |
| prefilter đọc tiêu chí từ DB | ✅ | |
| `founded_year` enrichment | ✅ | |
| houjin discovery theo `location` | ✅ | |
| `discovery_source` field + UI | ✅ (houjin honored; web/both scaffold) | web/both hiện thực đầy đủ |
| web_search discovery từ domain/painpoint | | ✅ |
| Trục điểm tiêu chí trong Profiler | (tùy chọn) | ✅ |

Giá trị Phase 1: **scan houjin hiện tại trở nên tunable hoàn toàn**, không phát sinh chi phí search.

---

## 6. State & schema mở rộng

- `companies` thêm cột `founded_year INTEGER`.
- `discovery` (Senses ghi) thêm `founded_year?`, `scan_criteria_key?` (profile nào tìm ra lead).
- `source_platform` tái dùng `web` cho lead từ web_search discovery (enum đã có).

---

## Tài liệu liên quan

- [11-lead-sources.md](./11-lead-sources.md) — houjin/Excel funnel & prefilter 2 tầng
- [03-agent-prompts.md](./03-agent-prompts.md) — Prompt Master (pattern versioning được mirror)
- [data/07-database-schema.md](../data/07-database-schema.md) — schema tổng
