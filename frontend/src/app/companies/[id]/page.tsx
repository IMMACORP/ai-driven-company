"use client";

import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { getCompany, updateCompany, investigateCompanies, createWorkflowsFromCompanies, type CompanyUpdate } from "@/lib/api-client";
import { tempMeta, fitTone, nodeLabel, pipelineStatusMeta } from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import { withUpdateSuffix } from "@/lib/displayName";
import type { CompanyDetail, InvestigationStatus, LeadTemperature } from "@/types/workflow";
import {
  Card,
  CardHeader,
  CardBody,
  Badge,
  Button,
  Alert,
  Skeleton,
  EmptyState,
  Field,
  Input,
  Textarea,
  Select,
  useToast,
  IconArrowLeft,
  IconFlame,
  IconActivity,
  IconWorkflow,
  IconChevronRight,
  IconSearch,
  IconPlus,
  IconCheck,
  IconX,
  type BadgeTone,
} from "@/components/ui";
import { cn } from "@/lib/cn";

const STATUS_TONE: Record<InvestigationStatus, BadgeTone> = {
  pending: "neutral",
  running: "info",
  done: "success",
  failed: "danger",
};
const ACTIVE_STATUSES: InvestigationStatus[] = ["pending", "running"];
const TEMPERATURES: LeadTemperature[] = ["cold", "warm", "hot"];

function fmt(at: string | null | undefined, locale: string) {
  if (!at) return "";
  const d = new Date(at);
  const tag = locale === "ja" ? "ja-JP" : "vi-VN";
  return Number.isNaN(d.getTime()) ? at : d.toLocaleString(tag, { dateStyle: "short", timeStyle: "short" });
}

/** Bỏ scheme + "www." cho gọn khi hiển thị URL. */
function prettyUrl(url: string) {
  return url.replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/$/, "");
}

/** Đảm bảo URL có scheme để href hoạt động (người dùng nhập "example.com"). */
function ensureHttp(url: string) {
  return /^https?:\/\//i.test(url) ? url : `https://${url}`;
}

/** Nhãn provider — dịch nếu có mapping, else hiện raw (t() trả về key khi thiếu). */
function providerLabel(provider: string, t: (k: string) => string) {
  const key = `companyDetail.sources.providerName.${provider}`;
  const label = t(key);
  return label === key ? provider : label;
}

// ── Edit form state (chuỗi cho input; convert khi save) ──
interface FormState {
  company_name: string;
  industry: string;
  address: string;
  corporate_number: string;
  contact_email: string;
  budget: string;
  timing: string;
  employee_count: string;
  founded_year: string;
  fit_score: string;
  lead_temperature: LeadTemperature | "";
  pain_points: string;
  website: string;
  linkedin_url: string;
  ai_readiness_score: string;
  dx_maturity: string;
  recommended_service: string;
  last_news: string;
  followup_status: string;
  next_action: string;
  meeting_probability: string;
}

const str = (v: string | number | null | undefined) => (v == null ? "" : String(v));

function toForm(c: CompanyDetail): FormState {
  return {
    company_name: str(c.company_name),
    industry: str(c.industry),
    address: str(c.address),
    corporate_number: str(c.corporate_number),
    contact_email: str(c.contact_email),
    budget: str(c.budget),
    timing: str(c.timing),
    employee_count: str(c.employee_count),
    founded_year: str(c.founded_year),
    fit_score: str(c.fit_score),
    lead_temperature: c.lead_temperature ?? "",
    pain_points: (c.pain_points ?? []).join("\n"),
    website: str(c.website),
    linkedin_url: str(c.linkedin_url),
    ai_readiness_score: str(c.ai_readiness_score),
    dx_maturity: str(c.dx_maturity),
    recommended_service: str(c.recommended_service),
    last_news: str(c.last_news),
    followup_status: str(c.followup_status),
    next_action: str(c.next_action),
    meeting_probability: str(c.meeting_probability),
  };
}

const numOrNull = (v: string): number | null => {
  const s = v.trim();
  if (s === "") return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
};

function toPatch(f: FormState): CompanyUpdate {
  return {
    company_name: f.company_name.trim(),
    industry: f.industry.trim(),
    address: f.address.trim(),
    corporate_number: f.corporate_number.trim(),
    contact_email: f.contact_email.trim(),
    budget: f.budget.trim(),
    timing: f.timing.trim(),
    employee_count: numOrNull(f.employee_count),
    founded_year: numOrNull(f.founded_year),
    fit_score: numOrNull(f.fit_score),
    lead_temperature: f.lead_temperature || undefined,
    pain_points: f.pain_points.split("\n").map((s) => s.trim()).filter(Boolean),
    website: f.website.trim(),
    linkedin_url: f.linkedin_url.trim(),
    ai_readiness_score: numOrNull(f.ai_readiness_score),
    dx_maturity: f.dx_maturity.trim(),
    recommended_service: f.recommended_service.trim(),
    last_news: f.last_news.trim(),
    followup_status: f.followup_status.trim(),
    next_action: f.next_action.trim(),
    meeting_probability: numOrNull(f.meeting_probability),
  };
}

export default function CompanyDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { t, locale } = useI18n();
  const toast = useToast();
  const { id } = use(params);
  const [company, setCompany] = useState<CompanyDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [investigating, setInvestigating] = useState(false);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<FormState | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(
    async (silent = false) => {
      try {
        const c = await getCompany(id);
        setCompany(c);
        setErr(null);
      } catch (e) {
        if (!silent) setErr((e as Error).message);
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [id],
  );

  useEffect(() => {
    load();
  }, [load]);

  // Poll khi công ty đang chờ/đang điều tra → cập nhật badge + Nguồn điều tra realtime.
  // Tạm dừng poll khi đang sửa để không đè form người dùng.
  const status = company?.investigation_status;
  const active = !!status && ACTIVE_STATUSES.includes(status);
  useEffect(() => {
    if (!active || editing) return;
    const iv = setInterval(() => load(true), 4000);
    return () => clearInterval(iv);
  }, [active, editing, load]);

  const onInvestigate = async () => {
    setInvestigating(true);
    try {
      const r = await investigateCompanies([id]);
      toast.success(t("companies.investigateStarted", { count: r.queued }));
      // Optimistic: bật trạng thái pending ngay → poll tiếp quản.
      setCompany((c) => (c ? { ...c, investigation_status: "pending" } : c));
    } catch (e) {
      toast.error(t("companies.investigateError", { message: (e as Error).message }));
    } finally {
      setInvestigating(false);
    }
  };

  const onCreateWorkflow = async () => {
    setCreating(true);
    try {
      const r = await createWorkflowsFromCompanies([id]);
      toast.success(t("companies.createWorkflowsStarted", { count: r.queued }));
      // Workflow chạy nền → refetch dần để hiện workflow mới + workflow_count.
      setTimeout(() => load(true), 4000);
      setTimeout(() => load(true), 12000);
    } catch (e) {
      toast.error(t("companies.createWorkflowsError", { message: (e as Error).message }));
    } finally {
      setCreating(false);
    }
  };

  const startEdit = () => {
    if (!company) return;
    setForm(toForm(company));
    setEditing(true);
  };
  const cancelEdit = () => {
    setEditing(false);
    setForm(null);
  };
  const setField = <K extends keyof FormState>(k: K, v: FormState[K]) =>
    setForm((f) => (f ? { ...f, [k]: v } : f));

  const onSave = async () => {
    if (!form) return;
    setSaving(true);
    try {
      const updated = await updateCompany(id, toPatch(form));
      setCompany(updated);
      setEditing(false);
      setForm(null);
      toast.success(t("companyDetail.edit.saved"));
    } catch (e) {
      toast.error(t("companyDetail.edit.error", { message: (e as Error).message }));
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-9 w-40" />
        <Skeleton className="h-24" />
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(30%,0.5fr)]">
          <Skeleton className="h-64" />
          <Skeleton className="h-64" />
        </div>
      </div>
    );
  }

  if (err || !company) {
    return (
      <div className="space-y-4">
        <BackLink label={t("companyDetail.back")} />
        <Alert tone="danger" title={t("companyDetail.loadError")}>{err ?? t("companyDetail.notFound")}</Alert>
      </div>
    );
  }

  const name = company.company_name || t("companyDetail.unnamed");
  const fit = company.fit_score ?? undefined;
  const tMeta = tempMeta(company.lead_temperature, locale);

  const activities = [...company.activities].sort((a, b) => (b.at ?? "").localeCompare(a.at ?? ""));

  return (
    // PC: khóa trang vào đúng 1 màn hình (viewport − header 4rem − padding main 4rem);
    // hai cột tự cuộn bên trong nên không còn scroll cả trang. Mobile giữ dòng chảy dọc.
    <div className="space-y-5 lg:flex lg:h-[calc(100vh-8rem)] lg:flex-col lg:space-y-3 lg:overflow-hidden">
      <BackLink label={t("companyDetail.back")} />

      {/* Đã hủy nhận email (配信停止) → không gửi được cho công ty này nữa. */}
      {company.unsubscribed_at && (
        <Alert tone="danger" title={t("companyDetail.unsubscribed.title")}>
          {t("companyDetail.unsubscribed.body")}
        </Alert>
      )}

      {/* Header */}
      <Card className="p-5 lg:shrink-0 lg:p-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-xl font-semibold text-fg">{name}</h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[13px] text-muted">
              <Badge tone={tMeta.tone} dot>{tMeta.label}</Badge>
              {company.unsubscribed_at && (
                <Badge tone="danger">{t("companyDetail.unsubscribed.badge")}</Badge>
              )}
              <span>{company.industry || "—"}</span>
              <Badge tone="neutral">{t("companyDetail.workflows.count", { count: company.workflow_count })}</Badge>
            </div>
          </div>
          <div className="text-right">
            <div className="text-xs text-muted">{t("companyDetail.fitScore")}</div>
            <div
              className={cn(
                "text-3xl font-semibold tabular-nums",
                fitTone(fit) === "danger" && "text-danger",
                fitTone(fit) === "warning" && "text-warning",
                fitTone(fit) === "neutral" && "text-fg",
              )}
            >
              {fit ?? "—"}
            </div>
          </div>
        </div>
      </Card>

      {/* Cột phải (workflow + hoạt động) tối thiểu 30% bề ngang; cột trái nhận phần còn lại
          nhưng không được ép cột phải hẹp hơn ngưỡng đó. */}
      <div className="grid gap-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_minmax(30%,0.5fr)]">
        {/* Left column — cuộn riêng để trang không dài ra */}
        <div className="space-y-4 lg:min-h-0 lg:space-y-3 lg:overflow-y-auto lg:pr-1">
          {editing && form ? (
            <EditForm form={form} setField={setField} saving={saving} onSave={onSave} onCancel={cancelEdit} locale={locale} t={t} />
          ) : (
            <>
              {/* Thông tin công ty (override attrs + trường mở rộng) */}
              <Card>
                <CardHeader
                  title={t("companyDetail.attributes.title")}
                  action={
                    <Button variant="secondary" size="sm" onClick={startEdit}>
                      {t("companyDetail.edit.edit")}
                    </Button>
                  }
                />
                {/* 2 cột: label/value nằm gần nhau thay vì dàn hết bề ngang (và card thấp đi
                    một nửa → vừa 1 màn hình). Địa chỉ dài → cho chiếm cả hàng. */}
                <CardBody className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
                  <EmailRow label={t("companyDetail.attributes.contactEmail")} email={company.contact_email} />
                  {/* website = trang chủ do agent Điều tra tìm ra (enrichment.homepage_url). */}
                  <LinkRow label={t("companyDetail.attributes.website")} url={company.website} />
                  <LinkRow label={t("companyDetail.attributes.linkedin")} url={company.linkedin_url} />
                  <ReadRow label={t("companyDetail.attributes.budget")} value={company.budget} t={t} />
                  <ReadRow label={t("companyDetail.attributes.timing")} value={company.timing} t={t} />
                  <ReadRow label={t("companyDetail.attributes.employees")} value={company.employee_count} t={t} />
                  <ReadRow label={t("companyDetail.attributes.foundedYear")} value={company.founded_year} t={t} />
                  <ReadRow label={t("companyDetail.attributes.corporateNumber")} value={company.corporate_number} t={t} />
                  <ReadRow label={t("companyDetail.attributes.address")} value={company.address} t={t} className="sm:col-span-2" />
                </CardBody>
              </Card>

              {/* Đánh giá AI/DX & theo dõi (trường mở rộng) */}
              <Card>
                <CardHeader title={t("companyDetail.assessment.title")} icon={<IconActivity size={18} />} />
                <CardBody className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
                  <ReadRow label={t("companyDetail.assessment.aiReadiness")} value={company.ai_readiness_score} t={t} />
                  <ReadRow label={t("companyDetail.assessment.dxMaturity")} value={company.dx_maturity} t={t} />
                  <ReadRow
                    label={t("companyDetail.assessment.meetingProbability")}
                    value={company.meeting_probability != null ? `${company.meeting_probability}%` : null}
                    t={t}
                  />
                  <ReadRow label={t("companyDetail.assessment.recommendedService")} value={company.recommended_service} t={t} />
                  <ReadRow label={t("companyDetail.assessment.followupStatus")} value={company.followup_status} t={t} />
                  <ReadRow label={t("companyDetail.assessment.nextAction")} value={company.next_action} t={t} />
                  {/* Tin tức mới nhất: câu dài → cả hàng, tránh xuống dòng lắt nhắt trong nửa cột. */}
                  <ReadRow label={t("companyDetail.assessment.lastNews")} value={company.last_news} t={t} className="sm:col-span-2" />
                </CardBody>
              </Card>

              {/* Pain points (override) */}
              <Card>
                <CardHeader title={t("companyDetail.painPoints.title")} icon={<IconFlame size={18} />} />
                <CardBody>
                  {company.pain_points.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
                      {company.pain_points.map((p, i) => (
                        <span key={i} className="rounded-md bg-surface-2 px-2.5 py-1 text-[13px] text-muted">
                          {p}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-muted">{t("companyDetail.painPoints.empty")}</p>
                  )}
                </CardBody>
              </Card>
            </>
          )}

          {/* Nguồn điều tra (enrichment: homepage / liên hệ / web findings) */}
          <SourcesCard
            enrichment={company.enrichment}
            status={company.investigation_status}
            error={company.investigation_error}
            investigatedAt={company.investigated_at}
            investigating={investigating}
            onInvestigate={onInvestigate}
            locale={locale}
            t={t}
          />
        </div>

        {/* Right column — cuộn riêng */}
        <div className="space-y-4 lg:min-h-0 lg:space-y-3 lg:overflow-y-auto lg:pr-1">
          {/* Workflows của company */}
          <Card>
            <CardHeader
              title={t("companyDetail.workflows.title")}
              icon={<IconWorkflow size={18} />}
              action={
                <Button
                  variant="secondary"
                  size="sm"
                  loading={creating}
                  onClick={onCreateWorkflow}
                  iconLeft={<IconPlus size={14} />}
                >
                  {t("companyDetail.workflows.create")}
                </Button>
              }
            />
            <CardBody className="p-0">
              {company.workflows.length === 0 ? (
                <div className="p-4">
                  <EmptyState
                    title={t("companyDetail.workflows.emptyTitle")}
                    description={t("companyDetail.workflows.emptyDescription")}
                  />
                </div>
              ) : (
                <ul>
                  {company.workflows.map((w) => {
                    const sMeta = pipelineStatusMeta(w.pipeline_status, locale);
                    return (
                      <li key={w.workflow_id} className="border-b border-border last:border-0">
                        <Link
                          href={`/workflow?id=${w.workflow_id}`}
                          className="flex items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-surface-2"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[13px] font-medium text-fg">
                              {withUpdateSuffix(w.company_name, w.name_dedupe_date, t)}
                            </div>
                            <div className="mt-0.5 truncate text-xs text-subtle">
                              {t("companyDetail.workflows.fit")} {w.fit_score ?? "—"} · {nodeLabel(w.current_node, locale)}
                            </div>
                          </div>
                          <div className="flex shrink-0 items-center gap-2">
                            <Badge tone={sMeta.tone} dot pulse={sMeta.pulse}>
                              <span className="truncate">{sMeta.label}</span>
                            </Badge>
                            <IconChevronRight size={16} className="text-subtle" />
                          </div>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              )}
            </CardBody>
          </Card>

          {/* Hoạt động (append: mail/offer) */}
          <Card>
            <CardHeader title={t("companyDetail.activities.title")} icon={<IconActivity size={18} />} />
            <CardBody>
              {activities.length === 0 ? (
                <EmptyState
                  title={t("companyDetail.activities.emptyTitle")}
                  description={t("companyDetail.activities.emptyDescription")}
                />
              ) : (
                <ol className="relative ml-1 space-y-3 border-l border-border pl-4">
                  {activities.map((a, i) => (
                    <li key={i} className="relative">
                      <span className="absolute -left-[21px] top-1 h-2.5 w-2.5 rounded-full border-2 border-surface bg-info" />
                      <div className="text-[13px] font-medium text-fg">
                        {t(`companyDetail.activities.${a.title}`) || a.title}
                      </div>
                      {a.detail && (
                        <div className="mt-0.5 rounded-md bg-surface-2 px-2.5 py-1.5 text-xs text-muted">{a.detail}</div>
                      )}
                      {a.at && <div className="mt-0.5 text-[11px] text-subtle">{fmt(a.at, locale)}</div>}
                    </li>
                  ))}
                </ol>
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}

function BackLink({ label }: { label: string }) {
  return (
    <Link
      href="/companies"
      className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-fg"
    >
      <IconArrowLeft size={16} /> {label}
    </Link>
  );
}

function Row({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-center justify-between gap-3 border-b border-border pb-2.5 last:border-0 last:pb-0", className)}>
      <span className="shrink-0 text-[13px] text-muted">{label}</span>
      {children}
    </div>
  );
}

function ReadRow({
  label,
  value,
  t,
  className,
}: {
  label: string;
  value: string | number | null | undefined;
  t: (k: string) => string;
  className?: string;
}) {
  return (
    <Row label={label} className={className}>
      <span className="min-w-0 truncate text-right text-sm text-fg" title={value != null ? String(value) : undefined}>
        {value != null && value !== "" ? value : t("companyDetail.attributes.empty")}
      </span>
    </Row>
  );
}

function EmailRow({ label, email }: { label: string; email: string | null | undefined }) {
  return (
    <Row label={label}>
      {email ? (
        <a href={`mailto:${email}`} className="min-w-0 truncate text-sm text-primary hover:underline" title={email}>
          {email}
        </a>
      ) : (
        <span className="text-sm text-fg">—</span>
      )}
    </Row>
  );
}

function LinkRow({ label, url }: { label: string; url: string | null | undefined }) {
  return (
    <Row label={label}>
      {url ? (
        <a
          href={ensureHttp(url)}
          target="_blank"
          rel="noopener noreferrer"
          className="max-w-[65%] truncate text-sm text-primary hover:underline"
        >
          {prettyUrl(url)}
        </a>
      ) : (
        <span className="text-sm text-fg">—</span>
      )}
    </Row>
  );
}

function EditForm({
  form,
  setField,
  saving,
  onSave,
  onCancel,
  locale,
  t,
}: {
  form: FormState;
  setField: <K extends keyof FormState>(k: K, v: FormState[K]) => void;
  saving: boolean;
  onSave: () => void;
  onCancel: () => void;
  locale: string;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  return (
    <Card>
      <CardHeader
        title={t("companyDetail.edit.title")}
        action={
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={onCancel} disabled={saving} iconLeft={<IconX size={14} />}>
              {t("companyDetail.edit.cancel")}
            </Button>
            <Button variant="primary" size="sm" loading={saving} onClick={onSave} iconLeft={<IconCheck size={14} />}>
              {t("companyDetail.edit.save")}
            </Button>
          </div>
        }
      />
      <CardBody className="space-y-4">
        <Field label={t("companyDetail.attributes.name")} htmlFor="c-name">
          <Input id="c-name" value={form.company_name} onChange={(e) => setField("company_name", e.target.value)} />
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label={t("companyDetail.attributes.industry")} htmlFor="c-industry">
            <Input id="c-industry" value={form.industry} onChange={(e) => setField("industry", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.attributes.corporateNumber")} htmlFor="c-corp">
            <Input id="c-corp" value={form.corporate_number} onChange={(e) => setField("corporate_number", e.target.value)} />
          </Field>
        </div>
        <Field label={t("companyDetail.attributes.address")} htmlFor="c-address">
          <Input id="c-address" value={form.address} onChange={(e) => setField("address", e.target.value)} />
        </Field>
        <Field label={t("companyDetail.attributes.contactEmail")} htmlFor="c-email">
          <Input
            id="c-email"
            type="email"
            value={form.contact_email}
            placeholder="info@example.co.jp"
            onChange={(e) => setField("contact_email", e.target.value)}
          />
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label={t("companyDetail.attributes.website")} htmlFor="c-website">
            <Input id="c-website" value={form.website} placeholder="https://…" onChange={(e) => setField("website", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.attributes.linkedin")} htmlFor="c-linkedin">
            <Input id="c-linkedin" value={form.linkedin_url} placeholder="https://linkedin.com/company/…" onChange={(e) => setField("linkedin_url", e.target.value)} />
          </Field>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label={t("companyDetail.attributes.budget")} htmlFor="c-budget">
            <Input id="c-budget" value={form.budget} onChange={(e) => setField("budget", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.attributes.timing")} htmlFor="c-timing">
            <Input id="c-timing" value={form.timing} onChange={(e) => setField("timing", e.target.value)} />
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Field label={t("companyDetail.attributes.employees")} htmlFor="c-emp">
            <Input id="c-emp" type="number" value={form.employee_count} onChange={(e) => setField("employee_count", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.attributes.foundedYear")} htmlFor="c-founded">
            <Input id="c-founded" type="number" value={form.founded_year} onChange={(e) => setField("founded_year", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.fitScore")} htmlFor="c-fit" hint="0–100">
            <Input id="c-fit" type="number" min={0} max={100} value={form.fit_score} onChange={(e) => setField("fit_score", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.attributes.temperature")} htmlFor="c-temp">
            <Select id="c-temp" value={form.lead_temperature} onChange={(e) => setField("lead_temperature", e.target.value as FormState["lead_temperature"])}>
              <option value="">—</option>
              {TEMPERATURES.map((tp) => (
                <option key={tp} value={tp}>{tempMeta(tp, locale as "vi" | "ja").label}</option>
              ))}
            </Select>
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Field label={t("companyDetail.assessment.aiReadiness")} htmlFor="c-ai" hint="0–100">
            <Input id="c-ai" type="number" min={0} max={100} value={form.ai_readiness_score} onChange={(e) => setField("ai_readiness_score", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.assessment.dxMaturity")} htmlFor="c-dx">
            <Input id="c-dx" value={form.dx_maturity} onChange={(e) => setField("dx_maturity", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.assessment.meetingProbability")} htmlFor="c-meet" hint="0–100">
            <Input id="c-meet" type="number" min={0} max={100} value={form.meeting_probability} onChange={(e) => setField("meeting_probability", e.target.value)} />
          </Field>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label={t("companyDetail.assessment.recommendedService")} htmlFor="c-rec">
            <Input id="c-rec" value={form.recommended_service} onChange={(e) => setField("recommended_service", e.target.value)} />
          </Field>
          <Field label={t("companyDetail.assessment.followupStatus")} htmlFor="c-follow">
            <Input id="c-follow" value={form.followup_status} onChange={(e) => setField("followup_status", e.target.value)} />
          </Field>
        </div>
        <Field label={t("companyDetail.assessment.nextAction")} htmlFor="c-next">
          <Input id="c-next" value={form.next_action} onChange={(e) => setField("next_action", e.target.value)} />
        </Field>
        <Field label={t("companyDetail.assessment.lastNews")} htmlFor="c-news">
          <Textarea id="c-news" rows={2} value={form.last_news} onChange={(e) => setField("last_news", e.target.value)} />
        </Field>
        <Field label={t("companyDetail.painPoints.title")} htmlFor="c-pains" hint={t("companyDetail.edit.painPointsHint")}>
          <Textarea id="c-pains" rows={3} value={form.pain_points} onChange={(e) => setField("pain_points", e.target.value)} />
        </Field>
      </CardBody>
    </Card>
  );
}

function SourcesCard({
  enrichment,
  status,
  error,
  investigatedAt,
  investigating,
  onInvestigate,
  locale,
  t,
}: {
  enrichment?: CompanyDetail["enrichment"];
  status?: InvestigationStatus | null;
  error?: string | null;
  investigatedAt?: string | null;
  investigating: boolean;
  onInvestigate: () => void;
  locale: string;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  const e = enrichment;
  const findings = e?.web_findings ?? [];
  const emailCount = e?.emails?.length ?? 0;
  const hasAny = !!(e && (e.homepage_url || e.contact_email || emailCount > 0 || findings.length > 0));
  const active = !!status && ACTIVE_STATUSES.includes(status);
  // Điều tra chạy xong nhưng LLM không tổng hợp (không có text / call lỗi) → dữ liệu chỉ
  // suy từ keyword, dễ bị hiểu nhầm là kết quả điều tra thật.
  const heuristicOnly = status === "done" && e?.rationale === "heuristic";

  return (
    <Card>
      <CardHeader
        title={t("companyDetail.sources.title")}
        icon={<IconSearch size={18} />}
        action={
          <div className="flex items-center gap-2">
            {status && (
              <Badge tone={STATUS_TONE[status]} dot pulse={active}>
                {t(`companies.status.${status}`)}
              </Badge>
            )}
            <Button
              variant="secondary"
              size="sm"
              loading={investigating || active}
              disabled={investigating || active}
              onClick={onInvestigate}
              iconLeft={<IconSearch size={14} />}
            >
              {t("companies.investigate")}
            </Button>
          </div>
        }
      />
      <CardBody className="space-y-3">
        {/* Không lấy được nguồn nào → điều tra coi như thất bại, hiện lý do để còn thử lại. */}
        {status === "failed" && (
          <Alert tone="danger" title={t("companyDetail.sources.failedTitle")}>
            {error || t("companyDetail.sources.failedBody")}
          </Alert>
        )}
        {heuristicOnly && (
          <Alert tone="warning" title={t("companyDetail.sources.heuristicTitle")}>
            {t("companyDetail.sources.heuristicBody")}
            {e?.search_error ? ` (${e.search_error})` : ""}
          </Alert>
        )}
        {investigatedAt && (
          <Row label={t("companyDetail.sources.investigatedAt")}>
            <span className="text-sm text-fg">{fmt(investigatedAt, locale)}</span>
          </Row>
        )}
        {!hasAny ? (
          <p className="text-sm text-muted">{t("companyDetail.sources.empty")}</p>
        ) : (
          <>
            {e!.homepage_url && (
              <Row label={t("companyDetail.sources.homepage")}>
                <a
                  href={e!.homepage_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="max-w-[60%] truncate text-sm text-primary hover:underline"
                >
                  {prettyUrl(e!.homepage_url)}
                </a>
              </Row>
            )}
            {e!.contact_email && (
              <Row label={t("companyDetail.sources.contact")}>
                <a href={`mailto:${e!.contact_email}`} className="truncate text-sm text-primary hover:underline">
                  {e!.contact_email}
                </a>
              </Row>
            )}
            {emailCount > 0 && (
              <Row label={t("companyDetail.sources.emails")}>
                <span className="text-sm text-fg tabular-nums">{emailCount}</span>
              </Row>
            )}
            {e!.search_provider && (
              <Row label={t("companyDetail.sources.provider")}>
                <Badge tone="neutral">{providerLabel(e!.search_provider, t)}</Badge>
              </Row>
            )}
            {findings.length > 0 && (
              <div className="pt-1">
                <div className="mb-2 text-[13px] text-muted">{t("companyDetail.sources.findings")}</div>
                <ul className="space-y-2">
                  {findings.map((f, i) => (
                    <li key={i}>
                      <a
                        href={f.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="group flex items-start gap-2 rounded-md bg-surface-2 px-2.5 py-2 transition-colors hover:bg-surface"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-[13px] font-medium text-fg group-hover:text-primary">
                            {f.title}
                          </div>
                          <div className="truncate text-[11px] text-subtle">{prettyUrl(f.url)}</div>
                          {f.snippet && <p className="mt-1 line-clamp-2 text-xs text-muted">{f.snippet}</p>}
                        </div>
                        <IconChevronRight size={14} className="mt-0.5 shrink-0 text-subtle" />
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </CardBody>
    </Card>
  );
}
