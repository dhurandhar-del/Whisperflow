"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  CalendarCheck,
  ClipboardList,
  Home,
  LifeBuoy,
  Mic,
  NotebookPen,
  Pill,
  Settings,
  Stethoscope,
  Users,
} from "lucide-react";
import { useT } from "@/components/i18n-provider";
import type { Role } from "@/lib/types";
import type { Dictionary } from "@/lib/i18n";

type Tab = { href: string; label: keyof Dictionary["nav"]; Icon: typeof Home; phone: boolean };

// Patient: Home + the four PRD destinations on the phone bar; Ask, Get help
// and Settings join them in the desktop sidebar.
const TABS: Record<Exclude<Role, "new">, Tab[]> = {
  patient: [
    { href: "/", label: "home", Icon: Home, phone: true },
    { href: "/today", label: "today", Icon: CalendarCheck, phone: true },
    { href: "/notes", label: "notes", Icon: NotebookPen, phone: true },
    { href: "/doctor", label: "doctor", Icon: Stethoscope, phone: true },
    { href: "/family", label: "family", Icon: Users, phone: true },
    { href: "/voice", label: "ask", Icon: Mic, phone: false },
    { href: "/help", label: "help", Icon: LifeBuoy, phone: false },
    { href: "/settings", label: "settings", Icon: Settings, phone: false },
  ],
  family: [
    { href: "/", label: "people", Icon: Users, phone: true },
    { href: "/settings", label: "settings", Icon: Settings, phone: true },
  ],
  clinician: [
    { href: "/clinician", label: "visits", Icon: ClipboardList, phone: true },
    { href: "/settings", label: "settings", Icon: Settings, phone: true },
  ],
};

/**
 * Bottom tab bar on phones and tablets; a left sidebar from 1024px. Carries
 * `data-app-nav`, which globals.css uses to make room for it.
 */
export function AppNav({ role }: { role: Role }) {
  const pathname = usePathname();
  const t = useT();
  if (role === "new") return null;
  const tabs = TABS[role];

  return (
    <nav
      data-app-nav
      aria-label={t.nav.label}
      className="fixed inset-x-0 bottom-0 z-40 border-t-2 border-line bg-surface pb-[env(safe-area-inset-bottom)] lg:inset-y-0 lg:right-auto lg:w-(--spacing-sidebar) lg:border-t-0 lg:border-r-2 lg:pb-0"
    >
      <p className="hidden items-center gap-3 px-7 pt-10 pb-8 text-2xl font-bold text-accent lg:flex">
        <Pill aria-hidden="true" className="size-8 shrink-0" />
        {t.appName}
      </p>
      <ul className="mx-auto flex max-w-screen-sm lg:mx-0 lg:max-w-none lg:flex-col lg:gap-1 lg:px-4">
        {tabs.map(({ href, label, Icon, phone }) => {
          const active = href === "/" ? pathname === "/" || pathname.startsWith("/people") : pathname.startsWith(href);
          return (
            <li key={href} className={`flex-1 lg:flex-none ${phone ? "" : "hidden lg:block"}`}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-nav flex-col items-center justify-center gap-1 px-1 py-2 text-sm font-semibold leading-tight lg:min-h-touch lg:flex-row lg:justify-start lg:gap-4 lg:rounded-2xl lg:px-4 lg:py-3 lg:text-lg ${
                  active ? "bg-accent-soft text-accent" : "text-ink-muted hover:bg-surface-muted hover:text-ink"
                }`}
              >
                <Icon aria-hidden="true" strokeWidth={active ? 2.5 : 2} className="size-7 shrink-0" />
                <span className="text-center">{t.nav[label]}</span>
                {/* Active state: colour, weight and this bar, not colour alone. */}
                <span
                  aria-hidden="true"
                  className={`h-1 w-8 rounded-full lg:ml-auto lg:h-7 lg:w-1 ${active ? "bg-accent" : "bg-transparent"}`}
                />
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
