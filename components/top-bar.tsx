import Link from "next/link";
import { LifeBuoy, Pill, Settings } from "lucide-react";
import type { Dictionary } from "@/lib/i18n";
import type { Role } from "@/lib/types";

/**
 * Phone header: app name, an always-visible Get help action for patients,
 * and Settings. Hidden on desktop, where the sidebar carries both.
 */
export function TopBar({ role, t }: { role: Role; t: Dictionary }) {
  if (role === "new") return null;
  return (
    <div className="mb-5 flex items-center justify-between gap-2 lg:hidden">
      <Link href="/" className="flex min-h-touch min-w-0 items-center gap-2 text-xl font-bold text-accent">
        <Pill aria-hidden="true" className="size-7 shrink-0" />
        {/* The name gives way to Get help on narrow phones and at larger text sizes. */}
        <span className="sr-only min-[440px]:not-sr-only">{t.appName}</span>
      </Link>
      <div className="flex min-w-0 items-center gap-1">
        {role === "patient" ? (
          <Link
            href="/help"
            className="inline-flex min-h-touch items-center gap-2 min-w-0 rounded-full border-2 border-danger px-4 py-1 text-base leading-tight font-bold text-danger hover:bg-danger-soft"
          >
            <LifeBuoy aria-hidden="true" className="size-6 shrink-0" />
            {t.nav.help}
          </Link>
        ) : null}
        {role === "patient" ? (
          <Link
            href="/settings"
            aria-label={t.nav.settings}
            className="inline-flex size-14 shrink-0 items-center justify-center rounded-full text-ink-muted hover:bg-surface-muted"
          >
            <Settings aria-hidden="true" className="size-7" />
          </Link>
        ) : null}
      </div>
    </div>
  );
}
