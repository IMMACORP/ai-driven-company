"use client";

import { useI18n, LOCALE_SHORT, LOCALE_LABELS, type Locale } from "@/lib/i18n";

/** Compact VI ⇄ JA switcher, sits next to ThemeToggle in the header. */
export function LanguageToggle() {
  const { locale, setLocale, t } = useI18n();
  const next: Locale = locale === "vi" ? "ja" : "vi";

  return (
    <button
      onClick={() => setLocale(next)}
      aria-label={t("common.language.switch")}
      title={`${t("common.language.switch")} · ${LOCALE_LABELS[next]}`}
      className="inline-flex h-9 min-w-9 items-center justify-center rounded-md border border-border px-2 text-xs font-semibold text-muted transition-colors hover:bg-surface-2 hover:text-fg focus-visible:outline-2 focus-visible:outline-primary"
    >
      {LOCALE_SHORT[locale]}
    </button>
  );
}
