# Phân tích kỹ thuật hệ thống Multi-Agent LangGraph — *AI-Driven Company / Sample Co Revenue Bot*

> Phạm vi quét: `backend/app/**` (graph, nodes, edges, llm, tools, services, core) + `mcp-servers/**` + `backend/tests/**`.
> Bỏ qua: `.venv/`, `node_modules/`, `frontend/` (chỉ tham chiếu khi liên quan).
> Bản chất hệ thống: tự động hóa **outbound B2B sales** cho SME Nhật, soạn email **Keigo (kính ngữ)**, có **Human-in-the-Loop (HITL)** trước khi gửi.

---

## BƯỚC 1 — Inventory (vai trò từng file)

### `backend/app/graph/` — Lõi orchestration LangGraph

| File | Vai trò (1 câu) |
|---|---|
| `state.py` | Định nghĩa `GraphState` (TypedDict) — shared state contract với namespace per-agent + reducer `operator.add` cho `errors`/`events`, kèm helper `make_event`. |
| `graph.py` | Build & compile `StateGraph`: đăng ký 18 node, mọi edge (normal + conditional), phân nhánh theo `phase` (P1 dừng sau gửi, P2 mở vòng reply), set `interrupt_before`. |
| `runtime.py` | Singleton `GraphRuntime` giữ compiled graph + `AsyncPostgresSaver` suốt vòng đời app (startup/shutdown theo FastAPI lifespan). |
| `sequence.py` | Định nghĩa chuỗi follow-up `default_4touch` (delay + góc tiếp cận mỗi touch). |
| `senses_batch.py` | Funnel batch lead: dedupe → pre-filter 2 tầng → contact discovery → spawn 1 workflow/lead. |
| `edges/routing.py` | Toàn bộ hàm conditional edge (routing tập trung, thuần dict, không LLM). |

### `backend/app/graph/nodes/` — Các node agent

| File | Node(s) | Vai trò |
|---|---|---|
| `ingest.py` | `ingest_lead` | Khởi tạo state, set `pipeline_status=discovered`, emit `workflow.started` (không LLM). |
| `senses.py` | `senses_structurer` | Chuẩn hóa namespace `discovery`, bảo toàn field đã enrich. |
| `profiler.py` | `profiler` | Tính `fit_score` qua rubric heuristic + gBizINFO registry + LLM refine (Sonnet). |
| `copywriter.py` | `keigo_copywriter` | Soạn email Keigo (Opus) với RAG case study + Self-Refine; fallback template khi thiếu creds. |
| `critic_gate.py` | `critic_gate` | QA 2 tầng: grounding (chống bịa ROI) + Keigo QA (rule + LLM judge) → quyết auto/needs_human/block. |
| `hitl_mail.py` | `hitl_mail_gate` | Điểm interrupt HITL #1 — pause chờ người duyệt mail. |
| `compliance.py` | `compliance_guard` | Chốt pháp lý trước gửi: suppression + footer 特電法 + opt-out token (không LLM). |
| `outbound.py` | `outbound_sender` | Gửi SMTP Titan idempotent (hoặc mock/form), ghi touch + lịch follow-up. |
| `wait_response.py` | `wait_response` | (P2) Sleep chờ reply/timeout. |
| `engagement.py` | `followup_scheduler`, `conversation_handler` | Tăng bước follow-up; phân loại intent reply đa nhãn + soạn reply (SDR). |
| `closing.py` | `pitch_architect`, `hitl_proposal_gate`, `notify_closer` | (P2 stub) Tạo proposal → HITL #2 → báo Closer. |
| `pools.py` | `cold_pool`, `nurture_pool`, `archive`, `human_escalation` | Node terminal/side, set `pipeline_status` tương ứng. |
| `__init__.py` | — | Registry export tất cả node fn cho `graph.py`. |

### `backend/app/llm/` — Lớp LLM (Bedrock)

| File | Vai trò |
|---|---|
| `client.py` | Hàm `invoke()` gọi Bedrock Messages API (Claude 4.x: `output_config.effort`, structured output, prompt caching); chạy boto3 trong thread. |
| `routing.py` | Bảng map `agent → (model tier, effort, max_tokens)` + ngưỡng prompt-cache. |
| `cost.py` | Tính chi phí JPY, ghi `node_traces`/`cost_daily_rollup`, cung cấp circuit breaker ngân sách. |
| `prompt_repo.py` | Load prompt từ bảng `prompt_versions` (cache 5 phút, versioning). |
| `embed.py` | Titan embedding query-time cho RAG pgvector. |

### `backend/app/tools/` — Tools & MCP

| File | Vai trò |
|---|---|
| `mcp_client.py` | Gọi tool MCP qua **stdio (spawn-per-call)**: `call_mcp_tool`, `list_server_tools`. |
| `internal/rag.py` | `rag_search_case_studies` (pgvector) + fetch case study + chọn CS theo keyword. |
| `internal/smtp_sender.py` | `send_outbound_email` — SMTP Titan + idempotent `send_log` + footer + List-Unsubscribe. |
| `internal/suppression.py` | Check/add/remove suppression list (法人番号 / tên chuẩn hóa). |
| `internal/contact_discovery.py` | Tìm homepage → email → xác định `contact_channel` (email/form/none). |
| `internal/dedupe.py` | Entity resolution qua `lead_dedupe_index`. |
| `internal/prefilter.py` | Pre-filter 2 tầng (loại ngành ngoài ICP / không kênh liên hệ). |
| `internal/normalize.py`, `excel_loader.py`, `imap_poller.py` | Chuẩn hóa tên công ty, import lead Excel, poll IMAP reply. |

### `backend/app/services/`, `core/`, `mcp-servers/`

| File | Vai trò |
|---|---|
| `services/workflow_service.py` | **Runner**: invoke/resume graph, đọc snapshot, upsert bảng `workflows`, publish SSE, dispatch follow-up cron. |
| `services/senses_service.py` | Chạy scan houjin / import Excel ở background, track `senses_scan_jobs`. |
| `core/config.py` | Pydantic settings (env), gồm `graph_phase`, model IDs, ngưỡng autonomy, ngân sách. |
| `core/bedrock.py` | Health-check reachability Bedrock cho `/ready`. |
| `core/database.py` | Async SQLAlchemy engine (Postgres + asyncpg). |
| `mcp-servers/japan-corp-api/server.py` | MCP server: search houjin.info, lookup gBizINFO, find homepage (FastMCP/stdio). |
| `mcp-servers/scraper/server.py` | MCP server: crawl website trích email/signals (httpx + BeautifulSoup). |
| `backend/tests/test_graph_flow.py` | Test interrupt/resume: seed → pause @ hitl → approve → sent → END; và reject → loop về copywriter. |

---

## BƯỚC 2 — State Schema

Chỉ có **một** state schema duy nhất: `GraphState` trong `graph/state.py`. Toàn bộ multi-agent dùng chung **một shared state** (không có subgraph state riêng).

```python
class GraphState(TypedDict, total=False):   # total=False → mọi field optional
    # ── Metadata luồng ──
    workflow_id: str
    thread_id: str
    current_node: AgentNodeName              # Literal[18 tên node]
    pipeline_status: PipelineStatusName      # Literal[13 trạng thái pipeline]
    segment_key: str

    # ── Namespace mỗi Agent ghi (dict tự do, merge thủ công) ──
    discovery:  dict[str, Any]   # Senses ghi: company_name, contact_channel, pain_points_raw...
    profile:    dict[str, Any]   # Profiler ghi: fit_score, subscores, recommended_case_study_id...
    outreach:   dict[str, Any]   # Copywriter ghi: subject_line, pitch_mail_draft, revision_count...
    approvals:  dict[str, Any]   # HITL ghi: mail_status, mail_reviewer_notes, proposal_status...
    proposal:   dict[str, Any]
    execution:  dict[str, Any]   # Outbound ghi: message_id, delivery, customer_response...
    grounding:  dict[str, Any]   # Critic ghi: claims, violations, grounded
    critic:     dict[str, Any]   # Critic ghi: keigo_score, gate_status, confidence
    autonomy:   dict[str, Any]   # Critic ghi: risk_tier, decision_mode, audit_sampled
    engagement: dict[str, Any]   # Outbound/followup ghi: sequence_step, touches, next_followup_at
    conversation: dict[str, Any] # SDR ghi: intent[], thread[], booking_status
    compliance: dict[str, Any]   # Compliance ghi: suppression_hit, opt_out_token, send_idempotency_key

    # ── Reducer APPEND ──
    errors: Annotated[list[dict[str, Any]], operator.add]
    events: Annotated[list[dict[str, Any]], operator.add]

    # ── Internal (điều khiển routing, không xuất API) ──
    mode: str                    # from_profile_seed | from_listing | manual_discovery
    profile_seed: dict[str, Any]
    raw_listing: dict[str, Any]
    duplicate: bool
```

### Reducers được dùng

| Field | Reducer | Hành vi |
|---|---|---|
| `events`, `errors` | `Annotated[list, operator.add]` | **Append** — mỗi node trả về `events: [...]`, LangGraph nối thêm thay vì ghi đè. Đây là backbone của SSE streaming. |
| Tất cả namespace còn lại (`discovery`, `profile`, ...) | **Không reducer** (mặc định = ghi đè cả key) | Mỗi node tự `{**state.get("x", {}), ...}` rồi return → **merge thủ công trong node**, LangGraph thay nguyên giá trị key đó. |

> ⚠️ Đáng chú ý: **không dùng `add_messages`**. Hệ thống này KHÔNG theo mô hình "chat messages" của LangGraph mà theo mô hình **state-machine pipeline** (mỗi node là một stage nghiệp vụ ghi vào namespace riêng). `conversation.thread` đóng vai trò "messages" nhưng được quản lý thủ công, không qua `add_messages`.

### Vì sao thiết kế như vậy?

1. **Namespace per-agent + ghi đè**: tránh xung đột ghi giữa các agent (mỗi agent "sở hữu" một key). Vì pipeline gần như **tuần tự**, hai node hiếm khi ghi cùng key cùng lúc → merge thủ công đủ an toàn và dễ debug. Snapshot ánh xạ 1-1 với `workflows.state_snapshot` (JSONB) và `frontend/types/workflow.ts`.
2. **`operator.add` chỉ cho `events`/`errors`**: đây là 2 thứ *cộng dồn theo thời gian* và được nhiều node ghi → cần append. `events` được runner đọc theo slice `[prev_event_count:]` để fan-out SSE incremental (xem `workflow_service._sync_and_publish`).
3. **`total=False`**: state khởi tạo tối thiểu (chỉ `workflow_id`, `discovery`, `events`, `errors`), các namespace xuất hiện dần khi node chạy → giảm coupling.
4. **Enum bằng `Literal`**: ràng buộc compile-time khớp với Postgres enum (`pipeline_status`, `agent_node`) để upsert không lỗi cast.

---

## BƯỚC 3 — Graph Architecture

Một graph duy nhất: `build_outbound_graph(checkpointer, phase)` — **"Outbound B2B Sales Flow v2.6"**. Không có subgraph (các "agent" là node phẳng trong cùng một graph). `senses_batch.py` là một **pre-pipeline** chạy ngoài graph, mỗi lead sống sót mới `ainvoke` graph.

### Sơ đồ luồng (tuyến tính hóa cho dễ đọc — P2 đầy đủ)

```
ENTRY → ingest_lead
          │ route_ingest:  (mode=from_profile_seed | có profile_seed) ? → profiler
          │                                          else            → senses_structurer
          ▼
   senses_structurer
          │ route_after_discovery:
          │   company_name rỗng/"不明"            → archive ─────────────► END
          │   duplicate==True                    → END
          │   lead_temperature ∈ {hot,warm}      → profiler
          │   else                               → cold_pool ───────────► END
          ▼
      profiler
          │ route_after_profiler (fit_score):
          │   ≥60  → keigo_copywriter
          │   40–59→ nurture_pool ──────────────────────────────────────► END
          │   <40  → archive ──────────────────────────────────────────► END
          ▼
  keigo_copywriter  ◀───────────────────────────┐ (Self-Refine / follow-up touch)
          │ (normal edge)                        │
          ▼                                       │
     critic_gate                                  │
          │ route_after_critic:                   │
          │   block & revision<3   → keigo_copywriter (sửa lại)
          │   block & revision≥3   → human_escalation ──────────────────► END
          │   needs_human          → hitl_mail_gate (★INTERRUPT #1)
          │   pass                 → compliance_guard
          ▼
   hitl_mail_gate  ★ interrupt_before — PAUSE chờ người duyệt
          │ route_after_hitl_mail:
          │   approved | edited            → compliance_guard
          │   rejected & revision<3        → keigo_copywriter (Self-Refine)
          │   rejected & revision≥3        → human_escalation ───────────► END
          │   pending                      → hitl_mail_gate (vẫn pause)
          ▼
  compliance_guard
          │ route_after_compliance:
          │   suppression_hit | thiếu footer → human_escalation ─────────► END
          │   else                            → outbound_sender
          ▼
  outbound_sender
          │  [P1] → END
          │  [P2] → wait_response
          ▼
    wait_response  ★ interrupt (P2)
          │ route_after_wait_response:
          │   có customer_response (≠no_reply) → conversation_handler
          │   còn touch & chưa stop            → followup_scheduler → keigo_copywriter
          │   else                             → END
          ▼
 conversation_handler
          │ route_after_conversation:
          │   booking confirmed | "interested" → pitch_architect
          │   "decline"                        → archive ────────────────► END
          │   else                             → hitl_mail_gate
          ▼
   pitch_architect → hitl_proposal_gate ★ interrupt #2
          │ route_after_proposal_hitl:
          │   approved → notify_closer → END
          │   rejected → pitch_architect (làm lại)
          │   pending  → hitl_proposal_gate (pause)
          ▼
        END
```

### Entry / Exit
- **Entry point**: `ingest_lead` (`g.set_entry_point`).
- **Exit (`END`)**: `cold_pool`, `nurture_pool`, `archive`, `human_escalation`, và `outbound_sender` (P1) hoặc `notify_closer` / `wait_response→END` (P2).
- **Điểm interrupt (`interrupt_before`)**: P1 = `[hitl_mail_gate]`; P2 = `+ [hitl_proposal_gate, wait_response]`.

### Phase-aware (điểm thiết kế quan trọng)

```python
if phase >= 2:
    g.add_edge("outbound_sender", "wait_response")      # mở vòng theo dõi reply
    ...
    interrupt_before += ["hitl_proposal_gate", "wait_response"]
else:  # P1 (MVP / Demo)
    g.add_edge("outbound_sender", END)                  # gửi xong là kết thúc
    for terminal in (wait_response, followup_scheduler, conversation_handler,
                     pitch_architect, hitl_proposal_gate, notify_closer):
        g.add_edge(terminal, END)                       # các node P2 thành terminal an toàn
```

→ Cùng một code graph chạy được cả MVP (P1) lẫn full lifecycle (P2) chỉ bằng `settings.graph_phase`.

---

## BƯỚC 4 — Agent Logic (chi tiết từng node có LLM)

Bảng routing model (`llm/routing.py`):

| Agent key | Model tier | effort | max_tokens |
|---|---|---|---|
| `senses` | Haiku | low | 1024 |
| `profiler` | Sonnet | medium | 2048 |
| `keigo_copywriter` | **Opus** | medium | 2048 |
| `critic_keigo_judge` | Sonnet | low | 1024 |
| `critic_grounding` | Haiku | low | 1024 |
| `sdr_classify` | Haiku | low | 1024 |
| `sdr_reply` / `followup` | Sonnet | medium | 2048 |
| `pitch_architect` | Sonnet | medium | 4096 |
| `planner` | Opus | high | 4096 |
| *(default)* | Haiku | low | 1024 |

> Model IDs (config): `anthropic.claude-opus-4-8`, `anthropic.claude-sonnet-4-6`, `anthropic.claude-haiku-4-5`. Claude 4.x → **không** dùng `temperature`, điều khiển bằng `output_config.effort`.

### 4.1 `profiler`
- **Model**: Sonnet, effort medium. Có **graceful fallback**: nếu không có AWS creds (`_llm_available()` false) → chỉ heuristic rubric.
- **Persona/prompt**: *"あなたは Sample Co の Profiler です... fit_score(0-100) と recommended_case_study_id を rubric に基づき判定。捏造禁止。JSONのみ。"* (cấm bịa, chỉ JSON).
- **Tools**: MCP `japan-corp-api.lookup_corporate_registry` (gBizINFO) qua `call_mcp_tool`; `rag.pick_case_study`.
- **Structured output**: schema ép `{fit_score:int, recommended_case_study_id:enum, profile_rationale:str}`.
- **Điều kiện thoát**: không có vòng lặp — chạy 1 lần. LLM chỉ **refine** kết quả heuristic; lỗi LLM → giữ heuristic. Routing kế: fit≥60→keigo, 40–59→nurture, <40→archive.

### 4.2 `keigo_copywriter` (agent trung tâm)
- **Model**: **Opus**, effort medium.
- **System prompt**: ghép động từ `prompt_repo`: `prompts.keigo.system_v1` + tone appendix (`tone_kyoto` / `tone_tokyo`) + block Case Study (RAG) + rule cứng (chỉ dùng ROI trong catalog, cấm bịa, CTA=1, đề xuất 無償PoC, です・ます調, chữ ký `{{sender_name}}`).
- **Tools/RAG**: `get_case_study(cs_id)`, `rag_search_case_studies(...)` (pgvector + fallback).
- **Structured output**: `_OUTREACH_SCHEMA` (subject_line, pitch_mail_draft, tone_profile, referenced_case_study_id, copywriter_rationale).
- **Self-Refine**: nếu có `approvals.mail_reviewer_notes` (từ critic hoặc người reject) → `revision_count += 1`, prepend hướng dẫn sửa + previous_draft vào user prompt.
- **Follow-up angle**: nếu `engagement.sequence_step > 1` → chèn "góc tiếp cận" để không lặp nội dung.
- **Điều kiện thoát vòng lặp**: vòng `keigo → critic → (block) → keigo` bị chặn bởi `MAX_REVISIONS = 3`; quá 3 lần → `human_escalation`.

### 4.3 `critic_gate` (gác cổng autonomy)
- **2 tầng QA**: (1) **grounding** deterministic — `_roi_grounding` so % trong body với `roi_metrics` catalog → `roi_mismatch`; (2) **Keigo QA** — rule cứng (`_FORBIDDEN`: 必ず/100%/絶対/保証します...) + soft issues (length, tone_structure, cta_weak, missing_signature, language_mix) + **LLM judge** (`critic_keigo_judge`, Sonnet) chấm `keigo_score 0-100`.
- **Persona LLM judge**: *"あなたは日本語ビジネスメールの敬語審査員です... 0-100で採点... JSONのみ。"*
- **Quyết định gate**: `block` (có hard violation hoặc keigo_score<70) / `needs_human` / `pass`. Có `risk_tier`, `confidence`, `audit_sampled` (sampling 10%).
- ⚠️ **P1 hard-code**: `decision_mode = "human"` → thực tế **luôn** ra `needs_human` (trừ khi block). "Auto-send" (`pass`) chưa bao giờ kích hoạt ở P1.
- Khi `block`: nạp violations vào `approvals.mail_reviewer_notes` → kích Self-Refine.

### 4.4 `conversation_handler` (SDR, P2)
- **Phân loại intent đa nhãn**: keyword deterministic (`_INTENT_KW`) + LLM (`sdr_classify`, Haiku) khi có creds.
- **Safety**: intent `pricing_question`/`objection` luôn cần người → route về `hitl_mail_gate`.
- **Booking**: `interested` & không nhạy cảm → đề xuất 3 slot.
- Reply draft tái dùng namespace `outreach` để đi qua critic/HITL.

### Node KHÔNG dùng LLM
`ingest_lead`, `senses_structurer`, `hitl_mail_gate`, `compliance_guard`, `outbound_sender`, `wait_response`, `followup_scheduler`, các pool/terminal — đều thuần Python (deterministic), tăng độ tin cậy & giảm cost.

---

## BƯỚC 5 — Tools

Hệ thống có **2 lớp tool**: (A) **MCP tools** (process ngoài, qua stdio) và (B) **internal tools** (hàm Python in-process). Lưu ý: tool **không** bind kiểu `llm.bind_tools()` — node tự gọi tool rồi đưa kết quả vào prompt (pattern "orchestrator gọi tool thủ công").

### A. MCP tools

#### `japan-corp-api.search_houjin_directory`
- **Input**: `kind, pref_name, city_name, name, address, page`.
- **Output**: `{companies:[{company_name, address, corporate_number, directory_url}], has_more}`.
- **Side effect**: HTTP GET houjin.info (web scrape HTML), rate-limited.
- **Error handling**: best-effort parse; lỗi → `call_mcp_tool` trả `{"error": ...}` (không raise).

#### `japan-corp-api.lookup_corporate_registry`
- **Input**: `{corporate_number}`. **Output**: `{found, capital_yen, industry_label, employee_count_est, ...}`.
- **Side effect**: gọi gBizINFO API (cần `GBIZINFO_API_TOKEN`). Thiếu token → degrade (trả rỗng).

#### `japan-corp-api.find_company_homepage`
- **Input**: `{company_name, address, corporate_number}`. **Output**: `{homepage_url}`.
- **Side effect**: gBizINFO website field → Google CSE fallback; lọc `_BLOCKLIST` (SNS/map/directory).

#### `scraper.crawl_corporate_site`
- **Input**: `{base_url}`. **Output**: `{emails:[], signals:{}}`.
- **Side effect**: HTTP crawl + parse BeautifulSoup. Loại asset (.png/.css/.js...).

> **MCP transport**: `mcp_client.call_mcp_tool` **spawn process mới mỗi lần gọi** (stdio child: spawn → initialize → call_tool → đóng). Đơn giản, đúng cho volume P1 nhưng tốn overhead (xem Bước 8).

### B. Internal tools (in-process)

#### `send_outbound_email` (`smtp_sender.py`)
- **Input**: `to_email, subject, body, workflow_id, corporate_number, idempotency_key, opt_out_token, in_reply_to?`.
- **Output**: `{message_id, sent_real, deduped, error}`.
- **Side effect**: (1) đọc `send_log` để **idempotent** (key đã `sent` → no-op trả message_id cũ); (2) SMTP Titan SSL:465 nếu có creds, else **MOCK**; (3) chèn footer 特電法 + header `List-Unsubscribe`; (4) INSERT `send_log` (cả mock) `ON CONFLICT DO NOTHING`.
- **Error handling**: bắt exception SMTP → ghi `status='error'`, không raise (luồng graph tiếp tục với `send_error`).

#### `check_suppression` (`suppression.py`)
- **Input**: `corporate_number, company_name`. **Output**: `{suppressed:bool, reason}`. **Side effect**: SELECT `suppression_list`.

#### `rag_search_case_studies` (`rag.py`)
- **Input**: `query, pain_keywords, top_k, filter_case_study_id`. **Output**: `{chunks:[{case_study_id, chunk_key, content, similarity}]}`.
- **Side effect**: `embed_text` (Bedrock Titan) → SQL function pgvector `search_case_study_chunks`; rỗng/thiếu embedding → fallback fetch theo CS id.

#### `dedupe_leads`, `prefilter_tier1/2`, `discover_contact`
- Deterministic; side effect chính là R/W `lead_dedupe_index` (dedupe). Error handling: trả tuple `(passed, reason)` thay vì raise.

#### `record_cost` (`cost.py`)
- **Side effect**: INSERT `node_traces` + upsert `cost_daily_rollup`. **Error handling**: `try/except` nuốt lỗi — *"cost tracking không được chặn luồng chính"*.

---

## BƯỚC 6 — Memory & Persistence

### Checkpointer
- **Loại**: `langgraph.checkpoint.postgres.aio.AsyncPostgresSaver` (production) — `runtime.py`. Test dùng `MemorySaver`.
- **Cấu hình**:
  ```python
  self._saver_cm = AsyncPostgresSaver.from_conn_string(settings.checkpointer_dsn)
  self.saver = await self._saver_cm.__aenter__()
  await self.saver.setup()                              # tạo bảng checkpoint
  self.graph = build_outbound_graph(self.saver, settings.graph_phase)
  ```
  `checkpointer_dsn` = `database_url` đã bỏ `+asyncpg` (psycopg dùng DSN khác driver app). Saver mở 1 lần lúc startup, đóng lúc shutdown (theo FastAPI lifespan).

### Thread management
- **1 workflow = 1 `thread_id` = `workflow_id` (UUID)**. Config: `{"configurable": {"thread_id": workflow_id}}` (`workflow_service._config`).
- Spawn: `create_from_seed` sinh UUID → `graph.ainvoke(initial, config)` → graph chạy tới interrupt.
- Resume HITL: `aupdate_state(config, patch)` (ghi quyết định) → `ainvoke(None, config)` (chạy tiếp từ checkpoint).
- Follow-up cron: `dispatch_followups` query `workflows` tìm thread `wait_response` tới hạn → `ainvoke(None, config)` resume.

### Reset hay persist?
- **Persist hoàn toàn giữa các lần resume**: nhờ checkpointer Postgres, state của mỗi thread sống xuyên restart app. HITL pause có thể kéo dài hàng giờ/ngày, resume vẫn đúng ngữ cảnh.
- **Không reset trong vòng đời 1 workflow**: state chỉ append/merge, không xóa.
- **Mỗi conversation (lead) độc lập**: khác `thread_id` → state hoàn toàn cô lập, không chia sẻ memory chéo lead.
- **Lớp denormalize thứ 2**: ngoài checkpoint, runner còn upsert bảng `workflows` (hot fields + `state_snapshot` JSONB) để API/Dashboard query nhanh mà không cần load checkpoint — đây là "read model" song song.

---

## BƯỚC 7 — Multi-Agent Coordination

### Có bao nhiêu agent?
**18 node**, trong đó **~5 node thực sự gọi LLM** (profiler, keigo_copywriter, critic_gate/keigo_judge, conversation_handler, [P2] pitch_architect/planner). Còn lại là node deterministic (gate, compliance, sender, pools).

### Pattern: **Sequential State-Machine** (không phải Supervisor/Network)
- Đây **không** có node "supervisor" điều phối động bằng LLM. Thay vào đó là **graph tĩnh hướng cạnh điều kiện** (deterministic routing functions trong `edges/routing.py`). Mỗi agent chạy theo thứ tự cố định của pipeline B2B sales, rẽ nhánh bằng giá trị state (fit_score, gate_status, mail_status...).
- Gần với mô hình **"Plan-and-Execute / Pipeline"** hơn là Network. Không có agent nào tự chọn agent kế tiếp bằng reasoning — routing nằm ở code.
- **Song song?** Không ở cấp graph (mỗi thread tuần tự). Song song chỉ ở cấp **batch**: `senses_service` spawn nhiều workflow độc lập chạy đồng thời (asyncio tasks).

### Cách các agent giao tiếp
- **Shared state qua namespace** (KHÔNG qua message passing / handoff tool). Agent A ghi `state["profile"]`, agent B đọc `state["profile"]`. Đây là **blackboard pattern**.
- **Không** dùng `Command(goto=...)` hay handoff-tool kiểu swarm; chuyển control hoàn toàn qua conditional edges.
- `events[]` (append reducer) là kênh phụ để **giao tiếp với thế giới ngoài** (SSE → frontend), không phải giữa agent.

### Human-in-the-Loop (có, là tính năng trọng tâm)
- **2 điểm interrupt**: `hitl_mail_gate` (duyệt email trước gửi — P1) và `hitl_proposal_gate` (duyệt proposal — P2), qua cơ chế `interrupt_before` của LangGraph.
- **Luồng**: graph chạy → pause *trước* node gate → runner set `pending_approval` + emit `hitl.requested` (SSE) → người duyệt qua `POST /approvals/{id}` → `aupdate_state` ghi `mail_status` (approved/edited/rejected + reviewer_notes) → `ainvoke(None)` resume → `route_after_hitl_mail` quyết định: approved→compliance, rejected(<3)→copywriter (Self-Refine), rejected→escalation.
- Critic Gate là **"AI reviewer" tầng trước HITL**: tự chặn mail bịa/cấm trước khi tốn công người.

```
ainvoke(seed) ─▶ [chạy tới] interrupt_before=hitl_mail_gate ─▶ PAUSE (snap.next=("hitl_mail_gate",))
     │
     ▼  runner: upsert workflows(pending_approval) + SSE hitl.requested
   [người duyệt]  POST /approvals/{wid} {decision, notes}
     │
     ▼  aupdate_state(approvals) ─▶ ainvoke(None) ─▶ resume ─▶ route_after_hitl_mail ─▶ ...
```

---

## BƯỚC 8 — Điểm mạnh & Cải tiến

### ✅ Làm tốt

1. **Tách bạch routing khỏi node**: toàn bộ logic rẽ nhánh gom vào `edges/routing.py`, thuần dict, dễ test/đọc. Node chỉ lo nghiệp vụ.
2. **Graceful degradation xuyên suốt**: mọi LLM/MCP/SMTP đều có fallback (template, heuristic, mock) → chạy được local không cần AWS/DB đầy đủ. Đây là điểm trưởng thành hiếm thấy.
3. **HITL + Critic Gate 2 tầng**: chống bịa ROI (grounding deterministic) trước khi tốn LLM/người; Self-Refine có trần `MAX_REVISIONS` chống vòng lặp vô hạn.
4. **Idempotency & compliance nghiêm túc**: `send_log` idempotency key, footer 特電法, List-Unsubscribe, opt-out token, suppression list — chuẩn pháp lý outbound JP.
5. **Phase-aware graph**: cùng codebase phục vụ MVP và full lifecycle qua 1 cờ config.
6. **Cost governance**: ghi `node_traces`/`cost_daily_rollup` + circuit breaker ngân sách chặn scan khi chạm trần.
7. **Read model song song**: denormalize `workflows` để API nhanh, không phụ thuộc load checkpoint.

### ⚠️ Điểm có thể cải thiện

1. **MCP spawn-per-call**: `call_mcp_tool` khởi tạo process MCP **mỗi lần gọi** → overhead lớn khi batch (mỗi lead gọi nhiều tool × 50 lead). Comment đã thừa nhận "persistent session là tối ưu Phase sau".
2. **Merge namespace thủ công, không reducer**: dễ lỗi *race* nếu sau này có node chạy song song ghi cùng key (LangGraph sẽ ghi đè không xác định). Hiện an toàn nhờ tuần tự, nhưng giòn khi mở rộng.
3. **`critic_gate` tính trùng**: `risk_tier`, `confidence`, `decision_mode` được tính 2 lần (trong block `if` rồi lại tính lại bên dưới) — thừa và dễ lệch logic. `decision_mode` hard-code `"human"` khiến nhánh `pass`/auto-send là **dead code** ở P1.
4. **Bảo mật grounding chưa khép kín**: chỉ check ROI bằng % regex; claim phi-số (tên khách hàng, tính năng bịa) chưa được verify ở tầng deterministic (phụ thuộc LLM judge khi có creds).
5. **`handle_inbound_reply` hard-code `customer_response="interested"`**: mọi reply đều coi là interested → sai khi reply là từ chối/OOO.
6. **Web scraping selector giòn**: houjin.info parse HTML best-effort, dễ vỡ khi DOM đổi; không thấy retry/backoff rõ ràng ở client.
7. **Thiếu validation độ dài/kiểu cho `state_snapshot`** khi serialize `default=str` — có thể nuốt lỗi kiểu dữ liệu âm thầm.

### 🔧 Gợi ý cụ thể (kèm code)

**(a) MCP persistent session pool** — tránh spawn mỗi call:

```python
# tools/mcp_client.py — giữ session sống theo server, tái dùng
class MCPSessionPool:
    def __init__(self):
        self._sessions: dict[str, ClientSession] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def call(self, server: str, tool: str, args: dict) -> dict:
        lock = self._locks.setdefault(server, asyncio.Lock())
        async with lock:                       # serialize trên 1 session/server
            session = self._sessions.get(server)
            if session is None:
                session = await self._open(server)   # spawn 1 lần, cache
                self._sessions[server] = session
            result = await session.call_tool(tool, args)
        return _parse(result)
# → giảm hàng trăm ms/lead khi batch 50 lead × nhiều tool.
```

**(b) Dùng reducer cho namespace hay-ghi-đồng-thời** thay vì merge tay, để an toàn khi mở rộng song song:

```python
# state.py — reducer merge shallow, idempotent, tránh mất key khi 2 node cùng ghi
def merge_dict(left: dict, right: dict) -> dict:
    return {**(left or {}), **(right or {})}

class GraphState(TypedDict, total=False):
    engagement: Annotated[dict[str, Any], merge_dict]   # field nhiều node đụng
    # node chỉ cần return {"engagement": {"sequence_step": n}} — không cần {**state[...]}
```

**(c) Dọn `critic_gate` — tính 1 lần, bỏ dead code**:

```python
risk_tier = _risk_tier(profile, cs_id)
confidence = round(0.4 + (0.3 if grounded else 0.0) + 0.3 * (keigo_score / 100), 3)
hard = bool(grounding_violations or rule_violations)

if hard or keigo_score < _KEIGO_BLOCK_SCORE:
    gate_status = "block"
elif risk_tier == "high" or confidence < (settings.autonomy_tau_auto or 0.85):
    gate_status = "needs_human"
else:
    # khi learning-flywheel (P2) cấp trust history → cho phép auto
    gate_status = "pass" if settings.autonomy_allow_auto else "needs_human"
decision_mode = "auto" if gate_status == "pass" else "human"
```

**(d) Phân loại reply thật trong `handle_inbound_reply`** thay vì hard-code interested:

```python
intents = await _llm_classify(reply_text) or _classify(reply_text)
resp = ("interested" if "interested" in intents
        else "declined" if "decline" in intents
        else "replied")
patch = {"execution": {**snap.values.get("execution", {}), "customer_response": resp}}
```

---

## ❓ Câu hỏi cho team (chỗ code chưa rõ ý định)

1. **Critic auto-send**: `decision_mode` đang hard-code `"human"` ở P1 (nhánh `pass`/auto-send không bao giờ chạy). Đây là *chủ đích an toàn cho MVP* hay là **TODO chưa nối** với learning-flywheel (trust segment) ở P2? Có cờ config nào dự kiến bật auto chưa?
2. **`segment_key` và `planner`**: state có field `segment_key`, routing có model cho `planner` (Opus, high) nhưng **không thấy node `planner` đăng ký trong graph**. Planner sẽ là node mới hay đã bị gỡ?
3. **MCP persistent vs spawn**: spawn-per-call là quyết định tạm thời cho P1 — có ràng buộc gì (stateless server? đa tiến trình?) khiến chưa thể dùng session pool ngay không?
4. **`raw_listing` vs `discovery`**: `senses_structurer` đọc `raw_listing` để bù field, nhưng `senses_batch` lại build sẵn `discovery` rồi spawn. Khi nào `raw_listing` thực sự được set (path nào)?
5. **`wait_response` timeout**: 14 ngày timeout (`WAIT_RESPONSE_TIMEOUT_DAYS`) được enforce ở đâu — cron `dispatch_followups`, hay chưa có cơ chế nào enforce?
