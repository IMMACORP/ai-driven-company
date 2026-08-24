import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/cn";
import { IconSpinner } from "./icons";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success" | "warning";
type Size = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  iconLeft?: React.ReactNode;
  iconRight?: React.ReactNode;
  fullWidth?: boolean;
}

const VARIANTS: Record<Variant, string> = {
  primary:
    "bg-primary text-primary-fg hover:bg-primary-hover focus-visible:outline-primary shadow-xs",
  secondary:
    "bg-surface text-fg border border-border-strong hover:bg-surface-2 focus-visible:outline-primary",
  ghost: "bg-transparent text-muted hover:bg-surface-2 hover:text-fg focus-visible:outline-primary",
  danger: "bg-danger text-white hover:brightness-110 focus-visible:outline-danger shadow-xs",
  success: "bg-success text-white hover:brightness-110 focus-visible:outline-success shadow-xs",
  warning: "bg-warning text-white hover:brightness-110 focus-visible:outline-warning shadow-xs",
};

const SIZES: Record<Size, string> = {
  sm: "h-8 px-3 text-[13px] gap-1.5 rounded-md",
  md: "h-9 px-3.5 text-sm gap-2 rounded-md",
  lg: "h-11 px-5 text-[15px] gap-2 rounded-lg",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = "secondary",
    size = "md",
    loading = false,
    iconLeft,
    iconRight,
    fullWidth,
    className,
    children,
    disabled,
    ...props
  },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        "inline-flex select-none items-center justify-center font-medium transition-colors",
        "outline-offset-2 disabled:pointer-events-none disabled:opacity-50",
        "[transition-property:color,background-color,border-color,filter,box-shadow]",
        VARIANTS[variant],
        SIZES[size],
        fullWidth && "w-full",
        className,
      )}
      {...props}
    >
      {loading ? (
        <IconSpinner size={size === "lg" ? 18 : 16} />
      ) : (
        iconLeft && <span className="-ml-0.5 inline-flex shrink-0">{iconLeft}</span>
      )}
      {children}
      {!loading && iconRight && <span className="-mr-0.5 inline-flex shrink-0">{iconRight}</span>}
    </button>
  );
});
