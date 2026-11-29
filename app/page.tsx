import Link from "next/link";
import { redirect } from "next/navigation";
import { Bell, LifeBuoy, Mic } from "lucide-react";
import { apiGet, getDisplay, homeFor, requireRole } from "@/lib/api-server";
import { getDictionary, type Dictionary } from "@/lib/i18n";
import { dateIn, fmtClock, fmtDate, fmtTimeIn } from "@/lib/format";
import type { HealthSummary, HelpContact, Language, Me, Relay, Sharing, Today, Visit } from "@/lib/types";
import { Card, CardTitle, Chip, btn } from "@/components/ui";
import { TakeNext } from "@/components/home/take-next";
import { FamilyHome } from "@/components/family/people-list";
import { VoiceTrigger } from "@/components/voice/voice-sheet";
import { RelayStatus } from "@/components/help/relay-status";

export default async function Home() {
  const me = await requireRole("patient", "family", "clinician", "new");
  if (me.role === "new" || me.role === "clinician") redirect(homeFor(me.role));
  if (me.role === "family") return <FamilyHome me={me} />;
  return <PatientHome me={me} />;
}

function greetingFor(tz: string, t: Dictionary, name: string) {
  const h = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hour12: false, timeZone: tz }).format(new Date()));
  return h < 12 ? t.v3.greeting.morning(name) : h < 17 ? t.v3.greeting.afternoon(name) : t.v3.greeting.evening(name);
}

function untilText(dueAt: string, t: Dictionary): string | null {
  const mins = Math.round((new Date(dueAt).getTime() - Date.now()) / 60000);
  if (mins <= 0) return null;
  return mins < 60 ? t.v3.home.minutes(mins) : t.v3.home.hours(Math.floor(mins / 60), mins % 60);
}

function isRecent(iso: string, withinMs: number) {
  return Date.now() - new Date(iso).getTime() < withinMs;
}

function joinNames(names: string[], t: Dictionary) {
  return names.length <= 1 ? (names[0] ?? "") : `${names.slice(0, -1).join(", ")} ${t.v3.home.and} ${names[names.length - 1]}`;
}

async function PatientHome({ me }: { me: Me }) {
  const { lang } = await getDisplay();
  const t = getDictionary(lang);
  const [today, health, visits, sharing, help, relays] = await Promise.all([
    apiGet<Today>("/v2/today"),
    apiGet<HealthSummary>("/v2/health/summary"),
    apiGet<{ time_zone: string; visits: Visit[] }>("/v2/visits"),
    apiGet<Sharing>("/v2/family/sharing"),
    apiGet<{ contacts: HelpContact[] }>("/v2/help/contacts"),
    apiGet<{ relays: Relay[] }>("/v2/help/relays"),
  ]);
  // The latest call for help from the last 3 hours, e.g. "Ravi is on the way".
  const latestRelay = relays.relays.find((r) => isRecent(r.created_at, 3 * 3600_000));
  const tz = today.patient.time_zone;
  const firstName = (me.profile?.display_name ?? "").split(" ")[0];
  const contact = help.contacts.find((c) => c.auto_contact) ?? help.contacts[0];
  const upcoming = visits.visits
    .filter((v) => (v.status === "confirmed" || v.status === "requested") && new Date(v.ends_at) > new Date())
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0];

  return (
    <div className="flex flex-col gap-6">
      <header className="mm-in">
        <h1 className="text-3xl leading-tight font-semibold md:text-4xl">{greetingFor(tz, t, firstName)}</h1>
        <p className="mt-1 text-lg text-ink-muted">{fmtDate(today.local_date, lang, "day")}</p>
      </header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <NextCard today={today} t={t} lang={lang} />
        <Card delay={2} className="justify-between">
          <CardTitle>{t.v3.home.needHelp}</CardTitle>
          {latestRelay ? (
            <RelayStatus initial={latestRelay} compact />
          ) : (
            <p className="text-lg text-ink-muted">{contact ? t.v3.home.helpBody(contact.name) : t.v3.home.helpNoContact}</p>
          )}
          <Link href="/help?start=1" className={`${btn.help} min-h-[4.5rem] w-full text-[1.222rem]`}>
            <LifeBuoy aria-hidden="true" className="size-7" />
            {t.v3.home.getHelp}
          </Link>
        </Card>
      </div>

      <Card delay={3} className="!bg-surface-muted/90">
        <div className="flex flex-wrap items-center gap-6">
          <VoiceTrigger
            label={t.v3.nav.tapToSpeak}
            className="mm-pulse leaf-gradient flex size-22 shrink-0 items-center justify-center rounded-full text-leaf-ink"
          >
            <Mic aria-hidden="true" className="size-10" strokeWidth={2.25} />
          </VoiceTrigger>
          <div className="min-w-0 flex-1 basis-72">
            <CardTitle>{t.v3.home.askTitle}</CardTitle>
            <p className="text-lg text-ink-muted">{t.v3.home.askBody}</p>
            <ul className="mt-3 flex flex-wrap gap-2.5">
              {t.v3.home.askExamples.map((ex) => (
                <li key={ex}>
                  <Chip>{ex}</Chip>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Card>

      <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-4">
        <TodayTile today={today} t={t} />
        <Card delay={5}>
          <TileHead title={t.v3.home.doctorTitle}>
            {upcoming ? <Chip tone={upcoming.status === "confirmed" ? "leaf" : "rose"}>{t.doctor.visitStatus[upcoming.status]}</Chip> : null}
          </TileHead>
          {upcoming ? (
            <p className="text-lg">
              {upcoming.display_name} · {t.v3.home.videoCall}
              <br />
              {fmtDate(dateIn(upcoming.starts_at, tz), lang, "dayShort")}, {fmtTimeIn(upcoming.starts_at, lang, tz)}
            </p>
          ) : (
            <p className="text-lg text-ink-muted">{t.v3.home.noVisit}</p>
          )}
          <TileLink href="/doctor">{upcoming ? t.v3.home.getReady : t.v3.home.bookVisit}</TileLink>
        </Card>
        <Card delay={6}>
          <TileHead title={t.v3.home.healthTitle}>
            {health.doses?.pct != null ? <Chip tone="leaf">{t.v3.home.pctWeek(health.doses.pct)}</Chip> : null}
          </TileHead>
          <p className="text-lg text-ink-muted">
            {[
              health.vitals?.latest.bp ? t.v3.home.bpToday(`${health.vitals.latest.bp.value}/${health.vitals.latest.bp.value2}`) : null,
              health.notes ? t.v3.home.notesWeek(health.notes.count) : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <TileLink href="/health">{t.v3.home.openDashboard}</TileLink>
        </Card>
        <Card delay={7}>
          <TileHead title={t.v3.home.familyTitle}>
            {sharing.grants.length ? <Chip tone="rose">{t.v3.home.people(sharing.grants.length)}</Chip> : null}
          </TileHead>
          <p className="text-lg text-ink-muted">
            {sharing.grants.length
              ? t.v3.home.familyLine(joinNames(sharing.grants.map((g) => g.grantee.split(" ")[0]), t))
              : t.v3.home.familyNone}
          </p>
          <TileLink href="/family">{t.v3.home.manage}</TileLink>
        </Card>
      </div>
    </div>
  );
}

function NextCard({ today, t, lang }: { today: Today; t: Dictionary; lang: Language }) {
  const next = today.next;
  if (!next) {
    const none = today.items.length === 0;
    return (
      <Card delay={1} className="md:p-9">
        <p className="font-display text-3xl font-semibold md:text-4xl">{none ? t.v3.home.noSchedule : t.v3.home.noneNext}</p>
        {none ? null : <p className="text-xl">{t.v3.home.noneNextBody}</p>}
        <div className="mt-2 flex flex-wrap gap-4">
          <Link href={none ? "/today/setup" : "/today"} className={none ? btn.primary : btn.secondary}>
            {none ? t.v3.home.setup : t.v3.home.seeToday}
          </Link>
        </div>
      </Card>
    );
  }
  const time = fmtClock(next.local_time, lang);
  const until = untilText(next.due_at, t);
  const label =
    next.local_date !== today.local_date
      ? t.v3.home.nextOn(fmtDate(next.local_date, lang, "short"))
      : until
        ? t.v3.home.nextIn(until)
        : t.v3.home.nextNow;
  return (
    <Card delay={1} className="md:p-9">
      <Chip tone="rose" icon={Bell} className="self-start">
        {label}
      </Chip>
      <p className="font-display text-3xl font-semibold break-words md:text-[2.222rem] md:leading-tight">{next.medicine_name}</p>
      <p className="text-xl md:text-[1.222rem]">{t.v3.home.doseLine(next.dose_text, time, next.instructions)}</p>
      <TakeNext occurrence={next} timeZone={today.patient.time_zone} />
    </Card>
  );
}

function TodayTile({ today, t }: { today: Today; t: Dictionary }) {
  const c = today.counts;
  const total = today.items.length;
  const left = c.upcoming + c.due + c.overdue;
  return (
    <Card delay={4}>
      <TileHead title={t.v3.home.todayTitle}>
        {total ? <Chip tone="leaf">{t.v3.home.takenOf(c.recorded, total)}</Chip> : null}
      </TileHead>
      <p className="text-lg text-ink-muted">{!total ? t.v3.home.nothingToday : left ? t.v3.home.left(left) : t.v3.home.allDone}</p>
      <TileLink href="/today">{t.v3.home.openToday}</TileLink>
    </Card>
  );
}

function TileHead({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <CardTitle>{title}</CardTitle>
      {children}
    </div>
  );
}

function TileLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="mt-auto inline-flex min-h-11 items-center text-lg font-bold text-accent hover:underline">
      {children}
    </Link>
  );
}
