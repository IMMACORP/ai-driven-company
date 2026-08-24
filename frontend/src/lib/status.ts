/**
 * Single source of truth for mapping domain enums → display label + badge tone.
 * Keeps status styling consistent across Dashboard / Workflow / Approvals.
 *
 * Labels are locale-aware (vi/ja). Every label-producing function takes a
 * `locale` argument; pass `useI18n().locale` from the calling component.
 */
import type { BadgeTone } from "@/components/ui/Badge";
import type { Locale } from "@/lib/i18n";

export interface StatusMeta {
  label: string;
  tone: BadgeTone;
  pulse?: boolean;
}

type L = Record<Locale, string>;
const pick = (locale: Locale, m: L): string => m[locale];

/** Agent runtime status (dashboard agent-stats). */
export function agentStatusMeta(status: string, locale: Locale): StatusMeta {
  switch (status) {
    case "running":
      return { label: pick(locale, { vi: "Hoạt động", ja: "稼働中" }), tone: "success", pulse: true };
    case "waiting":
      return { label: pick(locale, { vi: "Chờ duyệt", ja: "承認待ち" }), tone: "warning" };
    default:
      return { label: pick(locale, { vi: "Nghỉ", ja: "待機" }), tone: "neutral" };
  }
}

/** LangGraph node status (graph-history). */
export function nodeStatusMeta(status: string, locale: Locale): StatusMeta {
  switch (status) {
    case "completed":
      return { label: pick(locale, { vi: "Hoàn tất", ja: "完了" }), tone: "success" };
    case "running":
      return { label: pick(locale, { vi: "Đang chạy", ja: "実行中" }), tone: "warning", pulse: true };
    case "paused":
      return { label: pick(locale, { vi: "Tạm dừng", ja: "一時停止" }), tone: "info" };
    case "failed":
      return { label: pick(locale, { vi: "Lỗi", ja: "失敗" }), tone: "danger" };
    default:
      return {
        label: status || pick(locale, { vi: "Chờ", ja: "保留" }),
        tone: "neutral",
      };
  }
}

/** Pipeline status label per locale. */
const PIPELINE_STATUS_LABELS: Record<string, L> = {
  completed: { vi: "Hoàn tất", ja: "完了" },
  closed: { vi: "Đã đóng", ja: "クローズ" },
  sent: { vi: "Đã gửi", ja: "送信済み" },
  running: { vi: "Đang chạy", ja: "実行中" },
  pending_approval: { vi: "Chờ duyệt", ja: "承認待ち" },
  paused: { vi: "Tạm dừng", ja: "一時停止" },
  failed: { vi: "Lỗi", ja: "失敗" },
  escalated: { vi: "Cần xử lý", ja: "エスカレーション" },
  discovered: { vi: "Đã phát hiện", ja: "発見" },
  profiled: { vi: "Đã chấm điểm", ja: "プロファイル済み" },
  drafted: { vi: "Đã soạn", ja: "下書き済み" },
  awaiting_reply: { vi: "Chờ phản hồi", ja: "返信待ち" },
  interested: { vi: "Quan tâm", ja: "興味あり" },
  proposal_ready: { vi: "Proposal sẵn sàng", ja: "提案準備完了" },
  nurturing: { vi: "Nuôi dưỡng", ja: "ナーチャリング" },
  nurturing_followup: { vi: "Follow-up", ja: "フォローアップ" },
  archived: { vi: "Đã lưu trữ", ja: "アーカイブ" },
};

const PIPELINE_STATUS_TONE: Record<string, BadgeTone> = {
  completed: "success",
  closed: "success",
  sent: "info",
  running: "warning",
  pending_approval: "warning",
  paused: "info",
  failed: "danger",
  escalated: "danger",
  discovered: "neutral",
  profiled: "neutral",
  drafted: "neutral",
  awaiting_reply: "info",
  interested: "primary",
  proposal_ready: "primary",
  nurturing: "neutral",
  nurturing_followup: "neutral",
  archived: "neutral",
};

/** Pipeline status (workflow list). */
export function pipelineStatusMeta(status: string, locale: Locale): StatusMeta {
  const label = PIPELINE_STATUS_LABELS[status];
  if (!label) return { label: status || "—", tone: "neutral" };
  return { label: pick(locale, label), tone: PIPELINE_STATUS_TONE[status] ?? "neutral" };
}

/** Bộ lọc pipeline status — Workflow Monitor. */
export interface PipelineStatusFilter {
  key: string;
  label: string;
  /** undefined = không filter; string[] gửi lên API `status=a,b,c` */
  statuses?: string[];
  /** true → chỉ workflow chưa đóng (API `open=true`, loại 'closed'). */
  open?: boolean;
}

const FILTER_LABELS: Record<string, L> = {
  all: { vi: "Tất cả", ja: "すべて" },
  open: { vi: "Đang mở", ja: "オープン" },
  pending_approval: { vi: "Chờ duyệt", ja: "承認待ち" },
  in_progress: { vi: "Đang xử lý", ja: "進行中" },
  sent: { vi: "Đã gửi", ja: "送信済み" },
  awaiting_reply: { vi: "Chờ phản hồi", ja: "返信待ち" },
  nurturing: { vi: "Nuôi dưỡng", ja: "ナーチャリング" },
  interested: { vi: "Quan tâm", ja: "興味あり" },
  escalated: { vi: "Cần xử lý", ja: "エスカレーション" },
  done: { vi: "Đã đóng", ja: "クローズ" },
};

export function getPipelineStatusFilters(locale: Locale): PipelineStatusFilter[] {
  return [
    { key: "all" },
    { key: "open", open: true },
    { key: "pending_approval", statuses: ["pending_approval"] },
    { key: "in_progress", statuses: ["discovered", "profiled", "drafted"] },
    { key: "sent", statuses: ["sent"] },
    { key: "awaiting_reply", statuses: ["awaiting_reply"] },
    { key: "nurturing", statuses: ["nurturing", "nurturing_followup"] },
    { key: "interested", statuses: ["interested", "proposal_ready"] },
    { key: "escalated", statuses: ["escalated"] },
    { key: "done", statuses: ["closed", "archived"] },
  ].map((f) => ({ ...f, label: pick(locale, FILTER_LABELS[f.key]) }));
}

/** Fit score → tone (>=80 hot). */
export function fitTone(score?: number | null): BadgeTone {
  if (score == null) return "neutral";
  if (score >= 80) return "danger";
  if (score >= 60) return "warning";
  return "neutral";
}

/** Lead temperature → label + tone (cold→info, warm→warning, hot→danger). */
export function tempMeta(temp: string | null | undefined, locale: Locale): StatusMeta {
  switch (temp) {
    case "hot":
      return { label: pick(locale, { vi: "Hot", ja: "ホット" }), tone: "danger" };
    case "warm":
      return { label: pick(locale, { vi: "Warm", ja: "ウォーム" }), tone: "warning" };
    case "cold":
      return { label: pick(locale, { vi: "Cold", ja: "コールド" }), tone: "info" };
    default:
      return { label: "—", tone: "neutral" };
  }
}

/** LangGraph node → nhãn theo locale (bước hiện tại). */
const NODE_LABELS: Record<string, L> = {
  ingest_lead: { vi: "Tiếp nhận lead", ja: "リード受付" },
  senses_structurer: { vi: "Chuẩn hóa (Senses)", ja: "正規化 (Senses)" },
  planner: { vi: "Lập chiến lược", ja: "戦略立案" },
  profiler: { vi: "Đang chấm điểm", ja: "スコアリング中" },
  keigo_copywriter: { vi: "Soạn mail", ja: "メール作成" },
  critic_gate: { vi: "Kiểm duyệt nội dung", ja: "コンテンツ審査" },
  hitl_mail_gate: { vi: "Chờ duyệt mail", ja: "メール承認待ち" },
  compliance_guard: { vi: "Kiểm tra tuân thủ", ja: "コンプライアンス確認" },
  outbound_sender: { vi: "Gửi mail", ja: "メール送信" },
  wait_response: { vi: "Chờ phản hồi", ja: "返信待ち" },
  followup_scheduler: { vi: "Lên lịch follow-up", ja: "フォローアップ予約" },
  conversation_handler: { vi: "Xử lý hội thoại", ja: "会話処理" },
  pitch_architect: { vi: "Soạn proposal", ja: "提案書作成" },
  hitl_proposal_gate: { vi: "Chờ duyệt proposal", ja: "提案承認待ち" },
  notify_closer: { vi: "Bàn giao closer", ja: "クローザー引継ぎ" },
  cold_pool: { vi: "Cold pool", ja: "コールドプール" },
  nurture_pool: { vi: "Nurture pool", ja: "ナーチャープール" },
  archive: { vi: "Lưu trữ", ja: "アーカイブ" },
  human_escalation: { vi: "Cần người xử lý", ja: "人による対応が必要" },
};
export function nodeLabel(node: string | null | undefined, locale: Locale): string {
  if (!node) return "—";
  const label = NODE_LABELS[node];
  return label ? pick(locale, label) : node;
}

export interface NextAction {
  label: string;
  tone: BadgeTone;
  /** Route gợi ý (nếu có hành động trực tiếp). */
  href?: string;
}

/** Suy ra hành động kế tiếp từ pipeline_status / pending_approval / node. */
export function nextActionMeta(
  args: {
    pipeline_status?: string | null;
    current_node?: string | null;
    pending_approval_type?: string | null;
    workflow_id: string;
  },
  locale: Locale,
): NextAction {
  const { pipeline_status, current_node, pending_approval_type, workflow_id } = args;
  if (pending_approval_type === "mail")
    return { label: pick(locale, { vi: "Duyệt mail draft", ja: "メール下書きを承認" }), tone: "warning", href: `/approvals/${workflow_id}` };
  if (pending_approval_type === "proposal")
    return { label: pick(locale, { vi: "Duyệt proposal", ja: "提案書を承認" }), tone: "warning", href: `/approvals/${workflow_id}` };
  switch (pipeline_status) {
    case "awaiting_reply":
      return { label: pick(locale, { vi: "Chờ phản hồi / gửi follow-up", ja: "返信待ち / フォローアップ送信" }), tone: "info" };
    case "interested":
      return { label: pick(locale, { vi: "Khách quan tâm — soạn proposal", ja: "興味あり — 提案書作成" }), tone: "primary" };
    case "proposal_ready":
      return { label: pick(locale, { vi: "Bàn giao closer", ja: "クローザーへ引継ぎ" }), tone: "primary" };
    case "nurturing":
    case "nurturing_followup":
      return { label: pick(locale, { vi: "Trong nurture pool — chờ tín hiệu nóng", ja: "ナーチャープール — ホットシグナル待ち" }), tone: "neutral" };
    case "profiled":
      return { label: pick(locale, { vi: "Chờ soạn mail outbound", ja: "アウトバウンドメール作成待ち" }), tone: "neutral" };
    case "closed":
      return { label: pick(locale, { vi: "Đã chốt deal", ja: "成約済み" }), tone: "success" };
    case "archived":
      return { label: pick(locale, { vi: "Đã lưu trữ", ja: "アーカイブ済み" }), tone: "neutral" };
    case "escalated":
      return { label: pick(locale, { vi: "Cần người xử lý", ja: "人による対応が必要" }), tone: "danger" };
    default:
      return { label: nodeLabel(current_node, locale), tone: "neutral" };
  }
}

/** Loại event (state.events[].type) → nhãn theo locale cho timeline. */
const EVENT_LABELS: Record<string, L> = {
  "workflow.created": { vi: "Khởi tạo workflow", ja: "ワークフロー作成" },
  "agent.completed": { vi: "Hoàn tất", ja: "完了" },
  "workflow.completed": { vi: "Kết thúc luồng", ja: "フロー終了" },
  "hitl.requested": { vi: "Yêu cầu người duyệt", ja: "承認リクエスト" },
  "hitl.resolved": { vi: "Đã duyệt", ja: "承認済み" },
  "mail.sent": { vi: "Đã gửi mail", ja: "メール送信済み" },
  "mail.replied": { vi: "Khách phản hồi", ja: "顧客が返信" },
  "budget.breaker": { vi: "Chặn ngân sách", ja: "予算ブレーカー" },
};
export function eventLabel(type: string | null | undefined, locale: Locale): string {
  const label = EVENT_LABELS[type ?? ""];
  if (label) return pick(locale, label);
  return type ?? pick(locale, { vi: "Sự kiện", ja: "イベント" });
}

/** Reject reasons — machine key → nhãn theo locale. */
const REJECT_REASON_LABELS: Record<string, L> = {
  wrong_fact: { vi: "Sai dữ kiện", ja: "事実誤認" },
  roi_overclaim: { vi: "ROI thổi phồng", ja: "ROIの誇張" },
  keigo_tone: { vi: "Giọng kính ngữ", ja: "敬語のトーン" },
  wrong_case_study: { vi: "Sai case study", ja: "事例の誤り" },
  cta_weak: { vi: "CTA yếu", ja: "CTAが弱い" },
  too_pushy: { vi: "Quá thúc ép", ja: "押し付けが強い" },
  length: { vi: "Độ dài", ja: "文章の長さ" },
  personalization_shallow: { vi: "Cá nhân hoá hời hợt", ja: "パーソナライズが浅い" },
  other: { vi: "Khác", ja: "その他" },
};
const REJECT_REASON_KEYS = [
  "wrong_fact",
  "roi_overclaim",
  "keigo_tone",
  "wrong_case_study",
  "cta_weak",
  "too_pushy",
  "length",
  "personalization_shallow",
  "other",
] as const;

export function getRejectReasons(locale: Locale): { key: string; label: string }[] {
  return REJECT_REASON_KEYS.map((key) => ({ key, label: pick(locale, REJECT_REASON_LABELS[key]) }));
}
