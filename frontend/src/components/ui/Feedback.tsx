import { cn } from "@/lib/cn";
import { IconAlert, IconCheckCircle, IconInfo } from "./icons";

/* ── Skeleton ─────────────────────────────────────────────────────────── */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-md bg-surface-2",
        "after:absolute after:inset-0 after:-translate-x-full after:animate-[shimmer_1.5s_infinite]",
        "after:bg-gradient-to-r after:from-transparent after:via-black/5 after:to-transparent",
        "dark:after:via-white/5",
        className,
      )}
    />
  );
}

export function Spinner({ size = 18, className }: { size?: number; className?: string }) {
  return (
    <svg
      width={size} height={size} viewBox="0 0 24 24" fill="none"
      className={cn("animate-spin text-muted", className)} aria-hidden="true"
    >
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2.2" style={{ opacity: 0.25 }} />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}

/* ── Alert (inline banner) ────────────────────────────────────────────── */
type AlertTone = "danger" | "success" | "warning" | "info";

const ALERT_STYLES: Record<AlertTone, { wrap: string; icon: React.ReactNode }> = {
  danger: { wrap: "bg-danger-soft text-danger-fg border-danger/20", icon: <IconAlert size={16} /> },
  success: { wrap: "bg-success-soft text-success-fg border-success/20", icon: <IconCheckCircle size={16} /> },
  warning: { wrap: "bg-warning-soft text-warning-fg border-warning/20", icon: <IconAlert size={16} /> },
  info: { wrap: "bg-info-soft text-info-fg border-info/20", icon: <IconInfo size={16} /> },
};

export function Alert({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: AlertTone;
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}) {
  const s = ALERT_STYLES[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn("flex items-start gap-2.5 rounded-lg border px-3.5 py-3 text-sm", s.wrap, className)}
    >
      <span className="mt-0.5 shrink-0">{s.icon}</span>
      <div className="min-w-0">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className={cn(title ? "mt-0.5" : "", "opacity-90")}>{children}</div>}
      </div>
    </div>
  );
}

/* ── Empty state ──────────────────────────────────────────────────────── */
export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-dashed border-border-strong bg-surface px-6 py-14 text-center",
        className,
      )}
    >
      {icon && (
        <div className="mb-3 inline-flex h-11 w-11 items-center justify-center rounded-xl bg-surface-2 text-subtle">
          {icon}
        </div>
      )}
      <p className="text-sm font-semibold text-fg">{title}</p>
      {description && <p className="mt-1 max-w-sm text-[13px] text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
