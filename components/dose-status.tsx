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
  recorded: "bg-success-soft text-success",
  skipped: "bg-chip text-chip-ink",
  upcoming: "bg-chip text-chip-ink",
  due: "bg-danger-soft text-danger",
  overdue: "bg-warning-soft text-warning",
};

export function DoseStatusBadge({ status, t }: { status: DoseStatus; t: Dictionary }) {
  const Icon = STATUS_ICONS[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-base font-bold ${STYLES[status]}`}
    >
      <Icon aria-hidden="true" className="size-5" strokeWidth={2.5} />
      {t.status[status]}
    </span>
  );
}
