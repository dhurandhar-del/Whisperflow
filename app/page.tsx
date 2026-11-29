import Link from "next/link";
import { redirect } from "next/navigation";
import { CalendarCheck, ChevronRight, Clock, LifeBuoy, Mic, NotebookPen, Stethoscope, Users } from "lucide-react";
import { apiGet, getDisplay, homeFor, requireRole } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";
import { fmtClock, fmtDate } from "@/lib/format";
import type { Me, Today } from "@/lib/types";
import { DoseStatusBadge } from "@/components/dose-status";
import { Card, PageHeader, btn } from "@/components/ui";

export default async function Home() {
  const me = await requireRole("patient", "family", "clinician", "new");
  if (me.role === "new" || me.role === "clinician") redirect(homeFor(me.role));
  if (me.role === "family") return <FamilyHome me={me} />;
  return <PatientHome me={me} />;
}

async function PatientHome({ me }: { me: Me }) {
  const [{ lang, simplified }, today] = await Promise.all([getDisplay(), apiGet<Today>("/v2/today")]);
  const t = getDictionary(lang);
  const next = today.next;
  const firstName = (me.profile?.display_name ?? "").split(" ")[0];
  const secondary = [
    { href: "/today", label: t.nav.today, Icon: CalendarCheck },
    { href: "/notes", label: t.nav.notes, Icon: NotebookPen },
    { href: "/doctor", label: t.nav.doctor, Icon: Stethoscope },
    { href: "/family", label: t.nav.family, Icon: Users },
  ];

  return (
    <div className="flex flex-col gap-6">
      <header>
        <p className="text-lg text-ink-muted">{fmtDate(today.local_date, lang)}</p>
        <h1 className="text-3xl font-bold tracking-tight lg:text-4xl">{t.home.greeting(firstName)}</h1>
      </header>

      <Card aria-labelledby="next-title">
        <h2 id="next-title" className="flex items-center gap-2 text-lg font-semibold text-ink-muted">
          <Clock aria-hidden="true" className="size-6" />
          {t.home.nextTitle}
        </h2>
        {next ? (
          <div className="mt-2 flex flex-col gap-2">
            <p className="text-2xl font-bold">
              {t.home.nextItem(next.medicine_name, fmtClock(next.local_time, lang))}
              {next.local_date !== today.local_date ? (
                <span className="block text-lg font-semibold text-ink-muted">{fmtDate(next.local_date, lang)}</span>
              ) : null}
            </p>
            {next.dose_text || next.instructions ? (
              <p className="text-lg text-ink-muted">{[next.dose_text, next.instructions].filter(Boolean).join(" · ")}</p>
            ) : null}
            <div>
              <DoseStatusBadge status={next.status} t={t} />
            </div>
          </div>
        ) : (
          <p className="mt-2 text-xl font-semibold">{today.items.length ? t.home.nextNone : t.home.noSchedule}</p>
        )}
        <Link href={today.items.length || next ? "/today" : "/today/setup"} className={`${btn.quiet} mt-2 -ml-3`}>
          {today.items.length || next ? t.home.viewToday : t.home.setupCta}
          <ChevronRight aria-hidden="true" className="size-5" />
        </Link>
      </Card>

      <Link
        href="/voice"
        className="flex min-h-28 items-center justify-center gap-4 rounded-3xl bg-accent px-6 py-6 text-3xl font-bold text-accent-ink shadow-lg hover:brightness-110"
      >
        <Mic aria-hidden="true" className="size-12" strokeWidth={2} />
        <span className="flex flex-col">
          {t.home.ask}
          {simplified ? null : <span className="text-lg font-semibold opacity-90">{t.home.askHint}</span>}
        </span>
      </Link>

      <Link
        href="/help"
        className="flex min-h-touch items-center justify-center gap-3 rounded-2xl border-4 border-danger bg-danger-soft px-6 py-4 text-2xl font-bold text-danger"
      >
        <LifeBuoy aria-hidden="true" className="size-8" />
        <span className="flex flex-col">
          {t.home.getHelp}
          <span className="text-base font-semibold">{t.home.getHelpHint}</span>
        </span>
      </Link>

      <nav aria-label={t.nav.label}>
        <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {secondary.map(({ href, label, Icon }) => (
            <li key={href}>
              <Link
                href={href}
                className="flex min-h-24 flex-col items-center justify-center gap-2 rounded-2xl border-2 border-line bg-surface-muted px-3 py-4 text-xl font-bold hover:border-accent"
              >
                <Icon aria-hidden="true" className="size-8 text-accent" />
                {label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      {me.shared_with_me.length ? <SharedList me={me} t={t} /> : null}
    </div>
  );
}

function SharedList({ me, t }: { me: Me; t: ReturnType<typeof getDictionary> }) {
  return (
    <section aria-labelledby="shared-title">
      <h2 id="shared-title" className="mb-3 text-2xl font-bold">
        {t.home.sharedWithYou}
      </h2>
      <ul className="flex flex-col gap-3">
        {me.shared_with_me.map((s) => (
          <li key={s.grant_id}>
            <Link
              href={`/people/${s.patient_id}`}
              aria-label={t.familyHome.open(s.display_name)}
              className="flex min-h-touch items-center justify-between gap-3 rounded-2xl border-2 border-line bg-surface-muted px-5 py-4 hover:border-accent"
            >
              <span>
                <span className="block text-xl font-bold">{s.display_name}</span>
                <span className="block text-base text-ink-muted">
                  {[s.relationship, ...s.scopes.map((sc) => t.family.scope[sc])].filter(Boolean).join(" · ")}
                </span>
              </span>
              <ChevronRight aria-hidden="true" className="size-7 shrink-0 text-accent" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

async function FamilyHome({ me }: { me: Me }) {
  const { lang } = await getDisplay();
  const t = getDictionary(lang);
  return (
    <div>
      <PageHeader title={t.familyHome.title} subtitle={t.familyHome.subtitle} />
      {me.shared_with_me.length ? (
        <SharedList me={me} t={t} />
      ) : (
        <p className="rounded-2xl border-2 border-dashed border-line px-5 py-8 text-center text-lg text-ink-muted">
          {t.familyHome.empty}
        </p>
      )}
    </div>
  );
}
