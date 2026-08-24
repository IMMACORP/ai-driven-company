"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { getUsage, type UsageTrace } from "@/lib/api-client";
import { useI18n } from "@/lib/i18n";
import {
  PageHeader,
  Card,
  CardHeader,
  CardBody,
  StatCard,
  Alert,
  Skeleton,
  EmptyState,
  Table,
  THead,
  TBody,
  TR,
  TH,
  TD,
  IconCoin,
  IconActivity,
} from "@/components/ui";
import { cn } from "@/lib/cn";

const PERIODS = [
  { key: 1, labelKey: "usage.periods.today" },
  { key: 7, labelKey: "usage.periods.days7" },
  { key: 30, labelKey: "usage.periods.days30" },
];

function fmt(at?: string | null) {
  if (!at) return "—";
  const d = new Date(at);
  return Number.isNaN(d.getTime()) ? at : d.toLocaleString("en-GB", { dateStyle: "short", timeStyle: "medium" });
}

function fmtNum(n: number) {
  return n.toLocaleString("en-US");
}

export default function UsagePage() {
  const { t } = useI18n();
  const searchParams = useSearchParams();
  const initialDays = Number(searchParams.get("days")) || 7;
  const [days, setDays] = useState(initialDays);
  const [agent, setAgent] = useState("");
  const [page, setPage] = useState(1);
  const [traces, setTraces] = useState<UsageTrace[]>([]);
  const [summary, setSummary] = useState<Awaited<ReturnType<typeof getUsage>>["summary"]>([]);
  const [totals, setTotals] = useState<Awaited<ReturnType<typeof getUsage>>["totals"] | null>(null);
  const [agents, setAgents] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await getUsage({ days, agent: agent || undefined, page, limit: 50 });
      setTraces(r.traces.data);
      setSummary(r.summary);
      setTotals(r.totals);
      setAgents(r.meta.agents);
      setTotal(r.traces.meta.total);
      setHasNext(r.traces.meta.has_next);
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
    const fromUrl = Number(searchParams.get("days"));
    if (fromUrl && PERIODS.some((p) => p.key === fromUrl)) {
      setDays(fromUrl);
    }
  }, [searchParams]);

  useEffect(() => {
    setPage(1);
  }, [days, agent]);

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("usage.title")}
        description={t("usage.description")}
      />

      {err && (
        <Alert tone="danger" title={t("usage.error")}>
          {err}
        </Alert>
      )}

      <div className="flex flex-wrap gap-2">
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
          <option value="">{t("usage.allAgents")}</option>
          {agents.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
      </div>

      {loading && !totals ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-[104px]" />
          ))}
        </div>
      ) : totals ? (
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label={t("usage.stats.llmCalls")} value={fmtNum(totals.calls)} sub={days === 1 ? t("usage.stats.today") : t("usage.stats.lastDays", { days })} icon={<IconActivity size={16} />} />
          <StatCard
            label={t("usage.stats.tokensInOut")}
            value={`${fmtNum(totals.tokens_in)} / ${fmtNum(totals.tokens_out)}`}
            sub={t("usage.stats.totalTokens", { total: fmtNum(totals.tokens_total) })}
            icon={<IconCoin size={16} />}
          />
          <StatCard
            label={t("usage.stats.cost")}
            value={`¥${totals.cost_jpy.toLocaleString("en-US", { minimumFractionDigits: 2 })}`}
            sub={t("usage.stats.estimatedJpy")}
            emphasis
            icon={<IconCoin size={16} />}
          />
          <StatCard label={t("usage.stats.avgLatency")} value={`${totals.avg_latency_ms} ms`} sub={t("usage.stats.perLlmCall")} />
        </section>
      ) : null}

      <Card>
        <CardHeader title={t("usage.summary.title")} description={t("usage.summary.description")} />
        <CardBody className="p-0">
          {loading ? (
            <Skeleton className="m-4 h-32" />
          ) : summary.length === 0 ? (
            <div className="p-6">
              <EmptyState title={t("usage.summary.emptyTitle")} description={t("usage.summary.emptyDescription")} />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <THead>
                  <TR>
                    <TH>{t("usage.summary.colAgent")}</TH>
                    <TH>{t("usage.summary.colModel")}</TH>
                    <TH>{t("usage.summary.colCalls")}</TH>
                    <TH>{t("usage.summary.colTokensIn")}</TH>
                    <TH>{t("usage.summary.colTokensOut")}</TH>
                    <TH>{t("usage.summary.colCost")}</TH>
                    <TH>{t("usage.summary.colAvgLatency")}</TH>
                  </TR>
                </THead>
                <TBody>
                  {summary.map((s) => (
                    <TR key={`${s.agent}-${s.model}`}>
                      <TD className="font-mono text-xs">{s.agent}</TD>
                      <TD className="text-xs">{s.model}</TD>
                      <TD>{s.calls}</TD>
                      <TD>{fmtNum(s.tokens_in)}</TD>
                      <TD>{fmtNum(s.tokens_out)}</TD>
                      <TD>{s.cost_jpy.toFixed(2)}</TD>
                      <TD>{s.avg_latency_ms} ms</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t("usage.callLog.title")} description={t("usage.callLog.description")} />
        <CardBody className="p-0">
          {loading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 6 }).map((_, i) => (
                <Skeleton key={i} className="h-10" />
              ))}
            </div>
          ) : traces.length === 0 ? (
            <div className="p-6">
              <EmptyState title={t("usage.callLog.emptyTitle")} description={t("usage.callLog.emptyDescription")} />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <THead>
                  <TR>
                    <TH>{t("usage.callLog.colTime")}</TH>
                    <TH>{t("usage.callLog.colAgent")}</TH>
                    <TH>{t("usage.callLog.colModel")}</TH>
                    <TH>{t("usage.callLog.colIn")}</TH>
                    <TH>{t("usage.callLog.colOut")}</TH>
                    <TH>{t("usage.callLog.colCost")}</TH>
                    <TH>{t("usage.callLog.colLatency")}</TH>
                    <TH>{t("usage.callLog.colWorkflow")}</TH>
                  </TR>
                </THead>
                <TBody>
                  {traces.map((t) => (
                    <TR key={t.id}>
                      <TD className="whitespace-nowrap text-xs text-muted">{fmt(t.at)}</TD>
                      <TD className="font-mono text-xs">{t.agent}</TD>
                      <TD className="max-w-[12rem] truncate text-xs" title={t.model_id ?? t.model}>
                        {t.model}
                      </TD>
                      <TD className="text-xs">{fmtNum(t.tokens_in)}</TD>
                      <TD className="text-xs">{fmtNum(t.tokens_out)}</TD>
                      <TD className="text-xs">{t.cost_jpy.toFixed(4)}</TD>
                      <TD className="text-xs">{t.latency_ms != null ? `${t.latency_ms} ms` : "—"}</TD>
                      <TD>
                        {t.workflow_id ? (
                          <Link href={`/workflow?id=${t.workflow_id}`} className="text-xs text-primary hover:underline">
                            {t.company_name ?? t.workflow_id.slice(0, 8)}
                          </Link>
                        ) : (
                          "—"
                        )}
                      </TD>
                    </TR>
                  ))}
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
            {t("usage.pagination.previous")}
          </button>
          <span className="text-sm text-muted">
            {t("usage.pagination.pageInfo", { page, shown: traces.length, total })}
          </span>
          <button
            type="button"
            disabled={!hasNext}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-lg border border-border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            {t("usage.pagination.next")}
          </button>
        </div>
      )}
    </div>
  );
}
