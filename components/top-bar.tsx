import Link from "next/link";
import { Settings } from "lucide-react";
import type { Dictionary } from "@/lib/i18n";
import type { Role } from "@/lib/types";
import { LogoMark, Wordmark } from "@/components/brand";
import { SignOutButton } from "@/components/auth/sign-out-button";

/**
 * Glass header from the design: the mark and name (home link), who is
 * signed in, Settings, and Sign out.
 */
export function TopBar({ role, name, t }: { role: Role; name: string; t: Dictionary }) {
  if (role === "new") return null;
  const home = role === "clinician" ? "/clinician" : "/";
  const label =
    role === "family" ? `${name} · ${t.v3.signin.family}` : role === "clinician" ? `${name}` : name;
  return (
    <header className="glass sticky top-0 z-30 rounded-none border-x-0 border-t-0 shadow-none">
      <div className="mx-auto flex max-w-[1200px] items-center justify-between gap-3 px-4 py-3 md:px-10 md:py-4">
        <Link href={home} className="flex min-h-touch items-center gap-3 rounded-xl text-ink no-underline">
          <LogoMark size={40} />
          <Wordmark className="text-2xl max-[380px]:sr-only" />
        </Link>
        <div className="flex min-w-0 items-center gap-2 md:gap-4">
          <span className="hidden truncate text-lg text-ink-muted sm:inline">{label}</span>
          <Link
            href="/settings"
            aria-label={t.nav.settings}
            className="inline-flex size-12 min-h-12 shrink-0 items-center justify-center rounded-full border-[1.5px] border-line bg-field text-accent hover:bg-accent-soft"
          >
            <Settings aria-hidden="true" className="size-6" />
          </Link>
          <SignOutButton
            labelClassName="max-sm:sr-only"
            className="inline-flex min-h-12 shrink-0 items-center gap-2 rounded-full border-[1.5px] border-line bg-field px-3 text-lg font-bold text-accent hover:bg-accent-soft sm:px-4 md:px-5"
          />
        </div>
      </div>
    </header>
  );
}
