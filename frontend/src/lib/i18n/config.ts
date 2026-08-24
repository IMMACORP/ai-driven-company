/**
 * i18n configuration — Vietnamese (default) + Japanese.
 * Lightweight client-side i18n (no routing), mirrors the localStorage-based
 * theme pattern used by ThemeToggle.
 */
export const LOCALES = ["vi", "ja"] as const;
export type Locale = (typeof LOCALES)[number];

/**
 * Default locale — overridable per-deploy via NEXT_PUBLIC_DEFAULT_LOCALE
 * (e.g. stack demo đặt "ja" trong khi stack chính vẫn "vi"). Giá trị không hợp
 * lệ hoặc để trống → rơi về "vi". Next inline biến NEXT_PUBLIC_* lúc build/start.
 */
const ENV_DEFAULT_LOCALE = process.env.NEXT_PUBLIC_DEFAULT_LOCALE;
export const DEFAULT_LOCALE: Locale = isLocale(ENV_DEFAULT_LOCALE)
  ? ENV_DEFAULT_LOCALE
  : "vi";
export const STORAGE_KEY = "locale";

/** Native names shown in the language switcher. */
export const LOCALE_LABELS: Record<Locale, string> = {
  vi: "Tiếng Việt",
  ja: "日本語",
};

/** Short code shown in the compact toggle button. */
export const LOCALE_SHORT: Record<Locale, string> = {
  vi: "VI",
  ja: "JA",
};

export function isLocale(v: unknown): v is Locale {
  return typeof v === "string" && (LOCALES as readonly string[]).includes(v);
}
