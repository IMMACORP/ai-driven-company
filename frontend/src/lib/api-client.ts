/**
 * Typed fetch wrapper cho FastAPI backend.
 *
 * M0: helper cơ bản (apiFetch + getHealth). Khi backend export `openapi.json`,
 * chạy `npm run generate:api` để sinh `src/types/api.generated.ts` rồi gắn type
 * vào từng call ([06-agent-api-contract.md § Frontend type generation]).
 */

import type { WorkflowSummary, CompanySummary, CompanyDetail } from "@/types/workflow";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "/api/v1";
// Origin cho /health — rỗng khi dùng relative URL (cùng domain nginx)
const API_ORIGIN = API_URL.startsWith("http") ? API_URL.replace(/\/api\/v1\/?$/, "") : "";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// ── Loading overlay: theo dõi số request đang chờ ─────────────────────────
// Mỗi mutation (POST/PUT/DELETE…) tăng bộ đếm; overlay toàn màn hình hiển thị
// khi count > 0. Đọc GET đã có skeleton nên mặc định không tính vào đây.
type InFlightListener = (count: number) => void;
let inFlight = 0;
const inFlightListeners = new Set<InFlightListener>();

function emitInFlight() {
  for (const l of inFlightListeners) l(inFlight);
}

/** Đăng ký nhận số request đang chờ (dùng cho <LoadingOverlay>). Trả về hàm huỷ. */
export function subscribeInFlight(listener: InFlightListener): () => void {
  inFlightListeners.add(listener);
  listener(inFlight);
  return () => {
    inFlightListeners.delete(listener);
  };
}

export interface ApiFetchInit extends RequestInit {
  /** Bỏ qua loading overlay toàn màn hình (poll nền, hoặc call đã có UI loading riêng). */
  silent?: boolean;
}

export async function apiFetch<T>(path: string, init?: ApiFetchInit): Promise<T> {
  const { silent, ...reqInit } = init ?? {};
  // Mọi request đều tính vào overlay, trừ khi call yêu cầu `silent`
  // (poll nền / refresh SSE — tránh overlay nháy liên tục).
  const track = !silent;
  if (track) {
    inFlight += 1;
    emitInFlight();
  }
  try {
    const res = await fetch(`${API_URL}${path}`, {
      ...reqInit,
      credentials: "include", // gửi session cookie (same-origin qua proxy)
      headers: {
        "Content-Type": "application/json",
        ...(reqInit.headers ?? {}),
      },
    });
    if (!res.ok) {
      // Session hết hạn / chưa đăng nhập → về /login (trừ chính các call /auth/*).
      if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth")) {
        if (window.location.pathname !== "/login") {
          window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
        }
      }
      let code = "UNKNOWN";
      let message = res.statusText;
      try {
        const body = await res.json();
        // Custom error nằm ở top-level `error` hoặc bọc trong FastAPI `detail`.
        const err = body?.error ?? body?.detail?.error;
        code = err?.code ?? code;
        message =
          err?.message ??
          (typeof body?.detail === "string" ? body.detail : message);
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(res.status, code, message);
    }
    return res.json() as Promise<T>;
  } finally {
    if (track) {
      inFlight = Math.max(0, inFlight - 1);
      emitInFlight();
    }
  }
}

export interface HealthResponse {
  status: string;
  env: string;
}

/** Liveness probe — gọi /health (ngoài /api/v1). */
export async function getHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_ORIGIN}/health`, { cache: "no-store" });
  if (!res.ok) throw new ApiError(res.status, "HEALTH_FAILED", res.statusText);
  return res.json();
}

// ── Workflows & Approvals (M1) ───────────────────────────────────────────

/** Việc backend đang chạy NỀN sau khi reviewer bấm duyệt/từ chối (null = rảnh). */
export type ProcessingStatus = "rewriting" | "sending" | "failed";

export interface ApprovalQueueItem {
  workflow_id: string;
  approval_type: "mail" | "proposal";
  company_name: string;
  /** Email sẽ gửi tới: override reviewer → discovery → email công ty. */
  contact_email?: string | null;
  has_email: boolean;
  processing_status?: ProcessingStatus | null;
  processing_started_at?: string | null;
  processing_error?: string | null;
  preview: {
    subject_line?: string;
    pitch_mail_draft?: string;
    copywriter_rationale?: string;
    referenced_case_study_id?: string;
  };
  profile_summary: { industry?: string; fit_score?: number; pain_points_raw?: string[] };
  revision_count: number;
  requested_at: string;
}

export async function listApprovals(
  type: "mail" | "proposal" = "mail",
  status = "pending",
  opts: { silent?: boolean } = {},
): Promise<{ data: ApprovalQueueItem[]; meta: { total: number } }> {
  return apiFetch(`/approvals?type=${type}&status=${status}`, { cache: "no-store", silent: opts.silent } as ApiFetchInit);
}

export async function getWorkflow(workflowId: string): Promise<Record<string, unknown>> {
  return apiFetch(`/workflows/${workflowId}`, { cache: "no-store" } as RequestInit);
}

export interface ListWorkflowsParams {
  limit?: number;
  page?: number;
  status?: string | string[];
  lead_temperature?: string;
  pending_approval?: boolean;
  /** Lọc workflows theo company (dùng cho màn company detail). */
  company_id?: string;
  /** Chỉ workflow chưa đóng (loại pipeline_status='closed'). */
  open?: boolean;
}

export interface ListWorkflowsResponse {
  data: WorkflowSummary[];
  meta: { page: number; limit: number; total: number; has_next: boolean };
}

export async function listWorkflows(params: ListWorkflowsParams | number = {}): Promise<ListWorkflowsResponse> {
  const p: ListWorkflowsParams = typeof params === "number" ? { limit: params } : params;
  const sp = new URLSearchParams();
  if (p.limit != null) sp.set("limit", String(p.limit));
  if (p.page != null) sp.set("page", String(p.page));
  if (p.status) {
    const s = Array.isArray(p.status) ? p.status.join(",") : p.status;
    if (s) sp.set("status", s);
  }
  if (p.lead_temperature) sp.set("lead_temperature", p.lead_temperature);
  if (p.pending_approval) sp.set("pending_approval", "true");
  if (p.company_id) sp.set("company_id", p.company_id);
  if (p.open) sp.set("open", "true");
  const q = sp.toString();
  return apiFetch(`/workflows${q ? `?${q}` : ""}`, { cache: "no-store" } as RequestInit);
}

// ── Companies (thực thể độc lập, gộp nhiều workflows) ────────────────────

export interface ListCompaniesParams {
  limit?: number;
  page?: number;
  lead_temperature?: string;
  /** Poll nền (không bật overlay loading toàn cục). */
  silent?: boolean;
}

export interface ListCompaniesResponse {
  data: CompanySummary[];
  meta: { page: number; limit: number; total: number; has_next: boolean };
}

export async function listCompanies(params: ListCompaniesParams = {}): Promise<ListCompaniesResponse> {
  const sp = new URLSearchParams();
  if (params.limit != null) sp.set("limit", String(params.limit));
  if (params.page != null) sp.set("page", String(params.page));
  if (params.lead_temperature) sp.set("lead_temperature", params.lead_temperature);
  const q = sp.toString();
  return apiFetch(`/companies${q ? `?${q}` : ""}`, {
    cache: "no-store",
    silent: params.silent,
  } as ApiFetchInit);
}

export async function getCompany(companyId: string): Promise<CompanyDetail> {
  return apiFetch(`/companies/${companyId}`, { cache: "no-store" } as RequestInit);
}

/** Field sửa tay ở màn chi tiết công ty (mọi field optional — chỉ gửi field thay đổi). */
export type CompanyUpdate = Partial<
  Pick<
    CompanyDetail,
    | "company_name"
    | "corporate_number"
    | "address"
    | "industry"
    | "contact_email"
    | "budget"
    | "timing"
    | "employee_count"
    | "founded_year"
    | "fit_score"
    | "lead_temperature"
    | "pain_points"
    | "website"
    | "linkedin_url"
    | "ai_readiness_score"
    | "dx_maturity"
    | "recommended_service"
    | "last_news"
    | "followup_status"
    | "next_action"
    | "meeting_probability"
  >
>;

/** Cập nhật thông tin công ty (sửa tay) → trả về chi tiết sau cập nhật. */
export async function updateCompany(companyId: string, patch: CompanyUpdate): Promise<CompanyDetail> {
  return apiFetch(`/companies/${companyId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

/** Điều tra (enrich) các company được chọn → chạy nền, cập nhật record company. */
export async function investigateCompanies(
  companyIds: string[],
): Promise<{ queued: number; company_ids: string[] }> {
  return apiFetch(`/companies/investigate`, {
    method: "POST",
    body: JSON.stringify({ company_ids: companyIds }),
  });
}

/** Tạo workflow outbound cho các company được chọn (dùng data đã điều tra) → chạy nền. */
export async function createWorkflowsFromCompanies(
  companyIds: string[],
): Promise<{ queued: number }> {
  return apiFetch(`/companies/create-workflows`, {
    method: "POST",
    body: JSON.stringify({ company_ids: companyIds }),
  });
}

/** Quota search còn lại (Tavily free) — hiển thị ở màn companies. */
export interface SearchQuota {
  provider: "tavily" | "google_cse" | "duckduckgo" | null;
  /** false (vd nhánh demo) → web search tắt → FE ẩn vùng đếm quota. */
  enabled?: boolean;
  plan: string | null;
  used: number | null;
  limit: number | null;
  remaining: number | null;
  error: string | null;
  /** Trả từ cache server (Tavily /usage bị rate-limit → không gọi mỗi lần). */
  cached?: boolean;
  /** Cache cũ do lần refetch bị 429/lỗi → số có thể chưa mới nhất. */
  stale?: boolean;
}

export async function getSearchQuota(opts: { silent?: boolean; force?: boolean } = {}): Promise<SearchQuota> {
  return apiFetch(`/companies/search-quota${opts.force ? "?force=true" : ""}`, {
    cache: "no-store",
    silent: opts.silent,
  } as ApiFetchInit);
}

/** Mở lại workflow đã gửi về cổng duyệt mail để sửa + gửi lại. */
export async function reopenMailForResend(workflowId: string) {
  return apiFetch<{ workflow_id: string; status: string; next_node?: string; pipeline_status?: string }>(
    `/workflows/${workflowId}/reopen-mail`,
    { method: "POST" },
  );
}

/** Đóng thủ công 1 workflow → pipeline_status='closed'. */
export async function closeWorkflow(workflowId: string) {
  return apiFetch<{ workflow_id: string; status: string; company_name?: string }>(
    `/workflows/${workflowId}/close`,
    { method: "POST" },
  );
}

export async function getGraphHistory(workflowId: string) {
  return apiFetch<Record<string, any>>(`/workflows/${workflowId}/graph-history`, { cache: "no-store" } as RequestInit);
}

export interface ApprovalSubmit {
  approval_type: "mail" | "proposal";
  decision: "approved" | "rejected" | "edited";
  mail_reviewer_notes?: string;
  reject_reasons?: string[];
  edited_content?: { subject_line?: string; pitch_mail_draft?: string; contact_email?: string };
  approval_version?: number;
}

export async function submitApproval(workflowId: string, body: ApprovalSubmit) {
  return apiFetch(`/approvals/${workflowId}`, {
    method: "POST",
    headers: { "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify(body),
  });
}

// ── Dashboard & Knowledge (M6) ──────────────────────────────────────────

export async function getKpi(opts: { silent?: boolean } = {}) {
  return apiFetch<Record<string, any>>(`/dashboard/kpi`, { cache: "no-store", silent: opts.silent } as ApiFetchInit);
}
export async function getAgentStats(opts: { silent?: boolean } = {}) {
  return apiFetch<Record<string, any>>(`/dashboard/agent-stats`, { cache: "no-store", silent: opts.silent } as ApiFetchInit);
}
export async function getAutonomy(opts: { silent?: boolean } = {}) {
  return apiFetch<Record<string, any>>(`/dashboard/autonomy`, { cache: "no-store", silent: opts.silent } as ApiFetchInit);
}
export async function getObservability(opts: { silent?: boolean } = {}) {
  return apiFetch<Record<string, any>>(`/dashboard/observability`, { cache: "no-store", silent: opts.silent } as ApiFetchInit);
}

export async function getRuntimeSettings() {
  return apiFetch<{ adaptive_thinking: boolean }>(`/dashboard/runtime-settings`, { cache: "no-store" } as RequestInit);
}

export async function setRuntimeSettings(body: { adaptive_thinking: boolean }) {
  return apiFetch<{ adaptive_thinking: boolean }>(`/dashboard/runtime-settings`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export interface ActivityEntry {
  id: string;
  kind: "agent_event" | "llm_call" | "tool_call";
  at: string | null;
  workflow_id: string | null;
  company_name: string | null;
  agent: string | null;
  event_type: string | null;
  detail: Record<string, unknown>;
  model: string | null;
  tokens_in: number | null;
  tokens_out: number | null;
  cost_jpy: number | null;
  latency_ms: number | null;
}

export interface ListActivityParams {
  agent?: string;
  workflow_id?: string;
  days?: number;
  page?: number;
  limit?: number;
}

export async function listActivity(params: ListActivityParams = {}) {
  const sp = new URLSearchParams();
  if (params.agent) sp.set("agent", params.agent);
  if (params.workflow_id) sp.set("workflow_id", params.workflow_id);
  if (params.days != null) sp.set("days", String(params.days));
  if (params.page != null) sp.set("page", String(params.page));
  if (params.limit != null) sp.set("limit", String(params.limit));
  const q = sp.toString();
  return apiFetch<{ data: ActivityEntry[]; meta: { page: number; limit: number; total: number; has_next: boolean; days: number; agents: string[] } }>(
    `/dashboard/activity${q ? `?${q}` : ""}`,
    { cache: "no-store" } as RequestInit,
  );
}

// ── Audit logs (gộp & phân loại mọi log ứng dụng) ────────────────────────
export type AuditCategory = "workflow" | "approval" | "llm" | "tool" | "email" | "scan" | "api" | "system";
export type AuditLevel = "info" | "success" | "warning" | "error";

export interface AuditEntry {
  id: string;
  category: AuditCategory;
  level: AuditLevel;
  at: string | null;
  event_type: string | null;
  actor: string | null;
  workflow_id: string | null;
  company_name: string | null;
  summary: string | null;
  detail: Record<string, unknown>;
}

export interface ListAuditParams {
  category?: string;
  level?: string;
  q?: string;
  days?: number;
  page?: number;
  limit?: number;
}

export interface ListAuditResponse {
  data: AuditEntry[];
  meta: {
    page: number;
    limit: number;
    total: number;
    has_next: boolean;
    days: number;
    categories: AuditCategory[];
    category_counts: Record<string, number>;
  };
}

export async function listAudit(params: ListAuditParams = {}): Promise<ListAuditResponse> {
  const sp = new URLSearchParams();
  if (params.category) sp.set("category", params.category);
  if (params.level) sp.set("level", params.level);
  if (params.q) sp.set("q", params.q);
  if (params.days != null) sp.set("days", String(params.days));
  if (params.page != null) sp.set("page", String(params.page));
  if (params.limit != null) sp.set("limit", String(params.limit));
  const query = sp.toString();
  return apiFetch(`/dashboard/audit${query ? `?${query}` : ""}`, { cache: "no-store" } as RequestInit);
}

export interface UsageTrace {
  id: number;
  at: string | null;
  workflow_id: string | null;
  company_name: string | null;
  agent: string;
  model: string;
  model_id: string | null;
  tokens_in: number;
  tokens_out: number;
  tokens_total: number;
  cost_jpy: number;
  latency_ms: number | null;
  status: string;
}

export async function getUsage(params: { agent?: string; days?: number; page?: number; limit?: number } = {}) {
  const sp = new URLSearchParams();
  if (params.agent) sp.set("agent", params.agent);
  if (params.days != null) sp.set("days", String(params.days));
  if (params.page != null) sp.set("page", String(params.page));
  if (params.limit != null) sp.set("limit", String(params.limit));
  const q = sp.toString();
  return apiFetch<{
    traces: { data: UsageTrace[]; meta: { page: number; limit: number; total: number; has_next: boolean } };
    summary: { agent: string; model: string; calls: number; tokens_in: number; tokens_out: number; tokens_total: number; cost_jpy: number; avg_latency_ms: number }[];
    totals: { calls: number; tokens_in: number; tokens_out: number; tokens_total: number; cost_jpy: number; avg_latency_ms: number };
    meta: { days: number; agents: string[] };
  }>(`/dashboard/usage${q ? `?${q}` : ""}`, { cache: "no-store" } as RequestInit);
}

export async function getCaseStudies(activeOnly = false) {
  const q = activeOnly ? "?active_only=true" : "";
  return apiFetch<{ data: CaseStudy[] }>(`/knowledge/case-studies${q}`, { cache: "no-store" } as RequestInit);
}

export interface CaseStudy {
  id: string;
  title_ja: string;
  title_vi?: string | null;
  hook_message: string;
  pain_signals?: string[];
  solution_summary: string;
  roi_metrics?: Record<string, unknown>;
  poc_hook: string;
  keigo_hook: string;
  is_active?: boolean;
  created_at?: string | null;
  updated_at?: string | null;
}

export type CaseStudyInput = Omit<CaseStudy, "id" | "created_at" | "updated_at"> & { id?: string };

export function getCaseStudy(id: string) {
  return apiFetch<{ data: CaseStudy }>(`/knowledge/case-studies/${encodeURIComponent(id)}`, {
    cache: "no-store",
  } as RequestInit);
}

export function createCaseStudy(body: CaseStudyInput & { id: string }) {
  return apiFetch<{ data: CaseStudy }>(`/knowledge/case-studies`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function updateCaseStudy(id: string, body: CaseStudyInput) {
  return apiFetch<{ data: CaseStudy }>(`/knowledge/case-studies/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function deleteCaseStudy(id: string) {
  return apiFetch<{ status: string; id: string }>(`/knowledge/case-studies/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

export interface PromptRow {
  prompt_key: string;
  description?: string | null;
  agent_name?: string | null;
  version_label?: string | null;
  content?: string | null;
  max_tokens?: number | null;
}

export async function getPrompts() {
  return apiFetch<{ data: PromptRow[] }>(`/knowledge/prompts`, { cache: "no-store" } as RequestInit);
}
export async function putPrompt(key: string, content: string) {
  // version tự tăng 1 ở server (v1→v2→v3…) — không gửi từ client.
  return apiFetch<{ status: string; version: string; score: number; baseline: number }>(
    `/knowledge/prompts/${encodeURIComponent(key)}`,
    { method: "PUT", body: JSON.stringify({ content }) },
  );
}

// ── Scan Criteria (bộ tiêu chí quét lead — 12-criteria-scan) ──
export interface ScanCriteriaConfig {
  discovery_source: "all" | "gbizinfo" | "houjin" | "web";
  company_size: { employee_min: number | null; employee_max: number | null; weight: number };
  founded: { year_min: number | null; year_max: number | null; prefer_legacy: boolean; weight: number };
  location: { prefectures: string[]; cities: string[]; weight: number };
  domain: { industries: string[]; exclude_industries: string[]; exclude_name_keywords: string[]; weight: number };
  painpoints: { keywords: string[]; predict: boolean; weight: number };
}

export interface ScanCriteriaRow {
  criteria_key: string;
  name: string;
  description?: string | null;
  is_active?: boolean;
  version_label?: string | null;
  config?: ScanCriteriaConfig | null;
  created_at?: string | null;
}

export async function getScanCriteria() {
  return apiFetch<{ data: ScanCriteriaRow[] }>(`/knowledge/scan-criteria`, { cache: "no-store" } as RequestInit);
}

export async function putScanCriteria(
  key: string,
  config: ScanCriteriaConfig,
  meta?: { name?: string; description?: string },
) {
  // version tự tăng 1 ở server (v1→v2→v3…) — không gửi từ client.
  return apiFetch<{ status: string; criteria_key: string; version: string }>(
    `/knowledge/scan-criteria/${encodeURIComponent(key)}`,
    { method: "PUT", body: JSON.stringify({ config, ...meta }) },
  );
}

// ── Agent Console (P1) ──────────────────────────────────────────────────

export interface ProposedAction {
  tool: string;
  args: Record<string, unknown>;
  summary: string;
}

export interface ChatResponse {
  reply: string;
  proposed_action: ProposedAction | null;
  tool_result: Record<string, any> | null;
}

export async function assistantChat(body: {
  message: string;
  history?: { role: string; content: string }[];
  scope_workflow_id?: string | null;
  locale?: string;
}): Promise<ChatResponse> {
  return apiFetch(`/assistant/chat`, { method: "POST", body: JSON.stringify(body), silent: true });
}

export async function assistantConfirm(action: ProposedAction): Promise<{
  status: string;
  tool: string;
  tool_result: Record<string, any>;
}> {
  return apiFetch(`/assistant/confirm`, {
    method: "POST",
    body: JSON.stringify({ tool: action.tool, args: action.args }),
    silent: true,
  });
}

/** Trạng thái job nền (senses scan / excel import): pending|running|completed|failed. */
export interface JobStatus {
  job_id: string;
  status: string;
  platforms: string[];
  /** Bước hiện tại của scan: crawl → investigate → done (null với job cũ). */
  stage: "crawl" | "investigate" | "done" | null;
  leads_found: number;
  /** Scan: số công ty đã tạo/merge từ gBizINFO·houjin. */
  companies_created: number;
  /** Scan: số công ty đã điều tra web xong. */
  companies_investigated: number;
  /** Excel import: số workflow đã tạo (scan không tạo workflow → 0). */
  workflows_spawned: number;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export function getJob(jobId: string, opts: { silent?: boolean } = {}) {
  return apiFetch<JobStatus>(`/agents/senses/scan/${jobId}`, { cache: "no-store", silent: opts.silent } as ApiFetchInit);
}

/** Dừng scan đang chạy (cooperative) — ngừng sweep/spawn thêm, giữ phần đã tạo. */
export function stopScan(jobId: string) {
  return apiFetch<JobStatus & { stopping?: boolean }>(`/agents/senses/scan/${jobId}/stop`, {
    method: "POST",
    silent: true,
  });
}

// ── Auth (login) ─────────────────────────────────────────────────────────

export interface AuthUser {
  username: string;
  display_name?: string | null;
  role?: string | null;
}

/** Đăng nhập — backend set httpOnly session cookie. Ném ApiError(401) nếu sai. */
export async function login(username: string, password: string): Promise<{ user: AuthUser }> {
  return apiFetch(`/auth/login`, { method: "POST", body: JSON.stringify({ username, password }), silent: true });
}

export async function logout(): Promise<{ status: string }> {
  return apiFetch(`/auth/logout`, { method: "POST", silent: true });
}

/** Trả user hiện tại từ cookie; ném ApiError(401) nếu chưa đăng nhập. */
export async function getMe(): Promise<{ user: AuthUser }> {
  return apiFetch(`/auth/me`, { cache: "no-store", silent: true } as ApiFetchInit);
}

// ── Excel import (Console) ──────────────────────────────────────────────

/** URL tải file mẫu ListLeadExcel.xlsx (dùng cho <a href download>). */
export const excelTemplateUrl = `${API_URL}/agents/leads/import-excel/template`;

/** Upload file Excel người dùng chọn → trả file_path server-side để import. */
export async function uploadExcelFile(file: File): Promise<{ file_path: string; filename: string; size: number }> {
  const form = new FormData();
  form.append("file", file);
  inFlight += 1;
  emitInFlight();
  try {
    // KHÔNG set Content-Type — browser tự thêm boundary cho multipart/form-data.
    const res = await fetch(`${API_URL}/agents/leads/import-excel/upload`, { method: "POST", body: form, credentials: "include" });
    if (!res.ok) {
      let code = "UNKNOWN";
      let message = res.statusText;
      try {
        const body = await res.json();
        const err = body?.error ?? body?.detail?.error;
        code = err?.code ?? code;
        message = err?.message ?? (typeof body?.detail === "string" ? body.detail : message);
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(res.status, code, message);
    }
    return res.json();
  } finally {
    inFlight = Math.max(0, inFlight - 1);
    emitInFlight();
  }
}

/** Khởi chạy import Excel. `filePath` bỏ trống = dùng file mặc định (demo). */
export async function startExcelImport(filePath?: string | null): Promise<{ job_id: string; status: string }> {
  return apiFetch(`/agents/leads/import-excel`, {
    method: "POST",
    body: JSON.stringify(filePath ? { file_path: filePath } : {}),
    silent: true,
  });
}

/**
 * Khởi chạy Senses scan theo bộ tiêu chí (criteria_key). Không truyền
 * pref/max_pages → backend suy ra location + tham số từ profile tiêu chí ([12-criteria-scan]).
 * criteriaKey rỗng → backend dùng profile mặc định (icp_default).
 * `limit` = số công ty muốn scan lần này (1-200); bỏ trống → trần mặc định của backend.
 */
export async function startSensesScan(
  criteriaKey?: string | null,
  limit?: number | null,
): Promise<{ job_id: string; status: string }> {
  const body: Record<string, unknown> = {};
  if (criteriaKey) body.criteria_key = criteriaKey;
  if (limit) body.limit = limit;
  return apiFetch(`/agents/senses/scan`, { method: "POST", body: JSON.stringify(body), silent: true });
}

/** Cấu hình public từ backend (.env.local repo root). */
export interface PublicConfig {
  demo_contact_email: string | null;
  demo_force_contact_email: boolean;
  sender_name: string;
  smtp_configured: boolean;
  legal_footer: string;
}

export function getPublicConfig() {
  return apiFetch<PublicConfig>("/config/public");
}

/** Thay `{{sender_name}}` để preview trong UI HITL. */
export function applySenderPlaceholders(text: string, senderName: string) {
  return text.split("{{sender_name}}").join(senderName);
}

/** Seed nhanh 1 workflow demo (from_profile_seed) — phục vụ Demo #1 từ UI. */
export async function createDemoWorkflow() {
  const { demo_contact_email: demoEmail } = await getPublicConfig();
  const email = demoEmail?.trim();
  if (!email) {
    throw new Error(
      "Thiếu DEMO_CONTACT_EMAIL trong .env.local (repo root) — đặt inbox thật rồi restart backend.",
    );
  }
  return apiFetch(`/workflows`, {
    method: "POST",
    body: JSON.stringify({
      mode: "from_profile_seed",
      discovery: {
        source_platform: "manual",
        raw_lead_id: `DEMO-${Date.now()}`,
        company_name: "株式会社小笠原製作所",
        contact_channel: "email",
        contact_email: email,
        contact_name: "森 勇",
        posted_need: "FAX受注データのExcel手入力",
        pain_points_raw: ["FAX→Excel", "入力ミス"],
        lead_temperature: "hot",
      },
      profile_seed: {
        industry: "製造業",
        tech_stack: ["Excel", "FAX"],
        legacy_system_flags: ["fax_workflow"],
        fit_score: 82,
        recommended_package: "老舗中小企業の業務自動化",
        recommended_case_study_id: "CS-003",
        profile_rationale: "Demo seed",
      },
    }),
  });
}
