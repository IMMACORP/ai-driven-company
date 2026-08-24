"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  listCompanies,
  investigateCompanies,
  createWorkflowsFromCompanies,
  getSearchQuota,
  type SearchQuota,
} from "@/lib/api-client";
import { tempMeta, fitTone } from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import type { CompanySummary, LeadTemperature, InvestigationStatus } from "@/types/workflow";
import {
  PageHeader,
  Card,
  Badge,
  Button,
  Alert,
  Skeleton,
  EmptyState,
  useToast,
  IconUsers,
  IconSearch,
  IconPlus,
  IconChevronRight,
  IconRefresh,
  IconSpinner,
  type BadgeTone,
} from "@/components/ui";
import { cn } from "@/lib/cn";

type Group = "all" | LeadTemperature;
type SortKey = "recent" | "fit_desc";
/** Lọc nhanh theo cờ "công ty có email liên hệ". */
type EmailFilter = "all" | "with" | "without";

const GROUP_KEYS: Group[] = ["all", "cold", "warm", "hot"];
const SORT_KEYS: SortKey[] = ["recent", "fit_desc"];
const EMAIL_FILTERS: EmailFilter[] = ["all", "with", "without"];

const ACTIVE_STATUSES: InvestigationStatus[] = ["pending", "running"];

const STATUS_TONE: Record<InvestigationStatus, BadgeTone> = {
  pending: "neutral",
  running: "info",
  done: "success",
  failed: "danger",
};

/** Thời gian ngắn gọn (không giây) theo locale — cho cột "Điều tra gần nhất". */
function fmtShort(at: string | null | undefined, locale: string) {
  if (!at) return "";
  const d = new Date(at);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(locale === "ja" ? "ja-JP" : "vi-VN", { dateStyle: "short", timeStyle: "short" });
}

export default function CompaniesPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const [rows, setRows] = useState<CompanySummary[]>([]);
  const [group, setGroup] = useState<Group>("all");
  const [sort, setSort] = useState<SortKey>("recent");
  const [emailFilter, setEmailFilter] = useState<EmailFilter>("all");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [investigating, setInvestigating] = useState(false);
  const [creating, setCreating] = useState(false);
  const [quota, setQuota] = useState<SearchQuota | null>(null);
  const [quotaLoading, setQuotaLoading] = useState(false);

  const loadQuota = useCallback(async (manual = false) => {
    if (manual) setQuotaLoading(true);
    try {
      // manual (nút refresh) → force bỏ qua cache server; auto → dùng cache (tránh 429 Tavily).
      setQuota(await getSearchQuota({ silent: true, force: manual }));
    } catch {
      /* quota chỉ để tham khảo — lỗi thì ẩn, không chặn màn hình */
    } finally {
      if (manual) setQuotaLoading(false);
    }
  }, []);

  const loadList = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const r = await listCompanies({ limit: 500, silent });
      setRows(r.data);
      setErr(null);
    } catch (e) {
      if (!silent) setErr((e as Error).message);
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  // Poll nền khi có company đang chờ/đang điều tra → cập nhật badge realtime.
  const anyActive = useMemo(
    () => rows.some((r) => r.investigation_status && ACTIVE_STATUSES.includes(r.investigation_status)),
    [rows],
  );
  // Lấy quota lúc idle: chạy khi mount (anyActive=false) và khi lô điều tra vừa xong
  // (true→false) → số lượt còn lại cập nhật sau khi tiêu credit.
  useEffect(() => {
    if (!anyActive) loadQuota();
  }, [anyActive, loadQuota]);
  useEffect(() => {
    if (!anyActive) return;
    const id = setInterval(() => loadList(true), 4000);
    return () => clearInterval(id);
  }, [anyActive, loadList]);

  const counts = useMemo(() => {
    const c = { all: rows.length, cold: 0, warm: 0, hot: 0 };
    for (const r of rows) if (r.lead_temperature) c[r.lead_temperature]++;
    return c;
  }, [rows]);

  const emailCounts = useMemo(
    () => ({
      all: rows.length,
      with: rows.filter((r) => r.has_email).length,
      without: rows.filter((r) => !r.has_email).length,
    }),
    [rows],
  );

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = rows.filter((r) => {
      if (group !== "all" && r.lead_temperature !== group) return false;
      if (emailFilter === "with" && !r.has_email) return false;
      if (emailFilter === "without" && r.has_email) return false;
      if (needle && !r.company_name.toLowerCase().includes(needle)) return false;
      return true;
    });
    if (sort === "fit_desc") {
      // Fit cao → thấp; công ty chưa có fit_score xuống cuối (giữ thứ tự updated_at gốc).
      return [...list].sort((a, b) => (b.fit_score ?? -1) - (a.fit_score ?? -1));
    }
    return list; // "recent": giữ thứ tự backend (updated_at DESC)
  }, [rows, group, q, sort, emailFilter]);

  const allSelected = filtered.length > 0 && filtered.every((c) => selected.has(c.company_id));

  const toggleOne = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });

  const toggleAll = () =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (allSelected) filtered.forEach((c) => next.delete(c.company_id));
      else filtered.forEach((c) => next.add(c.company_id));
      return next;
    });

  const onInvestigate = async () => {
    const ids = [...selected];
    if (!ids.length) return;
    setInvestigating(true);
    try {
      const r = await investigateCompanies(ids);
      toast.success(t("companies.investigateStarted", { count: r.queued }));
      setSelected(new Set());
      // Optimistic: đánh dấu pending ngay → bật poll nền.
      setRows((prev) =>
        prev.map((c) =>
          ids.includes(c.company_id) ? { ...c, investigation_status: "pending" } : c,
        ),
      );
    } catch (e) {
      toast.error(t("companies.investigateError", { message: (e as Error).message }));
    } finally {
      setInvestigating(false);
    }
  };

  const onCreateWorkflows = async () => {
    const ids = [...selected];
    if (!ids.length) return;
    setCreating(true);
    try {
      const r = await createWorkflowsFromCompanies(ids);
      toast.success(t("companies.createWorkflowsStarted", { count: r.queued }));
      setSelected(new Set());
      // Workflow chạy nền → reload để cập nhật workflow_count khi xong dần.
      setTimeout(() => loadList(true), 4000);
      setTimeout(() => loadList(true), 12000);
    } catch (e) {
      toast.error(t("companies.createWorkflowsError", { message: (e as Error).message }));
    } finally {
      setCreating(false);
    }
  };

  const gridCols = "sm:grid-cols-[1.8fr_1.6fr_0.8fr_0.5fr_0.8fr_1fr]";

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("companies.title")}
        description={t("companies.description")}
        actions={
          !loading && (
            <div className="flex items-center gap-2">
              {/* Vùng quota chỉ hiện khi web search bật (ẩn ở nhánh demo). */}
              {quota && quota.enabled !== false && (
                <>
                  <QuotaBadge quota={quota} t={t} />
                  <button
                    type="button"
                    onClick={() => loadQuota(true)}
                    disabled={quotaLoading}
                    title={t("companies.quota.refresh")}
                    aria-label={t("companies.quota.refresh")}
                    className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border text-muted transition-colors hover:bg-surface-2 disabled:opacity-50"
                  >
                    {quotaLoading ? <IconSpinner size={14} /> : <IconRefresh size={14} />}
                  </button>
                </>
              )}
              <Badge tone="neutral">{t("companies.count", { count: rows.length })}</Badge>
            </div>
          )
        }
      />

      {err && <Alert tone="danger" title={t("companies.error")}>{err}</Alert>}

      {/* Overview theo nhóm nhiệt độ */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {GROUP_KEYS.map((key) => {
          const active = group === key;
          const meta = key === "all" ? null : tempMeta(key, locale);
          return (
            <button
              key={key}
              onClick={() => setGroup(key)}
              aria-pressed={active}
              className={cn(
                "rounded-xl border p-4 text-left transition-colors",
                active ? "border-primary/40 bg-primary-soft" : "border-border bg-surface hover:bg-surface-2",
              )}
            >
              <div className="flex items-center justify-between">
                <span className="text-[13px] font-medium text-muted">{t(`companies.groups.${key}`)}</span>
                {meta && <Badge tone={meta.tone} dot>{meta.label}</Badge>}
              </div>
              <div className="mt-2 text-2xl font-semibold tabular-nums text-fg">{counts[key]}</div>
            </button>
          );
        })}
      </div>

      {/* Toolbar: search + sort + hành động điều tra */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-1 flex-wrap items-center gap-2">
          <div className="relative max-w-sm flex-1">
            <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle">
              <IconSearch size={16} />
            </span>
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t("companies.searchPlaceholder")}
              className="h-10 w-full rounded-lg border border-border bg-surface pl-9 pr-3 text-sm text-fg outline-none placeholder:text-subtle focus:border-primary/50"
            />
          </div>
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as SortKey)}
            aria-label={t("companies.sort.label")}
            className="h-10 rounded-lg border border-border bg-surface px-3 text-sm text-fg outline-none focus:border-primary/50"
          >
            {SORT_KEYS.map((k) => (
              <option key={k} value={k}>
                {t(`companies.sort.${k}`)}
              </option>
            ))}
          </select>
          {/* Cờ "có email" — lọc nhanh công ty đã đủ điều kiện gửi outbound. */}
          <div className="flex items-center gap-1.5">
            {EMAIL_FILTERS.map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setEmailFilter(key)}
                aria-pressed={emailFilter === key}
                className={cn(
                  "h-10 rounded-lg border px-3 text-xs font-medium transition-colors",
                  emailFilter === key
                    ? "border-primary/40 bg-primary-soft text-fg"
                    : "border-border bg-surface text-muted hover:bg-surface-2",
                )}
              >
                {t(`companies.emailFilter.${key}`, { count: emailCounts[key] })}
              </button>
            ))}
          </div>
        </div>
        <div className="flex items-center gap-3">
          {selected.size > 0 && (
            <span className="text-sm text-muted">{t("companies.selectedCount", { count: selected.size })}</span>
          )}
          <Button
            variant="secondary"
            loading={investigating}
            disabled={selected.size === 0 || creating}
            onClick={onInvestigate}
            iconLeft={<IconSearch size={16} />}
          >
            {t("companies.investigate")}
          </Button>
          <Button
            variant="primary"
            loading={creating}
            disabled={selected.size === 0 || investigating}
            onClick={onCreateWorkflows}
            iconLeft={<IconPlus size={16} />}
          >
            {t("companies.createWorkflows")}
          </Button>
        </div>
      </div>

      {/* List */}
      <Card className="overflow-hidden">
        <div
          className={cn(
            "hidden items-center gap-3 border-b border-border px-4 py-2.5 text-[11px] font-medium text-subtle sm:flex",
          )}
        >
          <input
            type="checkbox"
            aria-label={t("companies.selectAll")}
            checked={allSelected}
            onChange={toggleAll}
            disabled={filtered.length === 0}
            className="h-3.5 w-3.5 shrink-0 rounded border-border-strong accent-[var(--primary)]"
          />
          <div className={cn("grid flex-1 gap-3", gridCols)}>
            <span>{t("companies.cols.company")}</span>
            <span>{t("companies.cols.email")}</span>
            <span>{t("companies.cols.group")}</span>
            <span>{t("companies.cols.fit")}</span>
            <span>{t("companies.cols.workflows")}</span>
            <span>{t("companies.cols.investigation")}</span>
          </div>
        </div>

        {loading ? (
          <div className="space-y-2 p-3">
            {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12" />)}
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-4">
            <EmptyState
              icon={<IconUsers size={20} />}
              title={t("companies.empty.title")}
              description={t("companies.empty.description")}
            />
          </div>
        ) : (
          <ul>
            {filtered.map((c) => {
              const tMeta = tempMeta(c.lead_temperature, locale);
              const checked = selected.has(c.company_id);
              return (
                <li
                  key={c.company_id}
                  className={cn(
                    "flex items-center gap-3 border-b border-border px-4 last:border-0 transition-colors",
                    checked ? "bg-primary-soft/40" : "hover:bg-surface-2",
                  )}
                >
                  <input
                    type="checkbox"
                    aria-label={c.company_name}
                    checked={checked}
                    onChange={() => toggleOne(c.company_id)}
                    className="h-3.5 w-3.5 shrink-0 rounded border-border-strong accent-[var(--primary)]"
                  />
                  <Link
                    href={`/companies/${c.company_id}`}
                    className={cn("grid flex-1 grid-cols-1 items-center gap-2 py-3 sm:gap-3", gridCols)}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate text-sm font-medium text-fg">{c.company_name}</span>
                        {c.unsubscribed_at && (
                          <Badge tone="danger">{t("companies.unsubscribed.badge")}</Badge>
                        )}
                      </div>
                      <div className="mt-0.5 truncate text-xs text-subtle">
                        {[c.industry, c.corporate_number].filter(Boolean).join(" · ") || "—"}
                      </div>
                    </div>
                    <div className="min-w-0">
                      {c.contact_email ? (
                        <span className="block truncate font-mono text-xs text-muted" title={c.contact_email}>
                          {c.contact_email}
                        </span>
                      ) : (
                        <Badge tone="danger">{t("companies.noEmail")}</Badge>
                      )}
                    </div>
                    <div className="sm:block">
                      <Badge tone={tMeta.tone} dot>{tMeta.label}</Badge>
                    </div>
                    <div
                      className={cn(
                        "text-sm font-semibold tabular-nums",
                        fitTone(c.fit_score) === "danger" && "text-danger",
                        fitTone(c.fit_score) === "warning" && "text-warning",
                        fitTone(c.fit_score) === "neutral" && "text-muted",
                      )}
                    >
                      {c.fit_score ?? "—"}
                    </div>
                    <div>
                      <Badge tone="neutral">{t("companies.workflowsCount", { count: c.workflow_count })}</Badge>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <InvestigationBadge status={c.investigation_status} t={t} />
                        {c.investigated_at && (
                          <div className="mt-0.5 truncate text-[11px] text-subtle">
                            {fmtShort(c.investigated_at, locale)}
                          </div>
                        )}
                      </div>
                      <IconChevronRight size={16} className="shrink-0 text-subtle" />
                    </div>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}

function QuotaBadge({
  quota,
  t,
}: {
  quota: SearchQuota | null;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  if (!quota || !quota.provider) return null;
  const providerKey = `companies.quota.providerName.${quota.provider}`;
  const providerLabel = t(providerKey) === providerKey ? quota.provider : t(providerKey);

  // Tavily: có số → hiện "còn X/Y" với tone theo mức còn lại.
  if (quota.remaining != null && quota.limit != null) {
    const ratio = quota.limit > 0 ? quota.remaining / quota.limit : 0;
    const tone: BadgeTone = quota.remaining === 0 ? "danger" : ratio <= 0.1 ? "warning" : "success";
    return (
      <span title={t("companies.quota.title")}>
        <Badge tone={tone} dot>
          {t("companies.quota.remaining", {
            provider: providerLabel,
            remaining: quota.remaining,
            limit: quota.limit,
          })}
        </Badge>
      </span>
    );
  }
  // Không có số (DuckDuckGo keyless / CSE / lỗi / rate-limit).
  const key =
    quota.error === "rate_limited"
      ? "companies.quota.rateLimited"
      : quota.error
        ? "companies.quota.error"
        : "companies.quota.keyless";
  return (
    <span title={t("companies.quota.title")}>
      <Badge tone={quota.error ? "warning" : "neutral"}>{t(key, { provider: providerLabel })}</Badge>
    </span>
  );
}

function InvestigationBadge({
  status,
  t,
}: {
  status?: InvestigationStatus | null;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  if (!status) return <span className="text-xs text-subtle">—</span>;
  const active = status === "pending" || status === "running";
  return (
    <Badge tone={STATUS_TONE[status]} dot pulse={active}>
      {t(`companies.status.${status}`)}
    </Badge>
  );
}
