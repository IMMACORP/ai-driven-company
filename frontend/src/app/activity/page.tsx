"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { listActivity, type ActivityEntry } from "@/lib/api-client";
import { useI18n } from "@/lib/i18n";
import {
  PageHeader,
  Card,
  CardHeader,
  CardBody,
  Badge,
  Alert,
  Skeleton,
  EmptyState,
  Table,
  THead,
  TBody,
  TR,
  TH,
  TD,
  IconActivity,
} from "@/components/ui";
import { cn } from "@/lib/cn";

type TFn = (key: string, vars?: Record<string, string | number>) => string;

const PERIODS = [
  { key: 1, labelKey: "activity.periods.today" },
  { key: 7, labelKey: "activity.periods.days7" },
  { key: 30, labelKey: "activity.periods.days30" },
];

function fmt(at?: string | null) {
  if (!at) return "—";
  const d = new Date(at);
  return Number.isNaN(d.getTime()) ? at : d.toLocaleString("en-GB", { dateStyle: "short", timeStyle: "medium" });
}

function kindMeta(kind: ActivityEntry["kind"], t: TFn) {
  switch (kind) {
    case "llm_call":
      return { label: t("activity.kind.llm"), tone: "primary" as const };
    case "tool_call":
      return { label: t("activity.kind.tool"), tone: "info" as const };
    default:
      return { label: t("activity.kind.agent"), tone: "neutral" as const };
  }
}

function llmMetrics(row: ActivityEntry, t: TFn) {
  const capable = row.detail?.thinking_capable === true;
  const thinkingOn = row.detail?.thinking_requested === true;
  const thinkingOff = capable && row.detail?.thinking_requested === false;
  const effort = typeof row.detail?.effort === "string" ? row.detail.effort : null;
  return [
    capable ? (thinkingOn ? t("activity.metrics.thinkingOn") : thinkingOff ? t("activity.metrics.thinkingOff") : null) : null,
    effort ? t("activity.metrics.effort", { effort }) : null,
    row.tokens_in != null ? t("activity.metrics.in", { count: row.tokens_in }) : null,
    row.tokens_out != null ? t("activity.metrics.out", { count: row.tokens_out }) : null,
    row.cost_jpy != null ? `¥${row.cost_jpy.toFixed(2)}` : null,
    row.latency_ms != null ? `${row.latency_ms}ms` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

function DetailCell({ row }: { row: ActivityEntry }) {
  const { t } = useI18n();
  const [expanded, setExpanded] = useState(false);

  if (row.kind === "llm_call") {
    const thinking = typeof row.detail?.thinking === "string" ? row.detail.thinking : null;
    const metrics = llmMetrics(row, t);
    if (!thinking) {
      return <span className="text-xs text-muted">{metrics || "—"}</span>;
    }
    const clamped = !expanded;
    return (
      <div className="max-w-lg">
        <p
          className={cn(
            "text-xs text-fg whitespace-pre-wrap",
            clamped && "line-clamp-4",
          )}
        >
          {thinking}
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setExpanded((e) => !e)}
            className="text-[11px] font-medium text-primary hover:underline"
          >
            {expanded ? t("activity.detail.collapse") : t("activity.detail.expand")}
          </button>
          {metrics && <span className="text-[11px] text-subtle">{metrics}</span>}
        </div>
      </div>
    );
  }

  const d = row.detail;
  if (!d || typeof d !== "object" || !Object.keys(d).length) return <span className="text-xs text-muted">—</span>;
  return (
    <span className="text-xs text-muted">
      {Object.entries(d)
        .slice(0, 4)
        .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
        .join(", ")}
    </span>
  );
}

export default function ActivityPage() {
  const { t } = useI18n();
  const [days, setDays] = useState(7);
  const [agent, setAgent] = useState("");
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<ActivityEntry[]>([]);
  const [agents, setAgents] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await listActivity({ days, agent: agent || undefined, page, limit: 50 });
      setRows(r.data);
      setAgents(r.meta.agents);
      setTotal(r.meta.total);
      setHasNext(r.meta.has_next);
      setErr(null);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [days, agent, page]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setPage(1);
  }, [days, agent]);

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("activity.title")}
        description={t("activity.description")}
        actions={
          !loading && (
            <Badge tone="neutral">{t("activity.entries", { count: total })}</Badge>
          )
        }
      />

      {err && (
        <Alert tone="danger" title={t("activity.error")}>
          {err}
        </Alert>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {PERIODS.map((p) => (
          <button
            key={p.key}
            type="button"
            onClick={() => setDays(p.key)}
            className={cn(
              "rounded-lg border px-3 py-1.5 text-[13px] font-medium transition-colors",
              days === p.key ? "border-primary/40 bg-primary-soft text-primary" : "border-border text-muted hover:bg-surface-2",
            )}
          >
            {t(p.labelKey)}
          </button>
        ))}
        <select
          value={agent}
          onChange={(e) => setAgent(e.target.value)}
          className="rounded-lg border border-border bg-surface px-3 py-1.5 text-[13px] text-fg"
        >
          <option value="">{t("activity.allAgents")}</option>
          {agents.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
      </div>

      <Card>
        <CardHeader title={t("activity.logTitle")} icon={<IconActivity size={18} />} />
        <CardBody className="p-0">
          {loading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 8 }).map((_, i) => (
                <Skeleton key={i} className="h-10" />
              ))}
            </div>
          ) : rows.length === 0 ? (
            <div className="p-6">
              <EmptyState title={t("activity.empty.title")} description={t("activity.empty.description")} />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <THead>
                  <TR>
                    <TH>{t("activity.col.time")}</TH>
                    <TH>{t("activity.col.kind")}</TH>
                    <TH>{t("activity.col.agent")}</TH>
                    <TH>{t("activity.col.model")}</TH>
                    <TH>{t("activity.col.event")}</TH>
                    <TH>{t("activity.col.company")}</TH>
                    <TH>{t("activity.col.detail")}</TH>
                  </TR>
                </THead>
                <TBody>
                  {rows.map((row) => {
                    const km = kindMeta(row.kind, t);
                    return (
                      <TR key={row.id}>
                        <TD className="whitespace-nowrap text-xs text-muted">{fmt(row.at)}</TD>
                        <TD>
                          <Badge tone={km.tone} dot>
                            {km.label}
                          </Badge>
                        </TD>
                        <TD className="font-mono text-xs">{row.agent ?? "—"}</TD>
                        <TD className="whitespace-nowrap font-mono text-xs text-muted">{row.model ?? "—"}</TD>
                        <TD className="text-xs">{row.event_type ?? "—"}</TD>
                        <TD>
                          <div className="max-w-[10rem] truncate text-sm">{row.company_name ?? "—"}</div>
                          {row.workflow_id && (
                            <Link href={`/workflow?id=${row.workflow_id}`} className="text-xs text-primary hover:underline">
                              {t("activity.workflowLink")}
                            </Link>
                          )}
                        </TD>
                        <TD>
                          <DetailCell row={row} />
                        </TD>
                      </TR>
                    );
                  })}
                </TBody>
              </Table>
            </div>
          )}
        </CardBody>
      </Card>

      {total > 50 && (
        <div className="flex items-center justify-center gap-3">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
            className="rounded-lg border border-border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            {t("activity.pagination.previous")}
          </button>
          <span className="text-sm text-muted">
            {t("activity.pagination.page", { page, shown: rows.length, total })}
          </span>
          <button
            type="button"
            disabled={!hasNext}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-lg border border-border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            {t("activity.pagination.next")}
          </button>
        </div>
      )}
    </div>
  );
}
