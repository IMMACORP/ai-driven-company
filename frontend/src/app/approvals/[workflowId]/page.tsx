"use client";

import { use, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { applySenderPlaceholders, getPublicConfig, getWorkflow, submitApproval } from "@/lib/api-client";
import { fitTone, getRejectReasons } from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import {
  Card,
  CardHeader,
  CardBody,
  Button,
  Badge,
  Alert,
  Skeleton,
  Field,
  Input,
  Textarea,
  Checkbox,
  ConfirmDialog,
  useToast,
  IconArrowLeft,
  IconFlame,
} from "@/components/ui";

type State = Record<string, any>;
type Decision = "approved" | "rejected" | "edited";

export default function MailReviewPage({ params }: { params: Promise<{ workflowId: string }> }) {
  const { workflowId } = use(params);
  const { t, locale } = useI18n();
  const router = useRouter();
  const toast = useToast();

  const ACTION_COPY: Record<Decision, { title: string; desc: string; confirm: string; variant: "success" | "warning" | "danger" }> = {
    approved: {
      title: t("approvalDetail.confirm.approved.title"),
      desc: t("approvalDetail.confirm.approved.desc"),
      confirm: t("approvalDetail.confirm.approved.confirm"),
      variant: "success",
    },
    edited: {
      title: t("approvalDetail.confirm.edited.title"),
      desc: t("approvalDetail.confirm.edited.desc"),
      confirm: t("approvalDetail.confirm.edited.confirm"),
      variant: "warning",
    },
    rejected: {
      title: t("approvalDetail.confirm.rejected.title"),
      desc: t("approvalDetail.confirm.rejected.desc"),
      confirm: t("approvalDetail.confirm.rejected.confirm"),
      variant: "danger",
    },
  };
  const rejectReasons = getRejectReasons(locale);
  const [state, setState] = useState<State | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [toEmail, setToEmail] = useState("");
  const [notes, setNotes] = useState("");
  const [reasons, setReasons] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<Decision | null>(null);
  const [senderName, setSenderName] = useState("");
  const [legalFooter, setLegalFooter] = useState("");
  const [demoEmail, setDemoEmail] = useState("");
  const [demoForce, setDemoForce] = useState(false);

  useEffect(() => {
    Promise.all([getWorkflow(workflowId), getPublicConfig()])
      .then(([s, cfg]) => {
        setState(s);
        setSenderName(cfg.sender_name);
        setLegalFooter(cfg.legal_footer);
        setDemoEmail(cfg.demo_contact_email ?? "");
        setDemoForce(cfg.demo_force_contact_email);
        const o = (s.outreach ?? {}) as State;
        const d = (s.discovery ?? {}) as State;
        // "Gửi tới" = địa chỉ gửi thực tế: override đã lưu → demo (nếu cờ) → email đăng ký.
        const forcedDemo = cfg.demo_force_contact_email && cfg.demo_contact_email;
        const savedOverride = ((o.send_to_email as string) ?? "").trim();
        setToEmail(savedOverride || (forcedDemo ? cfg.demo_contact_email! : (d.contact_email ?? "")));
        setSubject(o.subject_line ?? "");
        const draft = o.pitch_mail_draft ?? "";
        setBody(applySenderPlaceholders(draft, cfg.sender_name));
      })
      .catch((e) => setError((e as Error).message));
  }, [workflowId]);

  const outreach = (state?.outreach ?? {}) as State;
  const originalBody = useMemo(
    () => applySenderPlaceholders(outreach.pitch_mail_draft ?? "", senderName),
    [outreach.pitch_mail_draft, senderName],
  );
  const originalToEmail = (state?.discovery?.contact_email ?? "") as string;
  // Giá trị mặc định của ô "Gửi tới": cờ demo → demoEmail, ngược lại → email đăng ký.
  // Reviewer sửa khác mặc định = override (gửi lên backend); willSendTo = địa chỉ gửi thực tế.
  const effectiveDefault = demoForce ? demoEmail : originalToEmail;
  const emailEdited = toEmail.trim() !== effectiveDefault.trim();
  const willSendTo = toEmail.trim() || effectiveDefault.trim();
  const edited = useMemo(
    () => subject !== (outreach.subject_line ?? "") || body !== originalBody || emailEdited,
    [subject, body, emailEdited, outreach.subject_line, originalBody],
  );

  if (error && !state) return <Alert tone="danger" title={t("approvalDetail.errorTitle")}>{error}</Alert>;

  if (!state) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-72" />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Skeleton className="h-80" />
          <Skeleton className="h-80" />
        </div>
      </div>
    );
  }

  const discovery = (state.discovery ?? {}) as State;
  const contactName = (discovery.contact_name ?? discovery.contact ?? "") as string;
  const ccRaw = discovery.contact_email_cc ?? discovery.cc_emails;
  const ccList = (Array.isArray(ccRaw) ? ccRaw : ccRaw ? [ccRaw] : [])
    .map((x) => String(x).trim())
    .filter(Boolean);
  const profile = (state.profile ?? {}) as State;
  const approvals = (state.approvals ?? {}) as State;
  const version = (approvals.approval_version ?? 1) as number;
  // Việc nền backend đang chạy (rewriting | sending | failed) — quyết định trước đó chưa
  // xong thì khóa mọi hành động (graph đang ghi lại state).
  const processing = (state.processing ?? null) as { status?: string; error?: string | null } | null;
  const running = processing?.status === "rewriting" || processing?.status === "sending";
  const locked = busy || running;

  async function act(decision: Decision) {
    setBusy(true);
    setError(null);
    try {
      await submitApproval(workflowId, {
        approval_type: "mail",
        decision,
        approval_version: version,
        ...(decision === "rejected" ? { mail_reviewer_notes: notes, reject_reasons: reasons } : {}),
        ...(decision === "edited"
          ? {
              edited_content: {
                subject_line: subject,
                pitch_mail_draft: body,
                ...(emailEdited && toEmail.trim() ? { contact_email: toEmail.trim() } : {}),
              },
            }
          : {}),
        ...(decision === "approved" && emailEdited && toEmail.trim()
          ? { edited_content: { contact_email: toEmail.trim() } }
          : {}),
      });
      toast.success(
        decision === "rejected" ? t("approvalDetail.toast.rewriteTitle") : t("approvalDetail.toast.sentTitle"),
        decision === "rejected" ? t("approvalDetail.toast.rewriteDesc") : `${discovery.company_name}`,
      );
      router.push("/approvals");
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      toast.error(t("approvalDetail.toast.actionFailed"), msg);
      setBusy(false);
      setPending(null);
    }
  }

  function toggleReason(r: string) {
    setReasons((prev) => (prev.includes(r) ? prev.filter((x) => x !== r) : [...prev, r]));
  }

  const fit = profile.fit_score as number | undefined;

  return (
    <div className="space-y-5 pb-24">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <Link
            href="/approvals"
            className="mb-1.5 inline-flex items-center gap-1 text-sm text-muted hover:text-fg"
          >
            <IconArrowLeft size={15} /> {t("approvalDetail.backToQueue")}
          </Link>
          <h1 className="flex flex-wrap items-center gap-2 text-xl font-semibold tracking-tight text-fg">
            {t("approvalDetail.heading", { company: discovery.company_name })}
            <Badge tone="neutral">{t("approvalDetail.revBadge", { count: outreach.revision_count ?? 0 })}</Badge>
          </h1>
        </div>
      </div>

      {error && <Alert tone="danger" title={t("approvalDetail.errorTitle")}>{error}</Alert>}

      {running && (
        <Alert tone="info" title={t(`approvalDetail.processing.${processing!.status}.title`)}>
          {t(`approvalDetail.processing.${processing!.status}.desc`)}
        </Alert>
      )}
      {processing?.status === "failed" && (
        <Alert tone="danger" title={t("approvalDetail.processing.failed.title")}>
          {processing.error || t("approvalDetail.processing.failed.desc")}
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Context */}
        <Card>
          <CardHeader title={t("approvalDetail.context.title")} description={t("approvalDetail.context.description")} />
          <CardBody className="space-y-4 text-sm">
            <Section title={t("approvalDetail.context.recipient")}>
              <Row label={t("approvalDetail.context.name")}>{contactName || "—"}</Row>
              <Row label={t("approvalDetail.context.to")}>{(discovery.contact_email as string) || "—"}</Row>
              {ccList.length > 0 && (
                <Row label={t("approvalDetail.context.cc")}>{ccList.join(", ")}</Row>
              )}
            </Section>
            <Section title={t("approvalDetail.context.discovery")}>
              <Row label={t("approvalDetail.context.source")}>{discovery.source_platform}</Row>
              <Row label={t("approvalDetail.context.need")}>{discovery.posted_need ?? "—"}</Row>
              <Row label={t("approvalDetail.context.pain")}>{(discovery.pain_points_raw ?? []).join("、") || "—"}</Row>
            </Section>
            <Section title={t("approvalDetail.context.profile")}>
              <Row label={t("approvalDetail.context.industry")}>{profile.industry}</Row>
              <Row label={t("approvalDetail.context.fit")}>
                {fit != null ? (
                  <Badge tone={fitTone(fit)}>
                    {fit >= 80 && <IconFlame size={12} />}
                    {fit}/100
                  </Badge>
                ) : "—"}
              </Row>
              <Row label={t("approvalDetail.context.package")}>{profile.recommended_package}</Row>
              <Row label={t("approvalDetail.context.caseStudy")}>{profile.recommended_case_study_id}</Row>
            </Section>
            <Section title={t("approvalDetail.context.rationale")}>
              <p className="leading-relaxed text-muted">{outreach.copywriter_rationale}</p>
            </Section>
            <p className="border-t border-border pt-3 text-xs text-subtle break-all">
              workflow: {workflowId} · approval_version: {version} · node: {state.current_node} ({state.pipeline_status})
            </p>
          </CardBody>
        </Card>

        {/* Editor */}
        <Card>
          <CardHeader
            title={t("approvalDetail.editor.title")}
            description={t("approvalDetail.editor.description")}
            action={edited ? <Badge tone="warning" dot>{t("approvalDetail.editor.editedBadge")}</Badge> : null}
          />
          <CardBody className="space-y-4">
            <Field
              label={t("approvalDetail.editor.sendTo")}
              htmlFor="toEmail"
              hint={demoForce ? t("approvalDetail.editor.sendToDemoHint") : t("approvalDetail.editor.sendToHint")}
            >
              <Input
                id="toEmail"
                type="email"
                value={toEmail}
                onChange={(e) => setToEmail(e.target.value)}
                className="font-mono"
                placeholder="name@example.co.jp"
              />
            </Field>
            {demoForce && (
              <Alert tone="warning" title={t("approvalDetail.editor.demoForceTitle")}>
                {t("approvalDetail.editor.demoForceDesc", { email: demoEmail || "—" })}
              </Alert>
            )}
            {ccList.length > 0 && (
              <div className="flex items-baseline gap-2 text-[13px]">
                <span className="w-10 shrink-0 text-[11px] font-semibold uppercase tracking-wide text-subtle">
                  {t("approvalDetail.editor.sendCc")}
                </span>
                <span className="break-all font-mono text-muted">{ccList.join(", ")}</span>
              </div>
            )}
            <Field label={t("approvalDetail.editor.subject")} htmlFor="subject">
              <Input id="subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
            </Field>
            <Field
              label={t("approvalDetail.editor.body")}
              htmlFor="body"
              hint={t("approvalDetail.editor.bodyHint", { chars: body.length, tone: outreach.tone_profile ?? "—", sender: senderName || "—" })}
            >
              <Textarea
                id="body"
                value={body}
                onChange={(e) => setBody(e.target.value)}
                rows={14}
                className="font-mono text-[13px]"
              />
            </Field>

            {legalFooter && (
              <div className="space-y-1.5">
                <div className="flex items-center gap-2">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wide text-subtle">
                    {t("approvalDetail.editor.footerTitle")}
                  </h3>
                  <Badge tone="neutral">auto</Badge>
                </div>
                <div className="rounded-lg border border-dashed border-border bg-surface-2 p-3">
                  <p className="whitespace-pre-wrap font-mono text-[12px] leading-relaxed text-muted">
                    {legalFooter}
                  </p>
                  <p className="mt-2 font-mono text-[12px]">
                    <span className="text-primary underline">配信設定を変更</span>
                  </p>
                </div>
                <p className="text-[11px] text-subtle">{t("approvalDetail.editor.footerHint")}</p>
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      {/* Reject reasons */}
      <Card>
        <CardHeader title={t("approvalDetail.reject.title")} description={t("approvalDetail.reject.description")} />
        <CardBody className="space-y-3">
          <fieldset>
            <legend className="sr-only">{t("approvalDetail.reject.legend")}</legend>
            <div className="flex flex-wrap gap-2">
              {rejectReasons.map((r) => (
                <Checkbox
                  key={r.key}
                  label={r.label}
                  checked={reasons.includes(r.key)}
                  onChange={() => toggleReason(r.key)}
                />
              ))}
            </div>
          </fieldset>
          <Field label={t("approvalDetail.reject.notesLabel")} htmlFor="notes" hint={t("approvalDetail.reject.notesHint")}>
            <Textarea
              id="notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={2}
              placeholder={t("approvalDetail.reject.notesPlaceholder")}
            />
          </Field>
        </CardBody>
      </Card>

      {/* Sticky action bar */}
      <div className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-bg/85 backdrop-blur-md lg:left-60">
        <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-end gap-2 px-4 py-3 sm:px-6 lg:px-8">
          <span className="mr-auto hidden text-xs text-muted sm:block">
            approval_version {version} · {running ? t(`approvals.processing.${processing!.status}`) : state.pipeline_status}
          </span>
          <Button variant="danger" onClick={() => setPending("rejected")} disabled={locked || !notes}>
            {t("approvalDetail.actions.reject")}
          </Button>
          <Button variant="warning" onClick={() => setPending("edited")} disabled={locked || !edited || !willSendTo}>
            {t("approvalDetail.actions.saveEdit")}
          </Button>
          <Button variant="success" onClick={() => setPending("approved")} disabled={locked || !willSendTo}>
            {t("approvalDetail.actions.approve")}
          </Button>
        </div>
      </div>

      {/* Confirm */}
      <ConfirmDialog
        open={pending !== null}
        loading={busy}
        onClose={() => setPending(null)}
        onConfirm={() => pending && act(pending)}
        title={pending ? ACTION_COPY[pending].title : ""}
        description={pending ? ACTION_COPY[pending].desc : ""}
        confirmLabel={pending ? ACTION_COPY[pending].confirm : ""}
        confirmVariant={pending ? ACTION_COPY[pending].variant : "primary"}
      >
        {pending === "rejected" && reasons.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {reasons.map((r) => (
              <Badge key={r} tone="danger">{rejectReasons.find((x) => x.key === r)?.label ?? r}</Badge>
            ))}
          </div>
        )}
      </ConfirmDialog>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-1.5">
      <h3 className="text-[11px] font-semibold uppercase tracking-wide text-subtle">{title}</h3>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <span className="shrink-0 text-muted">{label}</span>
      <span className="text-right text-fg">{children}</span>
    </div>
  );
}
