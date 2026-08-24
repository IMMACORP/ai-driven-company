"use client";

import { useEffect, useState } from "react";
import { getPrompts, putPrompt, type PromptRow } from "@/lib/api-client";
import { CaseStudiesPanel } from "@/app/knowledge/CaseStudiesPanel";
import { ScanCriteriaPanel } from "@/app/knowledge/ScanCriteriaPanel";
import { useI18n } from "@/lib/i18n";
import {
  PageHeader,
  Card,
  CardHeader,
  CardBody,
  Button,
  Badge,
  Alert,
  Skeleton,
  Field,
  Textarea,
  useToast,
  IconBook,
  IconBolt,
} from "@/components/ui";
import { cn } from "@/lib/cn";

function promptLabel(key: string) {
  return key.replace(/^prompts\./, "") || key;
}

export default function KnowledgePage() {
  const { t } = useI18n();
  const [prompts, setPrompts] = useState<PromptRow[]>([]);
  const [sel, setSel] = useState("");
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const toast = useToast();

  async function loadPrompts() {
    try {
      const p = await getPrompts();
      const rows = p.data;
      setPrompts(rows);
      if (!sel && rows.length) {
        setSel(rows[0].prompt_key);
        setContent(rows[0].content ?? "");
      }
      setErr(null);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadPrompts();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function pick(key: string) {
    setSel(key);
    setContent(prompts.find((p) => p.prompt_key === key)?.content ?? "");
    setErr(null);
  }

  async function save() {
    setBusy(true);
    setErr(null);
    try {
      const r = await putPrompt(sel, content);
      toast.success(
        t("knowledge.toast.promoteTitle"),
        `${r.version} · ${t("knowledge.toast.promoteBody", { score: r.score, baseline: r.baseline })}`,
      );
      await loadPrompts();
    } catch (e: unknown) {
      const apiErr = e as { code?: string; message?: string };
      const regression = apiErr.code === "PROMPT_EVAL_REGRESSION";
      const msg = `${regression ? t("knowledge.toast.evalBlockPrefix") : ""}${apiErr.message ?? t("knowledge.toast.genericError")}`;
      setErr(msg);
      toast.error(regression ? t("knowledge.toast.evalBlockTitle") : t("knowledge.toast.saveErrorTitle"), apiErr.message);
    } finally {
      setBusy(false);
    }
  }

  const selected = prompts.find((p) => p.prompt_key === sel);
  const dirty = content !== (selected?.content ?? "");

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("knowledge.title")}
        description={t("knowledge.description")}
      />

      <CaseStudiesPanel />

      <ScanCriteriaPanel />

      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-semibold text-fg">{t("knowledge.prompt.sectionTitle")}</h2>
          <Badge tone="info" dot>
            {t("knowledge.prompt.evalGate")}
          </Badge>
        </div>

        {err && (
          <Alert tone="danger" title={t("knowledge.errorTitle")}>
            {err}
          </Alert>
        )}

        {loading ? (
          <Skeleton className="h-72" />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
            <Card className="overflow-hidden lg:col-span-1">
              <CardHeader title={t("knowledge.prompt.listTitle")} icon={<IconBook size={18} />} />
              <div className="max-h-[20rem] overflow-y-auto p-2">
                <ul className="space-y-1">
                  {prompts.map((p) => {
                    const active = p.prompt_key === sel;
                    return (
                      <li key={p.prompt_key}>
                        <button
                          type="button"
                          onClick={() => pick(p.prompt_key)}
                          aria-current={active ? "true" : undefined}
                          className={cn(
                            "w-full rounded-lg px-3 py-2 text-left transition-colors",
                            active ? "bg-primary-soft text-primary" : "text-muted hover:bg-surface-2 hover:text-fg",
                          )}
                        >
                          <span className="block text-[13px] font-medium break-all">
                            {promptLabel(p.prompt_key)}
                          </span>
                          {p.description && (
                            <span className="mt-0.5 block text-xs text-subtle line-clamp-2">{p.description}</span>
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </Card>

            <Card className="lg:col-span-3">
              <CardHeader
                title={sel ? promptLabel(sel) : t("knowledge.prompt.detailFallbackTitle")}
                description={
                  selected?.description ||
                  (selected?.agent_name
                    ? t("knowledge.prompt.detailAgent", { agent: selected.agent_name })
                    : t("knowledge.prompt.detailDefault"))
                }
                action={dirty ? <Badge tone="warning" dot>{t("knowledge.prompt.unsaved")}</Badge> : null}
              />
              <CardBody className="space-y-3">
                <Field
                  label={t("knowledge.prompt.contentLabel")}
                  htmlFor="prompt-content"
                  hint={selected?.version_label ? t("knowledge.prompt.versionHint", { version: selected.version_label }) : undefined}
                >
                  <Textarea
                    id="prompt-content"
                    value={content}
                    onChange={(e) => setContent(e.target.value)}
                    rows={14}
                    className="font-mono text-[13px] leading-relaxed whitespace-pre-wrap"
                    spellCheck={false}
                  />
                </Field>
                <div className="flex items-center justify-end">
                  <Button
                    variant="primary"
                    onClick={save}
                    loading={busy}
                    disabled={!dirty || !sel}
                    iconLeft={<IconBolt size={16} />}
                  >
                    {t("knowledge.prompt.save")}
                  </Button>
                </div>
              </CardBody>
            </Card>
          </div>
        )}
      </section>
    </div>
  );
}
