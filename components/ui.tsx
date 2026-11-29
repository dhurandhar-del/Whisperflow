import { AlertCircle, CheckCircle2, Info, Loader2 } from "lucide-react";

/**
 * Glass design system primitives (v3). Pill buttons at least 56px tall,
 * translucent cards, chips that always carry words (never colour alone).
 */
const pill = "inline-flex min-h-touch items-center justify-center gap-2.5 rounded-full px-7 font-bold no-underline disabled:opacity-60 disabled:cursor-not-allowed";

export const btn = {
  /** Leaf gradient: the one primary action on a screen. */
  primary: `${pill} leaf-gradient border-[1.5px] border-leaf text-xl text-leaf-ink shadow-[var(--shadow-leaf)] hover:-translate-y-0.5 hover:brightness-105`,
  /** White pill with rose text. */
  secondary: `${pill} border-[1.5px] border-line-strong bg-surface text-xl text-accent hover:-translate-y-0.5 hover:bg-accent-soft`,
  /** Coral: help and urgent actions. */
  help: `${pill} border-[1.5px] border-danger-line bg-danger-soft text-xl text-danger hover:-translate-y-0.5`,
  danger: `${pill} border-[1.5px] border-danger-line bg-danger-soft text-xl text-danger hover:-translate-y-0.5`,
  /** A text link that still meets the touch-target size. */
  quiet: "inline-flex min-h-touch items-center gap-2 rounded-xl px-1 text-lg font-bold text-accent hover:underline underline-offset-4 disabled:opacity-60",
  /** Smaller pill for actions inside a list row. */
  small: "inline-flex min-h-[3.25rem] items-center justify-center gap-2 rounded-full px-5 text-lg font-bold",
};

export const field = {
  label: "mb-1.5 block text-lg font-bold",
  input:
    "w-full min-h-16 rounded-2xl border-[1.5px] border-line-strong bg-field px-5 text-xl text-ink placeholder:text-ink-muted/70 focus:border-accent",
  hint: "mt-1 text-base text-ink-muted",
};

/** Page title in Sora, with an optional subtitle, as in the design. */
export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: React.ReactNode }) {
  return (
    <header className="mm-in mb-7">
      <h1 className="text-3xl leading-tight font-semibold md:text-4xl">{title}</h1>
      {subtitle ? <p className="mt-1 text-lg text-ink-muted">{subtitle}</p> : null}
      {children}
    </header>
  );
}

type CardProps = {
  children: React.ReactNode;
  className?: string;
  as?: "section" | "div" | "li" | "article";
  /** Stagger index for the entrance animation. */
  delay?: number;
} & React.HTMLAttributes<HTMLElement>;

/** Translucent glass card. */
export function Card({ children, className = "", as: Tag = "section", delay, style, ...rest }: CardProps) {
  return (
    <Tag
      className={`glass mm-in flex flex-col gap-4 rounded-3xl p-6 md:p-7 ${className}`}
      style={delay !== undefined ? { animationDelay: `${delay * 0.08}s`, ...style } : style}
      {...rest}
    >
      {children}
    </Tag>
  );
}

export function CardTitle({ children, id, className = "" }: { children: React.ReactNode; id?: string; className?: string }) {
  return (
    <h2 id={id} className={`text-2xl font-semibold ${className}`}>
      {children}
    </h2>
  );
}

export type ChipTone = "rose" | "leaf" | "coral" | "neutral" | "amber";

const CHIP: Record<ChipTone, string> = {
  rose: "bg-accent-soft text-accent",
  leaf: "bg-success-soft text-success",
  coral: "bg-danger-soft text-danger",
  neutral: "bg-chip text-chip-ink",
  amber: "bg-warning-soft text-warning",
};

export function Chip({ tone = "neutral", icon: Icon, children, className = "" }: {
  tone?: ChipTone;
  icon?: React.ComponentType<{ className?: string; "aria-hidden"?: boolean | "true"; strokeWidth?: number }>;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-base leading-tight font-bold ${CHIP[tone]} ${className}`}>
      {Icon ? <Icon aria-hidden="true" className="size-4 shrink-0" strokeWidth={2.5} /> : null}
      {children}
    </span>
  );
}

/** Rounded icon tile used on stat cards. */
export function IconTile({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <span aria-hidden="true" className={`flex size-12 shrink-0 items-center justify-center rounded-2xl bg-accent-soft text-accent ${className}`}>
      {children}
    </span>
  );
}

/** A row separated by the design's blush rule. */
export function Row({ children, className = "", as: Tag = "div" }: { children: React.ReactNode; className?: string; as?: "div" | "li" }) {
  return <Tag className={`flex flex-wrap items-center justify-between gap-4 border-t-[1.5px] border-line py-5 ${className}`}>{children}</Tag>;
}

/** Initial in a soft rose circle. */
export function Avatar({ name, size = "md" }: { name: string; size?: "md" | "lg" }) {
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center rounded-full bg-accent-soft font-bold text-accent ${
        size === "lg" ? "size-16 text-2xl" : "size-14 text-xl"
      }`}
    >
      {(name.trim()[0] ?? "?").toUpperCase()}
    </span>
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
      ? "border-success/40 bg-success-soft text-success"
      : kind === "error"
        ? "border-danger-line bg-danger-soft text-danger"
        : kind === "warning"
          ? "border-warning/40 bg-warning-soft text-warning"
          : "border-line-strong bg-surface-muted text-ink";
  const Icon = kind === "success" ? CheckCircle2 : kind === "info" ? Info : AlertCircle;
  return (
    <p
      role={kind === "error" ? "alert" : "status"}
      className={`flex items-start gap-3 rounded-2xl border-[1.5px] px-5 py-4 text-lg font-bold ${style} ${className}`}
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
  return <Chip tone="amber" icon={Info}>{label}</Chip>;
}

/** Segmented control (Settings): a radio group styled as pills. */
export function Segmented<T extends string>({ label, value, options, onChange, disabled }: {
  label: string;
  value: T;
  options: { value: T; label: string; lang?: string }[];
  onChange: (v: T) => void;
  disabled?: boolean;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex w-full gap-1 rounded-full bg-surface-muted p-1.5 sm:w-auto sm:gap-1.5">
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={on}
            lang={o.lang}
            disabled={disabled}
            onClick={() => onChange(o.value)}
            className={`min-h-12 min-w-0 flex-1 rounded-full px-2 text-base font-bold sm:flex-none sm:px-5 sm:text-lg ${
              on ? "bg-surface text-accent shadow-[0_1px_4px_rgb(156_53_96/0.15)]" : "text-ink-muted hover:text-ink"
            }`}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/** On/off switch with a visible state word for screen readers. */
export function Toggle({ label, checked, onChange, disabled }: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="inline-flex min-h-touch shrink-0 items-center rounded-full px-1"
    >
      <span aria-hidden="true" className={`relative block h-9 w-16 rounded-full transition-colors ${checked ? "bg-leaf" : "bg-line-strong"}`}>
        <span className={`absolute top-1 size-7 rounded-full bg-white shadow transition-all ${checked ? "right-1" : "left-1"}`} />
      </span>
    </button>
  );
}
