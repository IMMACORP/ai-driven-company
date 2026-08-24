"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  createDemoWorkflow,
  listApprovals,
  type ApprovalQueueItem,
} from "@/lib/api-client";
import { useSSE } from "@/hooks/useSSE";
import { fitTone } from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import {
  PageHeader,
  Card,
  CardBody,
  Button,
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
  useToast,
  IconInbox,
  IconPlus,
  IconFlame,
  IconArrowRight,
} from "@/components/ui";
import { cn } from "@/lib/cn";

/** Bộ lọc nhanh theo cờ "có email công ty". */
type EmailFilter = "all" | "with" | "without";
const EMAIL_FILTERS: EmailFilter[] = ["all", "with", "without"];

export default function ApprovalsPage() {
  const { t } = useI18n();
  const [items, setItems] = useState<ApprovalQueueItem[]>([]);
  const [emailFilter, setEmailFilter] = useState<EmailFilter>("all");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // hitl.accepted = backend vừa nhận quyết định và bắt đầu chạy nền (AI viết lại / gửi mail)
  // → refresh để hàng đợi hiện cờ trạng thái nền ngay, không phải chờ tới lúc xong.
  const { lastMessage } = useSSE({
    eventTypes: ["hitl.requested", "hitl.accepted", "hitl.resolved", "workflow.error"],
  });
  const toast = useToast();

  const load = useCallback(async (silent = false) => {
    setLoading(true);
    try {
      const res = await listApprovals("mail", "pending", { silent });
      setItems(res.data);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // refresh queue khi có event HITL (nền — không bật overlay)
  useEffect(() => {
    if (lastMessage) load(true);
  }, [lastMessage, load]);

  // Còn item đang chạy nền → poll nhẹ (phòng khi SSE rớt kết nối giữa chừng).
  const anyProcessing = useMemo(
    () => items.some((it) => it.processing_status === "rewriting" || it.processing_status === "sending"),
    [items],
  );
  useEffect(() => {
    if (!anyProcessing) return;
    const id = setInterval(() => load(true), 5000);
    return () => clearInterval(id);
  }, [anyProcessing, load]);

  const counts = useMemo(
    () => ({
      all: items.length,
      with: items.filter((it) => it.has_email).length,
      without: items.filter((it) => !it.has_email).length,
    }),
    [items],
  );

  const filtered = useMemo(
    () =>
      items.filter((it) =>
        emailFilter === "all" ? true : emailFilter === "with" ? it.has_email : !it.has_email,
      ),
    [items, emailFilter],
  );

  async function onCreateDemo() {
    setBusy(true);
    try {
      await createDemoWorkflow();
      toast.success(t("approvals.toast.demoCreatedTitle"), t("approvals.toast.demoCreatedDesc"));
      await load();
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      toast.error(t("approvals.toast.demoFailed"), msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("approvals.title")}
        description={t("approvals.description")}
        actions={
          <Button variant="primary" onClick={onCreateDemo} loading={busy} iconLeft={<IconPlus size={16} />}>
            {t("approvals.createDemo")}
          </Button>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={items.length > 0 ? "warning" : "neutral"} dot>
          {t("approvals.pendingCount", { count: items.length })}
        </Badge>
        {anyProcessing && (
          <Badge tone="info" dot pulse>
            {t("approvals.processingCount", {
              count: items.filter((it) => it.processing_status === "rewriting" || it.processing_status === "sending")
                .length,
            })}
          </Badge>
        )}
        <div className="ml-auto flex items-center gap-1.5">
          {EMAIL_FILTERS.map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => setEmailFilter(key)}
              aria-pressed={emailFilter === key}
              className={cn(
                "rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors",
                emailFilter === key
                  ? "border-primary/40 bg-primary-soft text-fg"
                  : "border-border bg-surface text-muted hover:bg-surface-2",
              )}
            >
              {t(`approvals.emailFilter.${key}`, { count: counts[key] })}
            </button>
          ))}
        </div>
      </div>

      {error && <Alert tone="danger" title={t("approvals.errorTitle")}>{error}</Alert>}

      {loading ? (
        <Card>
          <CardBody className="space-y-2">
            {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-11" />)}
          </CardBody>
        </Card>
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={<IconInbox size={20} />}
          title={t("approvals.empty.title")}
          description={t("approvals.empty.description")}
          action={
            <Button variant="secondary" onClick={onCreateDemo} loading={busy} iconLeft={<IconPlus size={16} />}>
              {t("approvals.createDemo")}
            </Button>
          }
        />
      ) : (
        <Card className="overflow-hidden">
          <Table>
            <THead>
              <TR>
                <TH className="pl-5">{t("approvals.col.company")}</TH>
                <TH>{t("approvals.col.email")}</TH>
                <TH>{t("approvals.col.fit")}</TH>
                <TH>{t("approvals.col.revision")}</TH>
                <TH>{t("approvals.col.subject")}</TH>
                <TH>{t("approvals.col.status")}</TH>
                <TH align="right" className="pr-5">{t("approvals.col.action")}</TH>
              </TR>
            </THead>
            <TBody>
              {filtered.map((it) => {
                const fit = it.profile_summary.fit_score;
                // Đang chạy nền → khóa link review (state đang bị graph ghi lại).
                const running = it.processing_status === "rewriting" || it.processing_status === "sending";
                return (
                  <TR key={it.workflow_id}>
                    <TD className="pl-5 font-medium">{it.company_name}</TD>
                    <TD className="max-w-[14rem] truncate font-mono text-xs">
                      {it.contact_email ? (
                        <span className="text-muted">{it.contact_email}</span>
                      ) : (
                        <Badge tone="danger">{t("approvals.noEmail")}</Badge>
                      )}
                    </TD>
                    <TD>
                      {fit != null ? (
                        <Badge tone={fitTone(fit)}>
                          {(fit ?? 0) >= 80 && <IconFlame size={12} />}
                          {fit}
                        </Badge>
                      ) : (
                        <span className="text-subtle">—</span>
                      )}
                    </TD>
                    <TD className="tabular-nums text-muted">{it.revision_count}/3</TD>
                    <TD className="max-w-[22rem] truncate text-muted">{it.preview.subject_line}</TD>
                    <TD>
                      <ProcessingBadge item={it} t={t} />
                    </TD>
                    <TD align="right" className="pr-5">
                      {running ? (
                        <span className="text-sm text-subtle">{t("approvals.processing.locked")}</span>
                      ) : (
                        <Link
                          href={`/approvals/${it.workflow_id}`}
                          className="inline-flex items-center gap-1 text-sm font-medium text-link hover:underline"
                        >
                          {t("approvals.openReview")}
                          <IconArrowRight size={15} />
                        </Link>
                      )}
                    </TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
        </Card>
      )}
    </div>
  );
}

/** Trạng thái xử lý nền của backend sau khi reviewer bấm duyệt/từ chối. */
function ProcessingBadge({
  item,
  t,
}: {
  item: ApprovalQueueItem;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  const status = item.processing_status;
  if (status === "rewriting" || status === "sending") {
    return (
      <Badge tone="info" dot pulse>
        {t(`approvals.processing.${status}`)}
      </Badge>
    );
  }
  if (status === "failed") {
    return (
      <span title={item.processing_error ?? undefined}>
        <Badge tone="danger">{t("approvals.processing.failed")}</Badge>
      </span>
    );
  }
  return <Badge tone="warning" dot>{t("approvals.processing.waiting")}</Badge>;
}
