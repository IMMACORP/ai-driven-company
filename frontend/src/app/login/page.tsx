"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { login, getMe, ApiError } from "@/lib/api-client";
import { useI18n } from "@/lib/i18n";
import { APP_NAME, APP_ORG } from "@/lib/appConfig";
import { IconArrowRight, IconSpinner } from "@/components/ui";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { LanguageToggle } from "@/components/layout/LanguageToggle";

export default function LoginPage() {
  const { t } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") || "/";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Đã đăng nhập rồi (cookie còn hạn) → vào thẳng.
  useEffect(() => {
    getMe()
      .then(() => router.replace(next))
      .catch(() => {});
  }, [next, router]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      await login(username.trim(), password);
      router.replace(next);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setError(t("auth.invalid"));
      else setError(t("auth.error", { message: (err as Error).message }));
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4">
      <div className="absolute right-4 top-4 flex items-center gap-2">
        <LanguageToggle />
        <ThemeToggle />
      </div>

      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <span className="mx-auto mb-3 inline-flex h-11 w-11 items-center justify-center overflow-hidden rounded-xl bg-[#1e2227] text-lg font-bold text-white shadow-xs">
            {APP_NAME.charAt(0)}
          </span>
          <h1 className="text-lg font-semibold text-fg">{APP_NAME}</h1>
          <p className="mt-0.5 text-[13px] text-subtle">{APP_ORG}</p>
        </div>

        <div className="rounded-2xl border border-border bg-surface p-6 shadow-sm">
          <h2 className="text-base font-semibold text-fg">{t("auth.title")}</h2>
          <p className="mt-0.5 text-[13px] text-muted">{t("auth.subtitle")}</p>

          <form onSubmit={onSubmit} className="mt-5 space-y-4">
            <div>
              <label htmlFor="username" className="mb-1 block text-[13px] font-medium text-muted">
                {t("auth.username")}
              </label>
              <input
                id="username"
                name="username"
                autoComplete="username"
                autoFocus
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={t("auth.usernamePlaceholder")}
                className="h-10 w-full rounded-lg border border-border bg-bg px-3 text-sm text-fg outline-none placeholder:text-subtle focus:border-primary/50"
              />
            </div>
            <div>
              <label htmlFor="password" className="mb-1 block text-[13px] font-medium text-muted">
                {t("auth.password")}
              </label>
              <div className="relative">
                <input
                  id="password"
                  name="password"
                  type={showPw ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={t("auth.passwordPlaceholder")}
                  className="h-10 w-full rounded-lg border border-border bg-bg pl-3 pr-10 text-sm text-fg outline-none placeholder:text-subtle focus:border-primary/50"
                />
                <button
                  type="button"
                  onClick={() => setShowPw((v) => !v)}
                  aria-label={showPw ? t("auth.hidePassword") : t("auth.showPassword")}
                  aria-pressed={showPw}
                  title={showPw ? t("auth.hidePassword") : t("auth.showPassword")}
                  className="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-subtle transition-colors hover:text-fg"
                >
                  {showPw ? <EyeOff /> : <Eye />}
                </button>
              </div>
            </div>

            {error && (
              <div className="rounded-lg border border-danger/40 bg-danger-soft px-3 py-2 text-[13px] text-danger">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy || !username.trim() || !password}
              className="inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-lg bg-primary text-sm font-medium text-primary-fg transition-opacity disabled:opacity-50"
            >
              {busy ? <IconSpinner size={16} /> : null}
              {busy ? t("auth.submitting") : t("auth.submit")}
              {!busy && <IconArrowRight size={16} />}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function Eye() {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

function EyeOff() {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M9.9 4.24A9.1 9.1 0 0 1 12 4c6.5 0 10 7 10 7a13.2 13.2 0 0 1-1.67 2.68" />
      <path d="M6.6 6.6C4.06 8.06 2 12 2 12s3.5 7 10 7a9.1 9.1 0 0 0 5.4-1.6" />
      <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
      <path d="m2 2 20 20" />
    </svg>
  );
}
