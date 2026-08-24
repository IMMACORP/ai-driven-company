"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/cn";
import { useSSE } from "@/hooks/useSSE";
import { useI18n } from "@/lib/i18n";
import { APP_NAME, APP_ORG } from "@/lib/appConfig";
import { getMe, logout } from "@/lib/api-client";
import { ThemeToggle } from "./ThemeToggle";
import { LanguageToggle } from "./LanguageToggle";
import {
  IconDashboard,
  IconWorkflow,
  IconInbox,
  IconBook,
  IconUsers,
  IconBolt,
  IconMenu,
  IconX,
  IconActivity,
  IconCoin,
  IconShield,
} from "@/components/ui/icons";

interface NavItem {
  href: string;
  /** key under common.nav */
  labelKey: string;
  icon: React.ReactNode;
  match: (path: string) => boolean;
}

const NAV: NavItem[] = [
  { href: "/", labelKey: "dashboard", icon: <IconDashboard size={18} />, match: (p) => p === "/" },
  { href: "/companies", labelKey: "company", icon: <IconUsers size={18} />, match: (p) => p.startsWith("/companies") },
  { href: "/console", labelKey: "console", icon: <IconBolt size={18} />, match: (p) => p.startsWith("/console") },
  { href: "/workflow", labelKey: "workflow", icon: <IconWorkflow size={18} />, match: (p) => p.startsWith("/workflow") },
  { href: "/approvals", labelKey: "approvals", icon: <IconInbox size={18} />, match: (p) => p.startsWith("/approvals") },
  { href: "/activity", labelKey: "activity", icon: <IconActivity size={18} />, match: (p) => p.startsWith("/activity") },
  { href: "/audit", labelKey: "audit", icon: <IconShield size={18} />, match: (p) => p.startsWith("/audit") },
  { href: "/usage", labelKey: "usage", icon: <IconCoin size={18} />, match: (p) => p.startsWith("/usage") },
  { href: "/knowledge", labelKey: "knowledge", icon: <IconBook size={18} />, match: (p) => p.startsWith("/knowledge") },
];

function Brand() {
  return (
    <div className="flex items-center gap-2.5">
      <span
        className="inline-flex h-8 w-8 items-center justify-center overflow-hidden rounded-lg bg-[#1e2227] text-sm font-bold text-white shadow-xs"
        aria-hidden="true"
      >
        {APP_NAME.charAt(0)}
      </span>
      <div className="leading-tight">
        <div className="text-sm font-semibold text-fg">{APP_NAME}</div>
        <div className="text-[11px] text-subtle">{APP_ORG}</div>
      </div>
    </div>
  );
}

function NavList({ pathname, onNavigate }: { pathname: string; onNavigate?: () => void }) {
  const { t } = useI18n();
  return (
    <nav className="flex flex-col gap-0.5" aria-label={t("common.nav.aria")}>
      {NAV.map((item) => {
        const active = item.match(pathname);
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-primary-soft text-primary"
                : "text-muted hover:bg-surface-2 hover:text-fg",
            )}
          >
            <span className={cn("shrink-0", active ? "text-primary" : "text-subtle group-hover:text-fg")}>
              {item.icon}
            </span>
            {t(`common.nav.${item.labelKey}`)}
          </Link>
        );
      })}
    </nav>
  );
}

function LiveStatus() {
  const { status } = useSSE({});
  const { t } = useI18n();
  const meta =
    status === "open"
      ? { dot: "bg-success", label: t("common.live.open"), pulse: true }
      : status === "connecting"
        ? { dot: "bg-warning", label: t("common.live.connecting"), pulse: true }
        : { dot: "bg-subtle", label: t("common.live.offline"), pulse: false };
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2.5 py-1 text-xs font-medium text-muted"
      title={`SSE: ${status}`}
    >
      <span className="relative flex h-1.5 w-1.5">
        {meta.pulse && (
          <span className={cn("absolute inline-flex h-full w-full animate-ping rounded-full opacity-75", meta.dot)} />
        )}
        <span className={cn("relative inline-flex h-1.5 w-1.5 rounded-full", meta.dot)} />
      </span>
      <span className="hidden sm:inline">{meta.label}</span>
    </span>
  );
}

const PAGE_TITLES: { match: (p: string) => boolean; titleKey: string }[] = [
  { match: (p) => p === "/", titleKey: "dashboard" },
  { match: (p) => p.startsWith("/companies"), titleKey: "company" },
  { match: (p) => p.startsWith("/console"), titleKey: "console" },
  { match: (p) => p.startsWith("/workflow"), titleKey: "workflow" },
  { match: (p) => p.startsWith("/activity"), titleKey: "activity" },
  { match: (p) => p.startsWith("/audit"), titleKey: "audit" },
  { match: (p) => p.startsWith("/usage"), titleKey: "usage" },
  { match: (p) => p.startsWith("/approvals"), titleKey: "approvals" },
  { match: (p) => p.startsWith("/knowledge"), titleKey: "knowledge" },
];

function UserMenu() {
  const { t } = useI18n();
  const [username, setUsername] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getMe()
      .then((r) => setUsername(r.user.username))
      .catch(() => {});
  }, []);

  async function onLogout() {
    setBusy(true);
    try {
      await logout();
    } catch {
      /* vẫn điều hướng về login dù lỗi */
    }
    window.location.href = "/login";
  }

  return (
    <div className="flex items-center gap-2">
      {username && <span className="hidden text-xs text-muted sm:inline">{username}</span>}
      <button
        onClick={onLogout}
        disabled={busy}
        className="rounded-lg border border-border bg-surface px-2.5 py-1 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-fg disabled:opacity-50"
      >
        {t("auth.logout")}
      </button>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { t } = useI18n();
  const [drawerOpen, setDrawerOpen] = useState(false);

  // Close drawer on route change
  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawerOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  // Early-return SAU khi đã gọi hết hooks (Rules of Hooks) — tránh lỗi đổi thứ tự
  // hooks khi chuyển giữa /login (render trần) và các route khác.
  if (pathname === "/login") return <>{children}</>;
  const matched = PAGE_TITLES.find((item) => item.match(pathname));
  const currentTitle = matched ? t(`common.pageTitle.${matched.titleKey}`) : APP_NAME;

  return (
    <div className="min-h-screen">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-border bg-surface lg:flex">
        <div className="flex h-16 items-center px-5">
          <Brand />
        </div>
        <div className="flex-1 overflow-y-auto px-3 py-2">
          <NavList pathname={pathname} />
        </div>
        <div className="border-t border-border px-4 py-3 text-[11px] text-subtle">
          {t("common.tagline")}
        </div>
      </aside>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="animate-overlay-in absolute inset-0 bg-[var(--overlay)]"
            onClick={() => setDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside className="absolute inset-y-0 left-0 flex w-[17rem] max-w-[82vw] flex-col border-r border-border bg-surface shadow-lg">
            <div className="flex h-16 items-center justify-between px-5">
              <Brand />
              <button
                onClick={() => setDrawerOpen(false)}
                aria-label={t("common.nav.closeMenu")}
                className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-fg"
              >
                <IconX size={18} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto px-3 py-2">
              <NavList pathname={pathname} onNavigate={() => setDrawerOpen(false)} />
            </div>
          </aside>
        </div>
      )}

      {/* Main column */}
      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-border bg-bg/80 px-4 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-2.5">
            <button
              onClick={() => setDrawerOpen(true)}
              aria-label={t("common.nav.openMenu")}
              className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-fg lg:hidden"
            >
              <IconMenu size={20} />
            </button>
            <span className="text-sm font-semibold text-fg lg:hidden">{currentTitle}</span>
          </div>
          <div className="flex items-center gap-2.5">
            <LiveStatus />
            <LanguageToggle />
            <ThemeToggle />
            <UserMenu />
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1400px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}
