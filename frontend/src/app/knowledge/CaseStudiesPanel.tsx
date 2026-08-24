"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createCaseStudy,
  deleteCaseStudy,
  getCaseStudies,
  updateCaseStudy,
  type CaseStudy,
  type CaseStudyInput,
} from "@/lib/api-client";
import { useI18n } from "@/lib/i18n";
import {
  Card,
  CardHeader,
  CardBody,
  Button,
  Badge,
  Skeleton,
  EmptyState,
  Field,
  Input,
  Textarea,
  Checkbox,
  ConfirmDialog,
  useToast,
  IconBook,
  IconPlus,
} from "@/components/ui";
import { cn } from "@/lib/cn";

type FormState = {
  id: string;
  title_ja: string;
  title_vi: string;
  hook_message: string;
  pain_signals: string;
  solution_summary: string;
  roi_metrics_json: string;
  poc_hook: string;
  keigo_hook: string;
  is_active: boolean;
};

const EMPTY_FORM: FormState = {
  id: "",
  title_ja: "",
  title_vi: "",
  hook_message: "",
  pain_signals: "",
  solution_summary: "",
  roi_metrics_json: "{}",
  poc_hook: "",
  keigo_hook: "",
  is_active: true,
};

function toForm(cs: CaseStudy): FormState {
  return {
    id: cs.id,
    title_ja: cs.title_ja ?? "",
    title_vi: cs.title_vi ?? "",
    hook_message: cs.hook_message ?? "",
    pain_signals: (cs.pain_signals ?? []).join(", "),
    solution_summary: cs.solution_summary ?? "",
    roi_metrics_json: JSON.stringify(cs.roi_metrics ?? {}, null, 2),
    poc_hook: cs.poc_hook ?? "",
    keigo_hook: cs.keigo_hook ?? "",
    is_active: cs.is_active !== false,
  };
}

function parsePainSignals(raw: string): string[] {
  return raw
    .split(/[,、\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
}

type Translate = (key: string, vars?: Record<string, string | number>) => string;

function parseRoi(raw: string, t: Translate): Record<string, unknown> {
  const trimmed = raw.trim();
  if (!trimmed) return {};
  try {
    const v = JSON.parse(trimmed);
    if (typeof v !== "object" || v === null || Array.isArray(v)) {
      throw new Error(t("caseStudies.error.roiNotObject"));
    }
    return v as Record<string, unknown>;
  } catch (e) {
    throw new Error(e instanceof Error ? e.message : t("caseStudies.error.roiInvalidJson"));
  }
}

function toPayload(form: FormState, isCreate: true, t: Translate): CaseStudyInput & { id: string };
function toPayload(form: FormState, isCreate: false, t: Translate): CaseStudyInput;
function toPayload(form: FormState, isCreate: boolean, t: Translate): CaseStudyInput {
  return {
    ...(isCreate ? { id: form.id.trim().toUpperCase() } : {}),
    title_ja: form.title_ja.trim(),
    title_vi: form.title_vi.trim() || null,
    hook_message: form.hook_message.trim(),
    pain_signals: parsePainSignals(form.pain_signals),
    solution_summary: form.solution_summary.trim(),
    roi_metrics: parseRoi(form.roi_metrics_json, t),
    poc_hook: form.poc_hook.trim(),
    keigo_hook: form.keigo_hook.trim(),
    is_active: form.is_active,
  };
}

function formatRoi(metrics: Record<string, unknown> | null | undefined): string {
  if (!metrics || typeof metrics !== "object") return "";
  return Object.entries(metrics)
    .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

export function CaseStudiesPanel() {
  const { t } = useI18n();
  const toast = useToast();
  const [items, setItems] = useState<CaseStudy[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [baseline, setBaseline] = useState<FormState | null>(null);
  const [deleteId, setDeleteId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getCaseStudies();
      setItems(res.data);
      setErr(null);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  function pick(id: string) {
    const cs = items.find((c) => c.id === id);
    if (!cs) return;
    setCreating(false);
    setSel(id);
    const next = toForm(cs);
    setForm(next);
    setBaseline(next);
    setErr(null);
  }

  function startCreate() {
    setCreating(true);
    setSel(null);
    setForm(EMPTY_FORM);
    setBaseline(EMPTY_FORM);
    setErr(null);
  }

  const dirty = useMemo(() => {
    if (!baseline) return false;
    return JSON.stringify(form) !== JSON.stringify(baseline);
  }, [form, baseline]);

  function patch<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function save() {
    setBusy(true);
    setErr(null);
    try {
      if (creating) {
        const payload = toPayload(form, true, t);
        await createCaseStudy(payload);
        toast.success(t("caseStudies.toast.createdTitle"), payload.id);
      } else if (sel) {
        const payload = toPayload(form, false, t);
        await updateCaseStudy(sel, payload);
        toast.success(t("caseStudies.toast.updatedTitle"), sel);
      }
      await load();
      const id = creating ? form.id.trim().toUpperCase() : sel!;
      setCreating(false);
      setSel(id);
      const refreshed = (await getCaseStudies()).data.find((c) => c.id === id);
      if (refreshed) {
        const next = toForm(refreshed);
        setForm(next);
        setBaseline(next);
      }
    } catch (e) {
      const msg = (e as Error).message;
      setErr(msg);
      toast.error(t("caseStudies.toast.saveErrorTitle"), msg);
    } finally {
      setBusy(false);
    }
  }

  async function confirmDelete() {
    if (!deleteId) return;
    setBusy(true);
    try {
      await deleteCaseStudy(deleteId);
      toast.success(t("caseStudies.toast.deletedTitle"), deleteId);
      setDeleteId(null);
      if (sel === deleteId) {
        setSel(null);
        setForm(EMPTY_FORM);
        setBaseline(null);
        setCreating(false);
      }
      await load();
    } catch (e) {
      toast.error(t("caseStudies.toast.deleteErrorTitle"), (e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-semibold text-fg">{t("caseStudies.sectionTitle")}</h2>
          <Badge tone="neutral">{loading ? "…" : items.length}</Badge>
        </div>
        <Button variant="secondary" size="sm" iconLeft={<IconPlus size={15} />} onClick={startCreate}>
          {t("caseStudies.add")}
        </Button>
      </div>

      {err && (
        <p className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-sm text-danger">{err}</p>
      )}

      {loading ? (
        <Skeleton className="h-80" />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
          <Card className="overflow-hidden lg:col-span-1">
            <CardHeader title={t("caseStudies.listTitle")} icon={<IconBook size={18} />} />
            <div className="max-h-[28rem] overflow-y-auto p-2">
              {items.length === 0 && !creating ? (
                <EmptyState icon={<IconBook size={20} />} title={t("caseStudies.empty")} />
              ) : (
                <ul className="space-y-1">
                  {items.map((c) => {
                    const active = !creating && c.id === sel;
                    const roi = formatRoi(c.roi_metrics);
                    return (
                      <li key={c.id}>
                        <button
                          type="button"
                          onClick={() => pick(c.id)}
                          className={cn(
                            "w-full rounded-lg px-3 py-2 text-left transition-colors",
                            active ? "bg-primary-soft text-primary" : "text-muted hover:bg-surface-2 hover:text-fg",
                          )}
                        >
                          <div className="flex items-center gap-2">
                            <Badge tone={c.is_active === false ? "neutral" : "primary"}>{c.id}</Badge>
                            {!c.is_active && <span className="text-[10px] uppercase text-subtle">{t("caseStudies.off")}</span>}
                          </div>
                          <p className="mt-1 text-[13px] font-medium leading-snug">
                            {c.title_vi || c.title_ja}
                          </p>
                          {roi && <p className="mt-0.5 text-[11px] text-subtle line-clamp-1">{roi}</p>}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </Card>

          <Card className="lg:col-span-3">
            <CardHeader
              title={creating ? t("caseStudies.detail.newTitle") : sel ?? t("caseStudies.detail.selectTitle")}
              description={t("caseStudies.detail.description")}
              action={dirty ? <Badge tone="warning" dot>{t("caseStudies.detail.unsaved")}</Badge> : null}
            />
            <CardBody className="space-y-4">
              {!creating && !sel ? (
                <p className="text-sm text-muted">{t("caseStudies.detail.emptyHint")}</p>
              ) : (
                <>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <Field label={t("caseStudies.field.id")} htmlFor="cs-id" hint={t("caseStudies.field.idHint")}>
                      <Input
                        id="cs-id"
                        value={form.id}
                        onChange={(e) => patch("id", e.target.value.toUpperCase())}
                        disabled={!creating}
                        placeholder={t("caseStudies.field.idPlaceholder")}
                      />
                    </Field>
                    <Field label={t("caseStudies.field.titleJa")} htmlFor="cs-title-ja">
                      <Input
                        id="cs-title-ja"
                        value={form.title_ja}
                        onChange={(e) => patch("title_ja", e.target.value)}
                      />
                    </Field>
                    <Field label={t("caseStudies.field.titleVi")} htmlFor="cs-title-vi">
                      <Input
                        id="cs-title-vi"
                        value={form.title_vi}
                        onChange={(e) => patch("title_vi", e.target.value)}
                      />
                    </Field>
                    <Field label={t("caseStudies.field.pocHook")} htmlFor="cs-poc">
                      <Input id="cs-poc" value={form.poc_hook} onChange={(e) => patch("poc_hook", e.target.value)} />
                    </Field>
                  </div>

                  <Field label={t("caseStudies.field.hookMessage")} htmlFor="cs-hook">
                    <Textarea
                      id="cs-hook"
                      rows={2}
                      value={form.hook_message}
                      onChange={(e) => patch("hook_message", e.target.value)}
                    />
                  </Field>

                  <Field label={t("caseStudies.field.solutionSummary")} htmlFor="cs-solution">
                    <Textarea
                      id="cs-solution"
                      rows={3}
                      value={form.solution_summary}
                      onChange={(e) => patch("solution_summary", e.target.value)}
                    />
                  </Field>

                  <Field label={t("caseStudies.field.keigoHook")} htmlFor="cs-keigo">
                    <Textarea
                      id="cs-keigo"
                      rows={2}
                      value={form.keigo_hook}
                      onChange={(e) => patch("keigo_hook", e.target.value)}
                    />
                  </Field>

                  <Field label={t("caseStudies.field.painSignals")} htmlFor="cs-pains" hint={t("caseStudies.field.painSignalsHint")}>
                    <Textarea
                      id="cs-pains"
                      rows={2}
                      value={form.pain_signals}
                      onChange={(e) => patch("pain_signals", e.target.value)}
                    />
                  </Field>

                  <Field label={t("caseStudies.field.roiMetrics")} htmlFor="cs-roi">
                    <Textarea
                      id="cs-roi"
                      rows={4}
                      className="font-mono text-[13px]"
                      value={form.roi_metrics_json}
                      onChange={(e) => patch("roi_metrics_json", e.target.value)}
                      spellCheck={false}
                    />
                  </Field>

                  <Checkbox
                    label={t("caseStudies.field.isActive")}
                    checked={form.is_active}
                    onChange={() => patch("is_active", !form.is_active)}
                  />

                  <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-3">
                    {!creating && sel && (
                      <Button variant="danger" onClick={() => setDeleteId(sel)} disabled={busy}>
                        {t("caseStudies.delete")}
                      </Button>
                    )}
                    <Button variant="primary" onClick={save} loading={busy} disabled={!dirty}>
                      {creating ? t("caseStudies.create") : t("caseStudies.saveChanges")}
                    </Button>
                  </div>
                </>
              )}
            </CardBody>
          </Card>
        </div>
      )}

      <ConfirmDialog
        open={deleteId !== null}
        loading={busy}
        onClose={() => setDeleteId(null)}
        onConfirm={confirmDelete}
        title={t("caseStudies.confirm.title")}
        description={t("caseStudies.confirm.description", { id: deleteId ?? "" })}
        confirmLabel={t("caseStudies.confirm.confirmLabel")}
        confirmVariant="danger"
      />
    </section>
  );
}
