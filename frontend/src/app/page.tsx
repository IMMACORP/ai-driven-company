"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getAgentStats, getAutonomy, getKpi, getObservability } from "@/lib/api-client";
import { useSSE } from "@/hooks/useSSE";
import { agentStatusMeta } from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import {
  PageHeader,
  StatCard,
  Card,
  CardHeader,
  CardBody,
  Badge,
  Alert,
  Skeleton,
  Table,
  THead,
  TBody,
  TR,
  TH,
  TD,
  IconFlame,
  IconTarget,
  IconCoin,
  IconActivity,
  IconShield,
  IconUsers,
} from "@/components/ui";

export default function DashboardPage() {
  const { t, locale } = useI18n();
  const [kpi, setKpi] = useState<any>(null);
  const [agents, setAgents] = useState<any>(null);
  const [autonomy, setAutonomy] = useState<any>(null);
  const [obs, setObs] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const { lastMessage } = useSSE({});

  async function load(silent = false) {
    try {
      const o2 = { silent };
      const [k, a, au, o] = await Promise.all([getKpi(o2), getAgentStats(o2), getAutonomy(o2), getObservability(o2)]);
      setKpi(k); setAgents(a); setAutonomy(au); setObs(o); setErr(null);
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  useEffect(() => { load(); }, []);
  useEffect(() => { if (lastMessage) load(true); }, [lastMessage]); // realtime refresh nền (không overlay)

  const cost = obs?.cost_guard ?? {};
  const loading = !kpi && !err;
  const year = new Date().getFullYear();

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("dashboard.title")}
        description={t("dashboard.description")}
        actions={
          agents?.hitl_pending != null && (
            <Badge tone={agents.hitl_pending > 0 ? "warning" : "neutral"} dot>
              {t("dashboard.pendingApproval", { count: agents.hitl_pending })}
            </Badge>
          )
        }
      />

      {err && <Alert tone="danger" title={t("dashboard.loadError")}>{err}</Alert>}

      {/* KPI row */}
      <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label={t("dashboard.kpiAria")}>
        {loading ? (
          Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-[104px]" />)
        ) : kpi ? (
          <>
            <StatCard
              label={t("dashboard.kpi.hotLeads")}
              value={kpi.hot_leads.value}
              sub={t("dashboard.kpi.hotLeadsSub")}
              icon={<IconFlame size={16} />}
              emphasis
            />
            <StatCard
              label={t("dashboard.kpi.conversionRate")}
              value={`${kpi.conversion_rate.value}%`}
              sub={t("dashboard.kpi.conversionTarget", { target: kpi.conversion_rate.target })}
              icon={<IconTarget size={16} />}
            />
            <StatCard
              label={t("dashboard.kpi.pipelineRevenue")}
              value={`¥${kpi.pipeline_revenue_jpy.value.toLocaleString()}`}
              sub={t("dashboard.kpi.pipelineRevenueSub")}
              icon={<IconUsers size={16} />}
            />
            <StatCard
              label={t("dashboard.kpi.apiCost", { year })}
              value={`¥${(cost.annual_spent_jpy ?? 0).toLocaleString()}`}
              sub={t("dashboard.kpi.apiCostSub", { pct: (cost.annual_pct ?? 0).toFixed(2), year })}
              icon={<IconCoin size={16} />}
              trend={cost.breaker ? { tone: "danger", text: "BREAKER" } : undefined}
            />
          </>
        ) : null}
      </section>

      {/* Agent monitor */}
      <Card>
        <CardHeader
          title={t("dashboard.agentMonitor.title")}
          description={t("dashboard.agentMonitor.description")}
          icon={<IconActivity size={18} />}
          action={
            agents?.hitl_pending != null && (
              <span className="text-xs text-muted">
                {t("dashboard.agentMonitor.hitlPending")} <span className="font-semibold text-fg">{agents.hitl_pending}</span>
              </span>
            )
          }
        />
        <CardBody className="px-0 py-0">
          {loading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-9" />)}
            </div>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH className="pl-5">{t("dashboard.agentMonitor.colAgent")}</TH>
                  <TH>{t("dashboard.agentMonitor.colStatus")}</TH>
                  <TH align="right" className="pr-5">{t("dashboard.agentMonitor.colOutput")}</TH>
                </TR>
              </THead>
              <TBody>
                {agents?.agents?.map((a: any) => {
                  const meta = agentStatusMeta(a.status, locale);
                  return (
                    <TR key={a.name}>
                      <TD className="pl-5 font-medium">{a.display_name}</TD>
                      <TD>
                        <Badge tone={meta.tone} dot pulse={meta.pulse}>{meta.label}</Badge>
                      </TD>
                      <TD align="right" className="pr-5 tabular-nums">{a.today_output_count}</TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>

      {/* Autonomy + Observability */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title={t("dashboard.autonomy.title")} icon={<IconShield size={18} />} />
          <CardBody>
            {loading ? (
              <div className="space-y-2">
                {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-5" />)}
              </div>
            ) : (
              <dl className="space-y-3 text-sm">
                <Row label={t("dashboard.autonomy.autoSendRate")}>
                  <span className="font-semibold tabular-nums">{autonomy?.auto_send_rate}%</span>
                </Row>
                <Row label={t("dashboard.autonomy.tierDistribution")}>
                  <span className="flex flex-wrap gap-1.5">
                    <Badge tone="success">high {autonomy?.tier_distribution.high}</Badge>
                    <Badge tone="warning">medium {autonomy?.tier_distribution.medium}</Badge>
                    <Badge tone="neutral">low {autonomy?.tier_distribution.low}</Badge>
                  </span>
                </Row>
                <Row label={t("dashboard.autonomy.auditSampled")}>
                  <span className="tabular-nums">{autonomy?.audit_sampled}</span>
                </Row>
                <Row label={t("dashboard.autonomy.killSwitch")}>
                  <Badge tone={autonomy?.kill_switch === "available" ? "neutral" : "danger"}>
                    {autonomy?.kill_switch}
                  </Badge>
                </Row>
              </dl>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title={t("dashboard.observability.title")}
            icon={<IconActivity size={18} />}
            action={
              <Link href="/usage?days=1" className="text-xs font-medium text-primary hover:underline">
                {t("dashboard.observability.usageToday")}
              </Link>
            }
          />
          <CardBody>
            {loading ? (
              <div className="space-y-2">
                {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-5" />)}
              </div>
            ) : (
              <dl className="space-y-3 text-sm">
                <Row label={t("dashboard.observability.llmCalls")}>
                  <span className="tabular-nums">{obs?.usage?.calls ?? obs?.traces_today?.calls ?? 0}</span>
                </Row>
                <Row label={t("dashboard.observability.tokens")}>
                  <span className="tabular-nums">
                    {(obs?.usage?.tokens_in ?? obs?.traces_today?.tokens_in ?? 0).toLocaleString()} / {(obs?.usage?.tokens_out ?? obs?.traces_today?.tokens_out ?? 0).toLocaleString()}
                  </span>
                </Row>
                <Row label={t("dashboard.observability.llmCost")}>
                  <span className="tabular-nums">
                    ¥{(obs?.usage?.cost_jpy ?? obs?.traces_today?.cost_jpy ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    {" · "}{t("dashboard.observability.avg")} {obs?.usage?.avg_latency_ms ?? obs?.traces_today?.avg_latency_ms ?? 0}ms
                  </span>
                </Row>
                <Row label={t("dashboard.observability.groundingViolation")}>
                  <span className="tabular-nums">{obs?.quality.grounding_violation_rate}%</span>
                </Row>
                <Row label={t("dashboard.observability.blockRate")}>
                  <span className="tabular-nums">{obs?.quality.block_rate}%</span>
                </Row>
                <Row label={t("dashboard.observability.dailyBudget")}>
                  <span className="flex items-center gap-1.5 tabular-nums">
                    ¥{cost.daily_spent_jpy} / {cost.daily_cap_jpy ?? "∞"}
                    <Badge tone={cost.breaker ? "danger" : "success"} dot>
                      {cost.breaker ? t("dashboard.observability.breaker") : t("dashboard.observability.ok")}
                    </Badge>
                  </span>
                </Row>
              </dl>
            )}
          </CardBody>
        </Card>
      </section>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right">{children}</dd>
    </div>
  );
}
