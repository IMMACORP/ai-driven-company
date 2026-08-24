"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { listAudit, type AuditEntry, type AuditCategory, type AuditLevel } from "@/lib/api-client";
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
  Dialog,
  Button,
  IconShield,
  IconSearch,
  IconChevronRight,
  type BadgeTone,
} from "@/components/ui";
import { cn } from "@/lib/cn";

const PERIODS = [
  { key: 1, labelKey: "audit.periods.today" },
  { key: 7, labelKey: "audit.periods.days7" },
  { key: 30, labelKey: "audit.periods.days30" },
];

const CATEGORY_TONE: Record<AuditCategory, BadgeTone> = {
  workflow: "neutral",
  approval: "primary",
  llm: "info",
  tool: "info",
  email: "success",
  scan: "warning",
  api: "danger",
  system: "danger",
};

const LEVEL_TONE: Record<AuditLevel, BadgeTone> = {
  info: "neutral",
  success: "success",
  warning: "warning",
  error: "danger",
};

function fmt(at?: string | null) {
  if (!at) return "—";
  // Backend trả ISO UTC (kèm offset). Nếu chuỗi thiếu offset → coi là UTC (phòng thủ)
  // để không bị JS diễn giải nhầm thành giờ local. Hiển thị theo timezone của trình
  // duyệt + kèm tên timezone (vd "GMT+7") → đọc ra đúng giờ xuất log thực tế.
  const hasTz = /([zZ])|([+-]\d\d:?\d\d)$/.test(at);
  const d = new Date(hasTz ? at : `${at}Z`);
  if (Number.isNaN(d.getTime())) return at;
  // dateStyle/timeStyle KHÔNG dùng chung được với timeZoneName → khai báo từng thành phần.
  return d.toLocaleString("en-GB", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
    timeZoneName: "short",
  });
}

function DetailCell({ row }: { row: AuditEntry }) {
  // Lỗi API/hệ thống: nội dung thật nằm ở message (summary) → in thẳng ra cột chi tiết.
  if (row.category === "system" || row.category === "api") {
    return (
      <span className="block max-w-[26rem] truncate text-xs text-fg" title={row.summary ?? ""}>
        {row.summary || "—"}
      </span>
    );
  }
  const d = row.detail;
  if (!d || typeof d !== "object" || !Object.keys(d).length) {
    return <span className="text-xs text-muted">—</span>;
  }
  const text = Object.entries(d)
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .slice(0, 5)
    .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(", ");
  return <span className="block max-w-[22rem] truncate text-xs text-muted" title={text}>{text || "—"}</span>;
}

export default function AuditPage() {
  const { t } = useI18n();
  const [days, setDays] = useState(7);
  const [category, setCategory] = useState<string>("");
  const [q, setQ] = useState("");
  const [qDebounced, setQDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [categories, setCategories] = useState<AuditCategory[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [total, setTotal] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [selected, setSelected] = useState<AuditEntry | null>(null);

  // debounce ô tìm kiếm
  useEffect(() => {
    const id = setTimeout(() => setQDebounced(q.trim()), 350);
    return () => clearTimeout(id);
  }, [q]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await listAudit({ days, category: category || undefined, q: qDebounced || undefined, page, limit: 50 });
      setRows(r.data);
      setCategories(r.meta.categories);
      setCounts(r.meta.category_counts);
      setTotal(r.meta.total);
      setHasNext(r.meta.has_next);
      setErr(null);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [days, category, qDebounced, page]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setPage(1);
  }, [days, category, qDebounced]);

  const totalAll = useMemo(() => Object.values(counts).reduce((a, b) => a + b, 0), [counts]);

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("audit.title")}
        description={t("audit.description")}
        actions={!loading && <Badge tone="neutral">{t("audit.entries", { count: total })}</Badge>}
      />

      {err && <Alert tone="danger" title={t("audit.error")}>{err}</Alert>}

      {/* Period */}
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
        <div className="relative ml-auto w-full max-w-xs">
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle">
            <IconSearch size={16} />
          </span>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("audit.searchPlaceholder")}
            className="h-9 w-full rounded-lg border border-border bg-surface pl-9 pr-3 text-sm text-fg outline-none placeholder:text-subtle focus:border-primary/50"
          />
        </div>
      </div>

      {/* Category filter chips (với số đếm) */}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => setCategory("")}
          className={cn(
            "rounded-full border px-3 py-1 text-[13px] font-medium transition-colors",
            category === "" ? "border-primary/40 bg-primary-soft text-primary" : "border-border text-muted hover:bg-surface-2",
          )}
        >
          {t("audit.allCategories")} · {totalAll}
        </button>
        {categories.map((c) => {
          const active = category === c;
          const n = counts[c] ?? 0;
          return (
            <button
              key={c}
              type="button"
              onClick={() => setCategory(c)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] font-medium transition-colors",
                active ? "border-primary/40 bg-primary-soft text-primary" : "border-border text-muted hover:bg-surface-2",
              )}
            >
              <Badge tone={CATEGORY_TONE[c]} dot className="border-0 bg-transparent px-0 py-0">
                {t(`audit.category.${c}`)}
              </Badge>
              <span className="tabular-nums text-subtle">{n}</span>
            </button>
          );
        })}
      </div>

      <Card>
        <CardHeader title={t("audit.title")} icon={<IconShield size={18} />} />
        <CardBody className="p-0">
          {loading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-10" />)}
            </div>
          ) : rows.length === 0 ? (
            <div className="p-6">
              <EmptyState icon={<IconShield size={20} />} title={t("audit.empty.title")} description={t("audit.empty.description")} />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <THead>
                  <TR>
                    <TH>{t("audit.col.time")}</TH>
                    <TH>{t("audit.col.category")}</TH>
                    <TH>{t("audit.col.level")}</TH>
                    <TH>{t("audit.col.event")}</TH>
                    <TH>{t("audit.col.actor")}</TH>
                    <TH>{t("audit.col.company")}</TH>
                    <TH>{t("audit.col.detail")}</TH>
                  </TR>
                </THead>
                <TBody>
                  {rows.map((row) => (
                    <TR key={row.id} interactive onClick={() => setSelected(row)}>
                      <TD className="whitespace-nowrap text-xs text-muted">{fmt(row.at)}</TD>
                      <TD>
                        <Badge tone={CATEGORY_TONE[row.category] ?? "neutral"} dot>
                          {t(`audit.category.${row.category}`)}
                        </Badge>
                      </TD>
                      <TD>
                        <Badge tone={LEVEL_TONE[row.level] ?? "neutral"}>{t(`audit.level.${row.level}`)}</Badge>
                      </TD>
                      <TD className="whitespace-nowrap font-mono text-xs">{row.event_type ?? "—"}</TD>
                      <TD className="font-mono text-xs text-muted">{row.actor ?? "—"}</TD>
                      <TD>
                        <div className="max-w-[10rem] truncate text-sm">{row.company_name ?? "—"}</div>
                        {row.workflow_id && (
                          <Link
                            href={`/workflow?id=${row.workflow_id}`}
                            onClick={(e) => e.stopPropagation()}
                            className="text-xs text-primary hover:underline"
                          >
                            {t("audit.workflowLink")}
                          </Link>
                        )}
                      </TD>
                      <TD>
                        <div className="flex items-center gap-1">
                          <DetailCell row={row} />
                          <IconChevronRight size={14} className="shrink-0 text-subtle" />
                        </div>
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
            {t("audit.pagination.previous")}
          </button>
          <span className="text-sm text-muted">
            {t("audit.pagination.page", { page, shown: rows.length, total })}
          </span>
          <button
            type="button"
            disabled={!hasNext}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-lg border border-border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            {t("audit.pagination.next")}
          </button>
        </div>
      )}

      <AuditDetailDialog entry={selected} onClose={() => setSelected(null)} />
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] font-medium uppercase tracking-wide text-subtle">{label}</div>
      <div className="mt-0.5 text-sm text-fg break-words">{children}</div>
    </div>
  );
}

function AuditDetailDialog({ entry, onClose }: { entry: AuditEntry | null; onClose: () => void }) {
  const { t } = useI18n();
  if (!entry) return null;
  const traceback = typeof entry.detail?.traceback === "string" ? (entry.detail.traceback as string) : null;
  const rest = Object.fromEntries(
    Object.entries(entry.detail ?? {}).filter(([k, v]) => k !== "traceback" && v !== null && v !== undefined && v !== ""),
  );
  const hasRest = Object.keys(rest).length > 0;
  return (
    <Dialog
      open={!!entry}
      onClose={onClose}
      title={t("audit.detailTitle")}
      className="max-w-2xl"
      footer={<Button variant="secondary" onClick={onClose} data-autofocus>{t("audit.close")}</Button>}
    >
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Field label={t("audit.col.time")}>{fmt(entry.at)}</Field>
          <Field label={t("audit.col.category")}>
            <Badge tone={CATEGORY_TONE[entry.category] ?? "neutral"} dot>{t(`audit.category.${entry.category}`)}</Badge>
          </Field>
          <Field label={t("audit.col.level")}>
            <Badge tone={LEVEL_TONE[entry.level] ?? "neutral"}>{t(`audit.level.${entry.level}`)}</Badge>
          </Field>
          <Field label={t("audit.col.event")}><span className="font-mono text-xs">{entry.event_type ?? "—"}</span></Field>
          <Field label={t("audit.col.actor")}><span className="font-mono text-xs">{entry.actor ?? "—"}</span></Field>
          <Field label={t("audit.col.company")}>
            {entry.company_name ?? "—"}
            {entry.workflow_id && (
              <Link href={`/workflow?id=${entry.workflow_id}`} className="ml-2 text-xs text-primary hover:underline">
                {t("audit.workflowLink")}
              </Link>
            )}
          </Field>
        </div>

        <div>
          <div className="text-[11px] font-medium uppercase tracking-wide text-subtle">{t("audit.col.summary")}</div>
          <p className="mt-1 whitespace-pre-wrap break-words text-sm text-fg">{entry.summary || "—"}</p>
        </div>

        {traceback && (
          <div>
            <div className="text-[11px] font-medium uppercase tracking-wide text-subtle">{t("audit.traceback")}</div>
            <pre className="mt-1 max-h-72 overflow-auto rounded-lg border border-border bg-surface-2 p-3 text-[11px] leading-relaxed text-fg">
              {traceback}
            </pre>
          </div>
        )}

        {hasRest && (
          <div>
            <div className="text-[11px] font-medium uppercase tracking-wide text-subtle">{t("audit.col.detail")}</div>
            <pre className="mt-1 max-h-72 overflow-auto rounded-lg border border-border bg-surface-2 p-3 text-[11px] leading-relaxed text-fg">
              {JSON.stringify(rest, null, 2)}
            </pre>
          </div>
        )}
      </div>
    </Dialog>
  );
}
