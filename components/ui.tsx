import { AlertCircle, CheckCircle2, Info, Loader2 } from "lucide-react";

/** Shared class strings. Primary controls are at least 56px tall (min-h-touch). */
export const btn = {
  primary:
    "inline-flex min-h-touch items-center justify-center gap-2 rounded-2xl bg-accent px-6 py-3 text-xl font-bold text-accent-ink hover:brightness-110 disabled:opacity-60",
  secondary:
    "inline-flex min-h-touch items-center justify-center gap-2 rounded-2xl border-2 border-line bg-surface px-5 py-3 text-lg font-semibold text-ink hover:bg-surface-muted disabled:opacity-60",
  danger:
    "inline-flex min-h-touch items-center justify-center gap-2 rounded-2xl bg-danger px-6 py-3 text-xl font-bold text-surface hover:brightness-110 disabled:opacity-60",
  quiet:
    "inline-flex min-h-touch items-center justify-center gap-2 rounded-xl px-3 text-base font-semibold text-accent underline underline-offset-4 hover:text-ink disabled:opacity-60",
};

export const field = {
  label: "mb-1 block text-lg font-semibold",
  input:
    "w-full min-h-touch rounded-xl border-2 border-line bg-surface px-4 py-3 text-lg text-ink placeholder:text-ink-muted/70 focus:border-accent",
  hint: "mt-1 text-base text-ink-muted",
};

export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: React.ReactNode }) {
  return (
    <header className="mb-6">
      <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
      {subtitle ? <p className="mt-2 text-lg text-ink-muted">{subtitle}</p> : null}
      {children}
    </header>
  );
}

export function Card({ children, className = "", as: Tag = "section", ...rest }: {
  children: React.ReactNode;
  className?: string;
  as?: "section" | "div" | "li" | "article";
} & React.HTMLAttributes<HTMLElement>) {
  return (
    <Tag className={`rounded-2xl border-2 border-line bg-surface-muted px-5 py-5 ${className}`} {...rest}>
      {children}
    </Tag>
  );
}

/**
 * A status line announced to screen readers. "error" uses role=alert;
 * the others are polite. Always text plus an icon, never colour alone.
 */
export function Notice({ kind, children, className = "" }: {
  kind: "success" | "error" | "info" | "warning";
  children: React.ReactNode;
  className?: string;
}) {
  const style =
    kind === "success"
      ? "border-success bg-success-soft text-success"
      : kind === "error"
        ? "border-danger bg-danger-soft text-danger"
        : kind === "warning"
          ? "border-warning bg-warning-soft text-warning"
          : "border-line bg-surface-muted text-ink";
  const Icon = kind === "success" ? CheckCircle2 : kind === "info" ? Info : AlertCircle;
  return (
    <p
      role={kind === "error" ? "alert" : "status"}
      className={`flex items-start gap-3 rounded-2xl border-2 px-5 py-4 text-lg font-semibold ${style} ${className}`}
    >
      <Icon aria-hidden="true" className="mt-0.5 size-6 shrink-0" />
      <span>{children}</span>
    </p>
  );
}

/** A polite live region that is always mounted, so updates are announced. */
export function LiveRegion({ message }: { message: string | null }) {
  return (
    <div aria-live="polite" role="status" className="sr-only">
      {message ?? ""}
    </div>
  );
}

export function Spinner({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <Loader2 aria-hidden="true" className="spin size-6" />
      <span>{label}</span>
    </span>
  );
}

export function SimulatedBadge({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border-2 border-warning bg-warning-soft px-3 py-0.5 text-base font-bold text-warning">
      <Info aria-hidden="true" className="size-4" />
      {label}
    </span>
  );
}
