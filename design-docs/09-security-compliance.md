# 09 — Security, Compliance & Deliverability

Tài liệu thiết kế **lớp sống còn** của AI Revenue Squad. Trong B2B Nhật, một mail sai/trùng/vi phạm luật không chỉ mất một lead — nó **mất uy tín công ty** và có thể **vi phạm pháp lý**. Lớp này phải có **trước khi** bật outbound thật.

> Bám: [01-architect.md](./01-architect.md), [agents/04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md), [agents/09-engagement-engine.md](./agents/09-engagement-engine.md), [07-deployment.md](./07-deployment.md). Thay thế mục `09-security-compliance.md` trong "Tài liệu dự kiến bổ sung".

---

## Mục đích

| Câu hỏi | Trả lời tại đây |
| -------- | --------------- |
| Cold email JP có hợp pháp không? | *特定電子メール法 + APPI* |
| Làm sao không gửi nhầm/trùng? | *Entity resolution 法人番号 + idempotent send* |
| Ai không được liên hệ? | *Suppression & do-not-contact* |
| Tránh vào spam thế nào? | *Deliverability & channel* |

---

## 1. Tuân thủ pháp lý (existential)

### 特定電子メール法 (Act on Specified Commercial Email)

Quảng cáo qua email tại Nhật bị ràng buộc. Mọi mail outbound **bắt buộc**:

- **Thông tin người gửi rõ ràng**: tên pháp nhân (`SENDER_LEGAL_NAME`), địa chỉ, liên hệ.
- **Cơ chế từ chối (opt-out)**: link/cách hủy nhận, xử lý trong thời hạn luật định.
- **Lưu bằng chứng đồng ý/cơ sở liên hệ** (đặc biệt nếu chuyển sang chế độ cần opt-in).

→ `outbound_sender` chèn **footer pháp lý** chuẩn vào mọi mail; Critic Gate ([agents/08](./agents/08-trust-and-autonomy.md)) thêm rule `missing_legal_footer` = block.

### APPI (個人情報保護法)

- **Chỉ company-level**: không lưu SĐT/email cá nhân, địa chỉ nhà của担当者 ([04 § Bảo mật](./agents/04-agent-tools-mcp.md)).
- Retention rõ ràng cho dữ liệu liên hệ; cơ chế xóa theo yêu cầu.
- Audit truy cập dữ liệu.

> ⚠️ Đây là tóm tắt thiết kế, **không** phải tư vấn pháp lý — cần luật sư JP review trước khi go-live.

---

## 2. Entity resolution — `法人番号` làm khóa định danh

Dedup hiện theo `company_name`/`raw_lead_id` ([04](./agents/04-agent-tools-mcp.md)) là **chưa đủ**: cùng công ty xuất hiện trên PRONI lẫn Saleshub với biến thể tên (`株式会社` vs `(株)`, có/không 全角). Gửi trùng cho một giám đốc Nhật = phản tác dụng nặng.

- **Canonical key = `法人番号`** (13 số) qua `lookup_corporate_registry` / gBizINFO ([04](./agents/04-agent-tools-mcp.md)).
- Pipeline phân giải: normalize tên (全角/半角, hậu tố pháp nhân) → match registry → gán `corporate_number`.
- Mọi lead/touch/outcome gắn về **một account** theo `法人番号` (xem account memory, [agents/10](./agents/10-learning-flywheel.md)).
- Lead không phân giải được `法人番号` → tier rủi ro cao, ưu tiên người.

```jsonc
"discovery": { "...": "...", "corporate_number": "1234567890123", "name_normalized": "株式会社小笠原製作所" }
```

---

## 3. Suppression & Do-Not-Contact

Bảng `suppression_list(corporate_number, reason, added_at, source)` — kiểm tra ở **hai điểm**:

| Điểm | Khi nào |
| ---- | ------- |
| `ingest_lead` / sau Senses | Loại sớm để khỏi tốn token Profiler/Keigo |
| `compliance_guard` (trước send) | Chốt chặn cuối cùng |

Lý do suppression: `opted_out` · `existing_customer` · `competitor` · `partner` · `complaint` · `manual_block` · `recently_contacted` (frequency cap).

**Frequency cap**: không liên hệ lại 1 công ty trong N ngày (`account_memory.do_not_recontact_until`).

---

## 4. Deliverability & Channel (Titan Email: SMTP + IMAP)

Kênh gửi là **Titan Email** (`smtp.titan.email`) — mailbox hosting, không phải ESP. Bắn hàng trăm cold mail từ một mailbox → tụt reputation, vào spam, **và chạm giới hạn gửi của Titan**.

| Hạng mục | Yêu cầu (Titan) |
| -------- | --------------- |
| Xác thực domain | **SPF** (include Titan) + **DKIM** (khóa Titan cấp → add DNS) + **DMARC** |
| **Giới hạn gửi Titan** | Mailbox thường giới hạn **~vài trăm mail/ngày** (account mới thấp hơn) — **trần quy mô thật**; xác nhận theo gói |
| Throttle / warm-up | `OUTBOUND_DAILY_CAP` (ngày) + **`SEND_BATCH_LIMIT=50`** (mỗi lần chạy) + tăng dần; nhiều mailbox/domain nếu cần scale (mỗi cái warm riêng) |
| Opt-out (特電法) | Header `List-Unsubscribe` + `List-Unsubscribe-Post` → `/compliance/opt-out/{token}` |
| Bounce | **Parse mail DSN** (`multipart/report; report-type=delivery-status`) qua IMAP poller → suppress (`reason=bounced`) |
| Complaint | **Không có FBL** với Titan → chỉ dựa bounce + opt-out + theo dõi reply rate |
| **Channel ưu tiên** | **Messaging nội sàn PRONI/Saleshub** trước cho cold, email Titan sau — đúng văn hóa JP & ít rủi ro spam |

`execution.channel`: `platform_message` (ưu tiên) | `email`. Planner ([07-planner](./agents/07-planner.md)) chọn channel theo nguồn lead.

> Inbound (reply/bounce) bắt bằng **IMAP poller**, không webhook — xem [04 § poll_inbox](./agents/04-agent-tools-mcp.md), [10-tooling-and-cost.md § 3](./10-tooling-and-cost.md).

---

## 5. Idempotent exactly-once send

Double-send cho một exec Nhật = mất uy tín không lấy lại. **SMTP không tự dedup** → `send_outbound_email` ([04](./agents/04-agent-tools-mcp.md)) phải đảm bảo **đúng một lần**:

- **Idempotency key** = `corporate_number : campaign_id : sequence_step`.
- **Send ledger** (`send_log`): ghi/kiểm **trước** khi gọi SMTP; nếu key đã tồn tại `sent` → **không gửi lại** (kể cả khi graph resume/retry). Lưu `Message-ID` trả về để map reply sau.
- Kết hợp với idempotency HITL sẵn có ([06 § Idempotency](./agents/06-agent-api-contract.md)).

---

## 6. Compliance Guard (node graph)

```mermaid
flowchart LR
    SN[senses/ingest] --> SC1{suppression check}
    SC1 -->|hit| AR[archive: reason]
    SC1 -->|clear| PR[profiler ...]
    PR --> K[keigo] --> CG[critic_gate]
    CG -->|pass/approved| CGuard{compliance_guard}
    CGuard -->|suppressed / cap / no consent| HOLD[hold/archive]
    CGuard -->|footer ok + idempotent| OS[outbound_sender]
```

`compliance_guard` (`nodes/compliance.py`, tất định — **không** LLM): suppression + frequency cap + footer pháp lý + idempotency. Chỉ pass mới tới `outbound_sender`.

State: `compliance` namespace —

```jsonc
"compliance": {
  "suppression_hit": false, "consent_basis": "b2b_legitimate",
  "legal_footer_included": true, "send_idempotency_key": "1234567890123:cmp_07:1",
  "channel": "platform_message"
}
```

---

## Storage — phần mở rộng

| Bảng | Nội dung |
| ---- | -------- |
| `suppression_list` | corporate_number + reason |
| `send_log` | Idempotency ledger (key UNIQUE) |
| `consent_records` | Cơ sở liên hệ / opt-out + timestamp |
| `dedupe_index` (nâng cấp) | Thêm `corporate_number` làm khóa chính |

Gắn ERD: [data/07-database-schema.md](./data/07-database-schema.md).

---

## API & jobs

- `POST /compliance/suppress` / `DELETE /compliance/suppress/{corporate_number}`
- `GET /compliance/opt-out/{token}` — public, xử lý link hủy nhận (ghi `consent_records` + suppress)
- `GET /tools/health` mở rộng: trạng thái SPF/DKIM/DMARC, bounce-rate, send-cap usage (vs giới hạn Titan)
- Bounce: **IMAP poller** parse DSN (`/internal/jobs/inbound-poll`) → suppress + cảnh báo (Titan không có webhook bounce)

---

## Bảo mật hệ thống (tóm tắt, gắn [07-deployment](./07-deployment.md))

- Secrets qua AWS Secrets Manager — không ENV plaintext
- RDS không public; IAM least-privilege Bedrock/S3
- Webhook HMAC verify; `/docs` tắt khi production
- Audit `tool_invocations` ([04](./agents/04-agent-tools-mcp.md))

---

## Checklist trước go-live

- [ ] Luật sư JP review 特電法 + APPI
- [ ] Footer pháp lý + opt-out hoạt động end-to-end
- [ ] Suppression check ở cả ingest và send
- [ ] `法人番号` phân giải + dedup cross-platform
- [ ] SPF/DKIM/DMARC pass; warm-up plan
- [ ] Idempotency ledger chặn double-send (test resume)

---

## Tài liệu liên quan

- [agents/04-agent-tools-mcp.md](./agents/04-agent-tools-mcp.md) — dedupe, registry, send tool
- [agents/08-trust-and-autonomy.md](./agents/08-trust-and-autonomy.md) — footer rule trong Critic Gate
- [agents/09-engagement-engine.md](./agents/09-engagement-engine.md) — opt-out dừng sequence
- [agents/10-learning-flywheel.md](./agents/10-learning-flywheel.md) — account memory & frequency cap
- [07-deployment.md](./07-deployment.md) — secrets, IAM, webhook
- [data/07-database-schema.md](./data/07-database-schema.md) — bảng mới
