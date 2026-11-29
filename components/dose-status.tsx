import { Check, CircleDashed, Clock, BellRing, MinusCircle } from "lucide-react";
import type { DoseStatus } from "@/lib/types";
import type { Dictionary } from "@/lib/i18n";

/**
 * Dose status as a word plus an icon, never colour alone. "overdue" reads
 * "No entry yet", which is deliberately different from "Skipped (not taken)":
 * the first means nothing was recorded, the second is a confirmed skip.
 */
export const STATUS_ICONS = {
  recorded: Check,
  skipped: MinusCircle,
  upcoming: Clock,
  due: BellRing,
  overdue: CircleDashed,
} as const;

const STYLES: Record<DoseStatus, string> = {
  recorded: "border-success bg-success-soft text-success",
  skipped: "border-line bg-surface text-ink-muted",
  upcoming: "border-line bg-surface text-ink-muted",
  due: "border-accent bg-accent-soft text-accent",
  overdue: "border-warning bg-warning-soft text-warning",
};

export function DoseStatusBadge({ status, t }: { status: DoseStatus; t: Dictionary }) {
  const Icon = STATUS_ICONS[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border-2 px-3 py-1 text-base font-bold ${STYLES[status]}`}
    >
      <Icon aria-hidden="true" className="size-5" strokeWidth={2.5} />
      {t.status[status]}
    </span>
  );
}
