/**
 * UI-facing types — đồng bộ `backend/app/graph/state.py` ↔ OpenAPI components
 * ([06-agent-api-contract.md]). M0: enum cốt lõi để FE compile; full
 * ClientProfileObject re-export từ `api.generated.ts` sau codegen.
 */

export type PipelineStatus =
  | "discovered"
  | "profiled"
  | "drafted"
  | "pending_approval"
  | "sent"
  | "awaiting_reply"
  | "interested"
  | "proposal_ready"
  | "closed"
  | "archived"
  | "nurturing"
  | "nurturing_followup"
  | "escalated";

export type AgentNode =
  | "ingest_lead"
  | "senses_structurer"
  | "planner"
  | "profiler"
  | "keigo_copywriter"
  | "critic_gate"
  | "hitl_mail_gate"
  | "compliance_guard"
  | "outbound_sender"
  | "wait_response"
  | "followup_scheduler"
  | "conversation_handler"
  | "pitch_architect"
  | "hitl_proposal_gate"
  | "notify_closer"
  | "cold_pool"
  | "nurture_pool"
  | "archive"
  | "human_escalation";

export type LeadTemperature = "cold" | "warm" | "hot";

export type SourcePlatform =
  | "houjin"
  | "excel"
  | "proni"
  | "saleshub"
  | "linkedin"
  | "web"
  | "manual";

export interface WorkflowSummary {
  workflow_id: string;
  company_name: string;
  pipeline_status: PipelineStatus;
  current_node: AgentNode;
  lead_temperature?: LeadTemperature;
  fit_score?: number | null;
  pending_approval_type?: "mail" | "proposal" | null;
  source_platform?: SourcePlatform | null;
  recommended_case_study_id?: string | null;
  industry?: string | null;
  /** "yyyymmdd" khi tên công ty trùng workflow khác — FE ghép hậu tố "(ngày update)". */
  name_dedupe_date?: string | null;
  updated_at: string;
  created_at: string;
}

export type InvestigationStatus = "pending" | "running" | "done" | "failed";

/** 1 kết quả web search theo tên công ty (agent "Điều tra" gom được). */
export interface WebFinding {
  title: string;
  url: string;
  snippet?: string | null;
}

/** Bucket thông tin do agent "Điều tra" thu thập (liên hệ/tín hiệu). */
export interface CompanyEnrichment {
  homepage_url?: string | null;
  contact_email?: string | null;
  contact_channel?: string | null;
  capital_yen?: number | string | null;
  emails?: string[];
  /** Kết quả search web theo tên (title/url/snippet) — hiển thị ở card "Nguồn điều tra". */
  web_findings?: WebFinding[];
  /** Provider đã dùng: "tavily" | "google_cse" | "duckduckgo". */
  search_provider?: string | null;
  /** Lỗi của lần search web gần nhất (quota, MCP chết…) — hiện kèm cảnh báo ở màn chi tiết. */
  search_error?: string | null;
  sources?: string[];
  /** "LLM extract" = LLM đã tổng hợp; "heuristic" = chỉ suy từ keyword (dữ liệu yếu). */
  rationale?: string | null;
}

/** Company (thực thể độc lập) — gộp nhiều workflows. */
export interface CompanySummary {
  company_id: string;
  company_name: string;
  industry?: string | null;
  fit_score?: number | null;
  lead_temperature?: LeadTemperature;
  workflow_count: number;
  corporate_number?: string | null;
  /** Email liên hệ của công ty (cột companies.contact_email). */
  contact_email?: string | null;
  /** Cờ "có email" — lọc nhanh ở màn list. */
  has_email?: boolean;
  updated_at: string;
  investigation_status?: InvestigationStatus | null;
  investigated_at?: string | null;
  unsubscribed_at?: string | null;
}

/** 1 entry trong timeline hoạt động của company (append từ các workflow). */
export interface CompanyActivity {
  workflow_id: string;
  kind: string;
  title: string;
  detail?: string | null;
  at?: string | null;
}

export interface CompanyDetail {
  company_id: string;
  company_name: string;
  corporate_number?: string | null;
  address?: string | null;
  industry?: string | null;
  pain_points: string[];
  budget?: string | null;
  timing?: string | null;
  employee_count?: number | null;
  founded_year?: number | null;
  contact_email?: string | null;
  has_email?: boolean;
  fit_score?: number | null;
  lead_temperature?: LeadTemperature;
  // ── Trường mở rộng (sửa tay ở màn chi tiết) ──
  website?: string | null;
  linkedin_url?: string | null;
  ai_readiness_score?: number | null;
  dx_maturity?: string | null;
  recommended_service?: string | null;
  last_news?: string | null;
  followup_status?: string | null;
  next_action?: string | null;
  meeting_probability?: number | null;
  activities: CompanyActivity[];
  workflow_count: number;
  enrichment?: CompanyEnrichment;
  investigation_status?: InvestigationStatus | null;
  investigated_at?: string | null;
  investigation_error?: string | null;
  unsubscribed_at?: string | null;
  created_at: string;
  updated_at: string;
  workflows: WorkflowSummary[];
}
