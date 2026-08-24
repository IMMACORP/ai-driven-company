"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { closeWorkflow, getGraphHistory, getWorkflow, listWorkflows, reopenMailForResend } from "@/lib/api-client";
import { pipelineStatusMeta, getPipelineStatusFilters, fitTone } from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import { withUpdateSuffix } from "@/lib/displayName";
import type { WorkflowSummary } from "@/types/workflow";
import { WorkflowDetailPanel } from "@/components/workflow/WorkflowDetailPanel";
import {
  PageHeader,
  Card,
  CardHeader,
  Button,
  Badge,
  Alert,
  Skeleton,
  EmptyState,
  IconWorkflow,
  IconChevronRight,
  IconInbox,
  IconX,
} from "@/components/ui";
import { cn } from "@/lib/cn";

export default function WorkflowPage() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialId = searchParams.get("id") ?? "";

  const [statusFilter, setStatusFilter] = useState("open");
  const [rows, setRows] = useState<WorkflowSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [sel, setSel] = useState(initialId);
  const [state, setState] = useState<Record<string, unknown> | null>(null);
  const [hist, setHist] = useState<Record<string, unknown> | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [closing, setClosing] = useState(false);
  const [reopening, setReopening] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoadingList(true);
    try {
      const filter = getPipelineStatusFilters(locale).find((f) => f.key === statusFilter);
      const r = await listWorkflows({
        limit: 200,
        status: filter?.statuses,
        open: filter?.open,
      });
      setRows(r.data);
      setTotal(r.meta.total);
      setErr(null);
      setSel((prev) => {
        if (r.data.some((w) => w.workflow_id === prev)) return prev;
        return r.data[0]?.workflow_id ?? "";
      });
      if (!r.data.length) {
        setState(null);
        setHist(null);
      }
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoadingList(false);
    }
  }, [statusFilter, locale]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (!sel) return;
    let cancelled = false;
    setLoadingDetail(true);
    Promise.all([getWorkflow(sel), getGraphHistory(sel)])
      .then(([s, h]) => {
        if (!cancelled) {
          setState(s);
          setHist(h);
        }
      })
      .catch((e) => {
        if (!cancelled) setErr((e as Error).message);
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });
    return () => {
      cancelled = true;
    };
  }, [sel]);

  function select(id: string) {
    setSel(id);
    setErr(null);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("id", id);
      window.history.replaceState(null, "", url.pathname + url.search);
    }
  }

  const selected = rows.find((w) => w.workflow_id === sel);
  const isClosed = selected?.pipeline_status === "closed";
  const canResend = selected?.pipeline_status === "sent";

  async function onClose() {
    if (!sel || isClosed) return;
    setClosing(true);
    try {
      await closeWorkflow(sel);
      setErr(null);
      await loadList();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setClosing(false);
    }
  }

  async function onResend() {
    if (!sel || !canResend) return;
    setReopening(true);
    try {
      await reopenMailForResend(sel);
      setErr(null);
      // Mở lại vào cổng duyệt mail → sang Mail Review để sửa + chọn người nhận + gửi lại.
      router.push(`/approvals/${sel}`);
    } catch (e) {
      setErr(t("workflow.resendError", { message: (e as Error).message }));
      setReopening(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("workflow.title")}
        description={t("workflow.description")}
        actions={
          !loadingList && (
            <Badge tone="neutral">
              {t("workflow.countBadge", { shown: rows.length, total })}
            </Badge>
          )
        }
      />

      {err && (
        <Alert tone="danger" title={t("workflow.errorTitle")}>
          {err}
        </Alert>
      )}

      {/* Status filters */}
      <div className="flex flex-wrap gap-2">
        {getPipelineStatusFilters(locale).map((f) => {
          const active = statusFilter === f.key;
          return (
            <button
              key={f.key}
              type="button"
              onClick={() => setStatusFilter(f.key)}
              className={cn(
                "rounded-lg border px-3 py-1.5 text-[13px] font-medium transition-colors",
                active ? "border-primary/40 bg-primary-soft text-primary" : "border-border text-muted hover:bg-surface-2",
              )}
            >
              {f.label}
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="xl:col-span-1">
          <Card className="overflow-hidden">
            <CardHeader title={t("workflow.listTitle")} icon={<IconWorkflow size={18} />} />
            <div className="max-h-[70vh] overflow-y-auto p-2">
              {loadingList ? (
                <div className="space-y-1.5 p-1">
                  {Array.from({ length: 6 }).map((_, i) => (
                    <Skeleton key={i} className="h-14" />
                  ))}
                </div>
              ) : rows.length === 0 ? (
                <div className="p-3">
                  <EmptyState title={t("workflow.emptyTitle")} description={t("workflow.emptyDescription")} />
                </div>
              ) : (
                <ul className="space-y-1">
                  {rows.map((w) => {
                    const active = sel === w.workflow_id;
                    const meta = pipelineStatusMeta(w.pipeline_status, locale);
                    const ft = fitTone(w.fit_score);
                    return (
                      <li key={w.workflow_id}>
                        <button
                          type="button"
                          onClick={() => select(w.workflow_id)}
                          aria-current={active ? "true" : undefined}
                          className={cn(
                            "group flex w-full items-center gap-2 rounded-lg border px-3 py-2.5 text-left transition-colors",
                            active
                              ? "border-primary/40 bg-primary-soft"
                              : "border-transparent hover:border-border hover:bg-surface-2",
                          )}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-sm font-medium text-fg">{withUpdateSuffix(w.company_name, w.name_dedupe_date, t)}</div>
                            <div className="mt-1 flex items-center gap-1.5">
                              <Badge tone={meta.tone} dot pulse={meta.pulse} className="max-w-full">
                                <span className="truncate">{meta.label}</span>
                              </Badge>
                              <span className="truncate text-xs text-subtle">{w.current_node}</span>
                            </div>
                          </div>
                          <div
                            className="flex shrink-0 items-center gap-1.5"
                            title={t("workflow.fitScoreTitle", { score: w.fit_score ?? "—" })}
                          >
                            <Badge tone={ft}>
                              <span className="tabular-nums">{w.fit_score ?? "—"}</span>
                            </Badge>
                            <IconChevronRight
                              size={16}
                              className={cn("text-subtle", active && "text-primary")}
                            />
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </Card>
        </div>

        <div className="space-y-3 xl:col-span-2">
          {sel && (
            <div className="flex items-center justify-end gap-2">
              {canResend && (
                <Button
                  variant="primary"
                  onClick={onResend}
                  loading={reopening}
                  iconLeft={<IconInbox size={16} />}
                >
                  {t("workflow.resendButton")}
                </Button>
              )}
              <Button
                variant="secondary"
                onClick={onClose}
                loading={closing}
                disabled={isClosed}
                iconLeft={<IconX size={16} />}
              >
                {isClosed ? t("workflow.closedButton") : t("workflow.closeButton")}
              </Button>
            </div>
          )}
          <WorkflowDetailPanel
            workflowId={sel}
            state={state}
            hist={hist as Parameters<typeof WorkflowDetailPanel>[0]["hist"]}
            loading={loadingDetail && !!sel}
          />
        </div>
      </div>
    </div>
  );
}
