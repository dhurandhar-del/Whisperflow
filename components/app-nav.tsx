"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { CalendarCheck, ClipboardList, HeartPulse, Home, Mic, NotebookPen, Settings, Users } from "lucide-react";
import { useT } from "@/components/i18n-provider";
import type { Role } from "@/lib/types";

type Tab = { href: string; label: string; Icon: typeof Home; mic?: boolean };

/**
 * The floating pill navigation from the design. Patients get Home, Today,
 * a raised "Tap to speak", Health and Notes; family and clinicians get
 * their one list and Settings. Carries `data-app-nav`, which globals.css
 * uses to leave room for it.
 */
export function AppNav({ role }: { role: Role }) {
  const pathname = usePathname();
  const t = useT();
  if (role === "new") return null;

  const tabs: Tab[] =
    role === "patient"
      ? [
          { href: "/", label: t.nav.home, Icon: Home },
          { href: "/today", label: t.nav.today, Icon: CalendarCheck },
          { href: "/voice", label: t.v3.nav.tapToSpeak, Icon: Mic, mic: true },
          { href: "/health", label: t.v3.nav.health, Icon: HeartPulse },
          { href: "/notes", label: t.nav.notes, Icon: NotebookPen },
        ]
      : role === "family"
        ? [
            { href: "/", label: t.v3.nav.people, Icon: Users },
            { href: "/settings", label: t.nav.settings, Icon: Settings },
          ]
        : [
            { href: "/clinician", label: t.v3.nav.visits, Icon: ClipboardList },
            { href: "/settings", label: t.nav.settings, Icon: Settings },
          ];

  const isActive = (href: string) =>
    href === "/" ? pathname === "/" || pathname.startsWith("/people") : pathname === href || pathname.startsWith(`${href}/`);

  return (
    <nav
      data-app-nav
      aria-label={t.nav.label}
      className="glass fixed inset-x-2 bottom-[max(0.5rem,env(safe-area-inset-bottom))] z-40 rounded-full p-1.5 shadow-[var(--shadow-nav)] md:inset-x-auto md:bottom-6 md:left-1/2 md:w-max md:max-w-[calc(100vw-2rem)] md:-translate-x-1/2 md:p-2.5"
    >
      <ul className="flex items-center justify-between gap-0.5 md:justify-center md:gap-1">
        {tabs.map(({ href, label, Icon, mic }) => {
          const active = isActive(href);
          if (mic) {
            return (
              <li key={href} className="shrink-0">
                <Link
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className="mm-pulse leaf-gradient mx-0.5 flex min-h-14 items-center gap-3 rounded-full p-1 text-lg font-bold text-leaf-ink no-underline shadow-[var(--shadow-leaf)] md:mx-2 md:min-h-[4.5rem] md:pr-7 md:text-xl"
                >
                  <span className="flex size-12 items-center justify-center rounded-full bg-white/20 md:size-14">
                    <Mic aria-hidden="true" className="size-7" strokeWidth={2.25} />
                  </span>
                  <span className="sr-only md:not-sr-only">{label}</span>
                </Link>
              </li>
            );
          }
          return (
            <li key={href} className="min-w-0 flex-1 md:flex-none">
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-14 flex-col items-center justify-center gap-0.5 rounded-full px-0.5 text-[0.7rem] leading-tight font-bold no-underline min-[420px]:text-xs md:flex-row md:gap-2 md:px-5 md:text-lg ${
                  active ? "bg-accent-soft text-accent" : "text-ink-muted hover:text-ink"
                }`}
              >
                <Icon aria-hidden="true" className="size-6 shrink-0" strokeWidth={active ? 2.5 : 2} />
                <span className="max-w-full truncate">{label}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
