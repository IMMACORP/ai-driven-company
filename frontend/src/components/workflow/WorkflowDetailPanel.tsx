"use client";

import Link from "next/link";
import {
  pipelineStatusMeta,
  tempMeta,
  fitTone,
  nextActionMeta,
  eventLabel,
} from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import type { Locale } from "@/lib/i18n";
import {
  Card,
  CardHeader,
  CardBody,
  Badge,
  Skeleton,
  EmptyState,
  IconWorkflow,
  IconArrowRight,
  IconActivity,
} from "@/components/ui";
import { GraphFlow } from "@/components/workflow/GraphFlow";
import { cn } from "@/lib/cn";

function fmt(at: string | undefined, locale: Locale) {
  if (!at) return "";
  const d = new Date(at);
  const intlLocale = locale === "ja" ? "ja-JP" : "vi-VN";
  return Number.isNaN(d.getTime()) ? at : d.toLocaleString(intlLocale, { dateStyle: "short", timeStyle: "short" });
}

interface GraphHistory {
  current_node?: string;
  is_interrupted?: boolean;
  nodes?: { node: string; status: string; completed_at?: string }[];
}

interface WorkflowDetailPanelProps {
  workflowId: string;
  state: Record<string, unknown> | null;
  hist: GraphHistory | null;
  loading: boolean;
}

export function WorkflowDetailPanel({
  workflowId,
  state,
  hist,
  loading,
}: WorkflowDetailPanelProps) {
  const { t, locale } = useI18n();
  if (loading) {
    return (
      <Card className="min-h-[24rem]">
        <CardBody className="space-y-3">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-32" />
          <Skeleton className="h-24" />
        </CardBody>
      </Card>
    );
  }

  if (!state) {
    return (
      <Card className="min-h-[20rem]">
        <CardBody>
          <EmptyState
            icon={<IconWorkflow size={20} />}
            title={t("workflowDetail.selectTitle")}
            description={t("workflowDetail.selectDescription")}
          />
        </CardBody>
      </Card>
    );
  }

  const discovery = (state.discovery ?? {}) as Record<string, unknown>;
  const profile = (state.profile ?? {}) as Record<string, unknown>;
  const outreach = (state.outreach ?? {}) as Record<string, unknown>;
  const execution = (state.execution ?? {}) as Record<string, unknown>;
  const company = (discovery.company_name as string) ?? t("workflowDetail.unnamedCompany");
  const fit = profile.fit_score as number | undefined;
  const sMeta = pipelineStatusMeta(state.pipeline_status as string, locale);
  const tMeta = tempMeta(discovery.lead_temperature as string, locale);

  const pending =
    state.current_node === "hitl_mail_gate"
      ? "mail"
      : state.current_node === "hitl_proposal_gate"
        ? "proposal"
        : null;
  const next = nextActionMeta({
    pipeline_status: state.pipeline_status as string,
    current_node: state.current_node as string,
    pending_approval_type: pending,
    workflow_id: workflowId,
  }, locale);

  const events = (state.events ?? []) as { at?: string; type?: string; node?: string }[];

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title={company}
          description={[profile.industry, discovery.source_platform].filter(Boolean).join(" · ") || undefined}
          action={
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={tMeta.tone} dot>
                {tMeta.label}
              </Badge>
              <Badge tone={sMeta.tone} dot pulse={sMeta.pulse}>
                {sMeta.label}
              </Badge>
            </div>
          }
        />
        <CardBody className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label={t("workflowDetail.stat.fitScore")} value={fit != null ? String(fit) : "—"} emphasis={fitTone(fit) !== "neutral"} />
            <Stat label={t("workflowDetail.stat.node")} value={(state.current_node as string) ?? "—"} />
            <Stat label={t("workflowDetail.stat.caseStudy")} value={(profile.recommended_case_study_id as string) ?? "—"} />
            <Stat
              label={t("workflowDetail.stat.delivery")}
              value={(execution.delivery as string) ?? (execution.message_id ? "sent" : "—")}
            />
          </div>

          {next.href && (
            <Link
              href={next.href}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3.5 py-2 text-sm font-medium text-primary-fg hover:opacity-90"
            >
              {next.label}
              <IconArrowRight size={16} />
            </Link>
          )}
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title={t("workflowDetail.discoveryProfile.title")} />
          <CardBody className="space-y-2 text-[13px]">
            <Row label={t("workflowDetail.discoveryProfile.email")}>
              {(discovery.contact_email as string) ?? "—"}
            </Row>
            <Row label={t("workflowDetail.discoveryProfile.painPoints")}>
              {((discovery.pain_points_raw as string[]) ?? []).join("、") || "—"}
            </Row>
            <Row label={t("workflowDetail.discoveryProfile.recommendedPackage")}>{(profile.recommended_package as string) ?? "—"}</Row>
            <Row label={t("workflowDetail.discoveryProfile.rationale")}>
              <span className="text-muted line-clamp-3">{(profile.profile_rationale as string) ?? "—"}</span>
            </Row>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("workflowDetail.outreach.title")} />
          <CardBody className="space-y-2 text-[13px]">
            <Row label={t("workflowDetail.outreach.subject")}>{(outreach.subject_line as string) ?? "—"}</Row>
            <Row label={t("workflowDetail.outreach.tone")}>{(outreach.tone_profile as string) ?? "—"}</Row>
            <Row label={t("workflowDetail.outreach.revision")}>{String(outreach.revision_count ?? 0)}</Row>
            {typeof outreach.pitch_mail_draft === "string" && outreach.pitch_mail_draft ? (
              <pre className="mt-2 max-h-40 overflow-auto rounded-lg bg-surface-2 p-3 text-xs whitespace-pre-wrap text-muted">
                {outreach.pitch_mail_draft.slice(0, 600)}
                {outreach.pitch_mail_draft.length > 600 ? "…" : ""}
              </pre>
            ) : null}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader
          title={t("workflowDetail.graphHistory.title")}
          description={t("workflowDetail.graphHistory.description")}
          action={
            hist?.is_interrupted ? (
              <Badge tone="info" dot pulse>
                {t("workflowDetail.graphHistory.paused")}
              </Badge>
            ) : hist ? (
              <Badge tone="success" dot>
                {hist.is_interrupted === false ? t("workflowDetail.graphHistory.ended") : t("workflowDetail.graphHistory.active")}
              </Badge>
            ) : null
          }
        />
        <CardBody>
          <GraphFlow hist={hist} />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t("workflowDetail.events.title")} icon={<IconActivity size={18} />} />
        <CardBody>
          {events.length === 0 ? (
            <p className="text-sm text-muted">{t("workflowDetail.events.empty")}</p>
          ) : (
            <ul className="space-y-2">
              {[...events].reverse().slice(0, 8).map((e, i) => (
                <li key={i} className="flex items-start justify-between gap-2 text-[13px]">
                  <span className="text-fg">
                    {eventLabel(e.type, locale)}
                    {e.node ? ` · ${e.node}` : ""}
                  </span>
                  <span className="shrink-0 text-subtle">{fmt(e.at, locale)}</span>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      <p className="text-xs text-subtle break-all">{t("workflowDetail.workflowIdLabel")} {workflowId}</p>
    </div>
  );
}

function Stat({ label, value, emphasis }: { label: string; value: string; emphasis?: boolean }) {
  return (
    <div>
      <div className="text-[11px] font-medium uppercase tracking-wide text-subtle">{label}</div>
      <div className={cn("mt-0.5 text-sm font-semibold text-fg truncate", emphasis && "text-primary")}>{value}</div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[7rem_1fr] gap-2 border-b border-border pb-2 last:border-0 last:pb-0">
      <span className="text-muted">{label}</span>
      <span className="text-fg">{children}</span>
    </div>
  );
}
