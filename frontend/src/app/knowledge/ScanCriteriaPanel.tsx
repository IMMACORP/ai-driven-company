"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getScanCriteria,
  putScanCriteria,
  type ScanCriteriaConfig,
  type ScanCriteriaRow,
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
  Select,
  Checkbox,
  useToast,
  IconTarget,
  IconBolt,
} from "@/components/ui";
import { cn } from "@/lib/cn";

// Chuyển list ↔ textarea (phân tách bằng dấu phẩy / xuống dòng / 、).
function listToText(xs: string[] | undefined): string {
  return (xs ?? []).join(", ");
}
function textToList(raw: string): string[] {
  return raw
    .split(/[,、\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
}
function numOrNull(v: string): number | null {
  const n = parseInt(v, 10);
  return Number.isFinite(n) ? n : null;
}

export function ScanCriteriaPanel() {
  const { t } = useI18n();
  const toast = useToast();
  const [items, setItems] = useState<ScanCriteriaRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [cfg, setCfg] = useState<ScanCriteriaConfig | null>(null);
  const [baseline, setBaseline] = useState<string>("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getScanCriteria();
      setItems(res.data);
      setErr(null);
      if (!sel && res.data.length) {
        const first = res.data[0];
        setSel(first.criteria_key);
        if (first.config) {
          setCfg(first.config);
          setBaseline(JSON.stringify(first.config));
        }
      }
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [sel]);

  useEffect(() => {
    load();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function pick(key: string) {
    const row = items.find((r) => r.criteria_key === key);
    if (!row?.config) return;
    setSel(key);
    setCfg(row.config);
    setBaseline(JSON.stringify(row.config));
    setErr(null);
  }

  const dirty = useMemo(() => (cfg ? JSON.stringify(cfg) !== baseline : false), [cfg, baseline]);

  // Cập nhật 1 nhánh config (immutable).
  function patch(mut: (c: ScanCriteriaConfig) => ScanCriteriaConfig) {
    setCfg((c) => (c ? mut(structuredClone(c)) : c));
  }

  async function save() {
    if (!sel || !cfg) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await putScanCriteria(sel, cfg);
      toast.success(t("scanCriteria.toast.savedTitle"), `${sel} · ${r.version}`);
      setBaseline(JSON.stringify(cfg));
      await load();
    } catch (e) {
      const msg = (e as Error).message;
      setErr(msg);
      toast.error(t("scanCriteria.toast.saveErrorTitle"), msg);
    } finally {
      setBusy(false);
    }
  }

  const selectedRow = items.find((r) => r.criteria_key === sel);

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-semibold text-fg">{t("scanCriteria.sectionTitle")}</h2>
          <Badge tone="info" dot>
            {t("scanCriteria.badge")}
          </Badge>
        </div>
      </div>
      <p className="text-xs text-subtle">{t("scanCriteria.description")}</p>

      {err && (
        <p className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-sm text-danger">{err}</p>
      )}

      {loading ? (
        <Skeleton className="h-80" />
      ) : items.length === 0 ? (
        <EmptyState icon={<IconTarget size={20} />} title={t("scanCriteria.empty")} />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
          <Card className="overflow-hidden lg:col-span-1">
            <CardHeader title={t("scanCriteria.listTitle")} icon={<IconTarget size={18} />} />
            <div className="max-h-[28rem] overflow-y-auto p-2">
              <ul className="space-y-1">
                {items.map((r) => {
                  const active = r.criteria_key === sel;
                  return (
                    <li key={r.criteria_key}>
                      <button
                        type="button"
                        onClick={() => pick(r.criteria_key)}
                        className={cn(
                          "w-full rounded-lg px-3 py-2 text-left transition-colors",
                          active ? "bg-primary-soft text-primary" : "text-muted hover:bg-surface-2 hover:text-fg",
                        )}
                      >
                        <span className="block text-[13px] font-medium">{r.name || r.criteria_key}</span>
                        {r.config?.discovery_source && (
                          <span className="mt-0.5 block text-[11px] text-subtle">
                            {t("scanCriteria.source.label")}: {r.config.discovery_source}
                          </span>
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
              title={selectedRow?.name || sel || t("scanCriteria.detail.title")}
              description={selectedRow?.description || t("scanCriteria.detail.description")}
              action={
                <div className="flex items-center gap-2">
                  {selectedRow?.version_label && <Badge tone="neutral">{selectedRow.version_label}</Badge>}
                  {dirty && <Badge tone="warning" dot>{t("scanCriteria.detail.unsaved")}</Badge>}
                </div>
              }
            />
            <CardBody className="space-y-4">
              {!cfg ? (
                <p className="text-sm text-muted">{t("scanCriteria.detail.emptyHint")}</p>
              ) : (
                <>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <Field label={t("scanCriteria.field.discoverySource")} htmlFor="sc-source" hint={t("scanCriteria.field.discoverySourceHint")}>
                      <Select
                        id="sc-source"
                        value={cfg.discovery_source}
                        onChange={(e) =>
                          patch((c) => ({ ...c, discovery_source: e.target.value as ScanCriteriaConfig["discovery_source"] }))
                        }
                      >
                        <option value="all">all</option>
                        <option value="gbizinfo">gbizinfo</option>
                        <option value="houjin">houjin</option>
                        <option value="web">web</option>
                      </Select>
                    </Field>
                    <Field label={t("scanCriteria.field.employeeMin")} htmlFor="sc-emp-min">
                      <Input
                        id="sc-emp-min"
                        type="number"
                        value={cfg.company_size.employee_min ?? ""}
                        onChange={(e) => patch((c) => ({ ...c, company_size: { ...c.company_size, employee_min: numOrNull(e.target.value) } }))}
                      />
                    </Field>
                    <Field label={t("scanCriteria.field.employeeMax")} htmlFor="sc-emp-max">
                      <Input
                        id="sc-emp-max"
                        type="number"
                        value={cfg.company_size.employee_max ?? ""}
                        onChange={(e) => patch((c) => ({ ...c, company_size: { ...c.company_size, employee_max: numOrNull(e.target.value) } }))}
                      />
                    </Field>
                    <Field label={t("scanCriteria.field.foundedMin")} htmlFor="sc-founded-min" hint={t("scanCriteria.field.foundedHint")}>
                      <Input
                        id="sc-founded-min"
                        type="number"
                        value={cfg.founded.year_min ?? ""}
                        onChange={(e) => patch((c) => ({ ...c, founded: { ...c.founded, year_min: numOrNull(e.target.value) } }))}
                      />
                    </Field>
                    <Field label={t("scanCriteria.field.foundedMax")} htmlFor="sc-founded-max">
                      <Input
                        id="sc-founded-max"
                        type="number"
                        value={cfg.founded.year_max ?? ""}
                        onChange={(e) => patch((c) => ({ ...c, founded: { ...c.founded, year_max: numOrNull(e.target.value) } }))}
                      />
                    </Field>
                  </div>

                  <Field label={t("scanCriteria.field.prefectures")} htmlFor="sc-pref" hint={t("scanCriteria.field.prefecturesHint")}>
                    <Textarea
                      id="sc-pref"
                      rows={2}
                      value={listToText(cfg.location.prefectures)}
                      onChange={(e) => patch((c) => ({ ...c, location: { ...c.location, prefectures: textToList(e.target.value) } }))}
                    />
                  </Field>

                  <Field label={t("scanCriteria.field.cities")} htmlFor="sc-cities" hint={t("scanCriteria.field.citiesHint")}>
                    <Textarea
                      id="sc-cities"
                      rows={2}
                      value={listToText(cfg.location.cities)}
                      onChange={(e) => patch((c) => ({ ...c, location: { ...c.location, cities: textToList(e.target.value) } }))}
                    />
                  </Field>

                  <Field label={t("scanCriteria.field.industries")} htmlFor="sc-ind" hint={t("scanCriteria.field.industriesHint")}>
                    <Textarea
                      id="sc-ind"
                      rows={2}
                      value={listToText(cfg.domain.industries)}
                      onChange={(e) => patch((c) => ({ ...c, domain: { ...c.domain, industries: textToList(e.target.value) } }))}
                    />
                  </Field>

                  <Field label={t("scanCriteria.field.excludeNames")} htmlFor="sc-excl" hint={t("scanCriteria.field.excludeNamesHint")}>
                    <Textarea
                      id="sc-excl"
                      rows={2}
                      value={listToText(cfg.domain.exclude_name_keywords)}
                      onChange={(e) => patch((c) => ({ ...c, domain: { ...c.domain, exclude_name_keywords: textToList(e.target.value) } }))}
                    />
                  </Field>

                  <Field label={t("scanCriteria.field.painpoints")} htmlFor="sc-pain" hint={t("scanCriteria.field.painpointsHint")}>
                    <Textarea
                      id="sc-pain"
                      rows={2}
                      value={listToText(cfg.painpoints.keywords)}
                      onChange={(e) => patch((c) => ({ ...c, painpoints: { ...c.painpoints, keywords: textToList(e.target.value) } }))}
                    />
                  </Field>

                  <Checkbox
                    label={t("scanCriteria.field.predict")}
                    checked={cfg.painpoints.predict}
                    onChange={() => patch((c) => ({ ...c, painpoints: { ...c.painpoints, predict: !c.painpoints.predict } }))}
                  />

                  <div className="flex items-center justify-end border-t border-border pt-3">
                    <Button variant="primary" onClick={save} loading={busy} disabled={!dirty} iconLeft={<IconBolt size={16} />}>
                      {t("scanCriteria.save")}
                    </Button>
                  </div>
                </>
              )}
            </CardBody>
          </Card>
        </div>
      )}
    </section>
  );
}
