import Link from "next/link";
import { ChevronLeft, Video } from "lucide-react";
import { apiGet, apiGetOrNull, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary, type Dictionary } from "@/lib/i18n";
import { dateIn, fmtDate, fmtTimeIn } from "@/lib/format";
import type { ClinicianVisit, Language, Packet, PacketRecords, Vital } from "@/lib/types";
import type { Params } from "@/lib/page-types";
import { DayLegend, StackedDays } from "@/components/charts";
import { Card, CardTitle, Chip, Notice, PageHeader, btn } from "@/components/ui";

/**
 * Visit prep: only what the patient approved at booking, each item marked
 * as a reviewed prescription or patient-reported, plus the dashboard built
 * from that same snapshot.
 */
export default async function PacketPage({ params }: { params: Params<"id"> }) {
  const { id } = await params;
  await requireRole("clinician");
  const [{ lang }, packet, day] = await Promise.all([
    getDisplay(),
    apiGetOrNull<Packet>(`/v2/visits/${encodeURIComponent(id)}/packet`),
    apiGet<{ visits: ClinicianVisit[] }>("/v2/clinician/visits"),
  ]);
  const t = getDictionary(lang);
  const c = t.v3.clinician;
  const visit = day.visits.find((v) => v.id === id);
  const back = (
    <Link href="/clinician" className={`${btn.quiet} self-start`}>
      <ChevronLeft aria-hidden="true" className="size-5" />
      {c.back}
    </Link>
  );

  if (!packet) {
    return (
      <div className="flex flex-col gap-6">
        {back}
        {visit ? <PageHeader title={c.age(visit.patient_name, visit.patient_age)} subtitle={c.prepSubtitle} /> : null}
        <Notice kind="info">{visit?.status === "requested" ? c.notReady : t.clinician.unavailable}</Notice>
      </div>
    );
  }

  const r = packet.records;
  const tz = packet.patient?.time_zone ?? "Asia/Kolkata";
  const name = packet.patient?.display_name ?? visit?.patient_name ?? "";
  const minutes = Math.round((new Date(packet.appointment.ends_at).getTime() - new Date(packet.appointment.starts_at).getTime()) / 60000);

  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title={c.age(name, packet.patient?.age ?? visit?.patient_age ?? null)} subtitle={c.prepSubtitle} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card delay={1}>
          <CardTitle>{c.sharedByPatient}</CardTitle>
          <SharedRecords r={r} t={t} lang={lang} />
        </Card>
        <Card delay={2}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Chip tone={packet.appointment.status === "confirmed" ? "leaf" : "rose"}>{t.doctor.visitStatus[packet.appointment.status]}</Chip>
            <Chip icon={Video}>{c.video}</Chip>
          </div>
          <p className="font-display text-[1.667rem] font-semibold">{fmtTimeIn(packet.appointment.starts_at, lang, tz)}</p>
          <p className="text-lg">
            {fmtDate(dateIn(packet.appointment.starts_at, tz), lang, "dayShort")} · {c.minutes(minutes)}
          </p>
          <button type="button" disabled className={`${btn.primary} w-full`}>
            <Video aria-hidden="true" className="size-6" />
            {c.startCall}
          </button>
          <p className="text-base text-ink-muted">{t.v3.doctor.joinHint.split(".")[0]}.</p>
          <Link href="/clinician" className={`${btn.secondary} w-full`}>
            {c.back}
          </Link>
        </Card>
      </div>

      {r.dose_days?.length || r.vitals?.length ? <Dashboard r={r} t={t} lang={lang} /> : null}
    </div>
  );
}

function SharedRecords({ r, t, lang }: { r: PacketRecords; t: Dictionary; lang: Language }) {
  const c = t.v3.clinician;
  const doses = r.dose_days ?? [];
  const taken = doses.reduce((n, d) => n + d.taken, 0);
  const due = doses.reduce((n, d) => n + d.taken + d.skipped + d.no_entry, 0);
  const noEntry = doses.reduce((n, d) => n + d.no_entry, 0);
  const empty = !r.schedule.length && !r.notes.length && !r.vitals?.length;
  if (empty) return <p className="text-lg text-ink-muted">{t.packet.noRecords}</p>;
  return (
    <ul>
      {r.schedule.length ? (
        <Item title={c.medsTitle} chip={<Chip tone="leaf">{c.reviewed}</Chip>}>
          {r.schedule
            .map((s) => `${s.medicine_name} ${codeFor(s.times)}`)
            .join(" · ")}
          {due ? `. ${c.medsDoses(taken, due, noEntry)}` : "."}
        </Item>
      ) : null}
      {r.notes.map((n) => (
        <Item key={n.id} title={`${firstWords(n.body)} · ${fmtDate(n.observed_on, lang, "short")}`} chip={<Chip tone="rose">{c.patientReported}</Chip>}>
          {n.body}
        </Item>
      ))}
      {r.vitals?.length ? (
        <Item title={c.readings} chip={<Chip tone="rose">{c.patientReported}</Chip>}>
          {summariseVitals(r.vitals, t)}
        </Item>
      ) : null}
    </ul>
  );
}

function Item({ title, chip, children }: { title: string; chip: React.ReactNode; children: React.ReactNode }) {
  return (
    <li className="flex flex-col gap-2 border-t-[1.5px] border-line py-4">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="text-xl font-bold">{title}</span>
        {chip}
      </div>
      <p className="text-lg">{children}</p>
    </li>
  );
}

function codeFor(times: string[]) {
  const n = [0, 0, 0];
  for (const x of times) {
    const h = Number(x.slice(0, 2));
    n[h < 11 ? 0 : h < 17 ? 1 : 2] += 1;
  }
  return n.join("-");
}

function firstWords(body: string) {
  const s = body.split(/[.,\n]/)[0].trim();
  return s.length > 32 ? `${s.slice(0, 30)}…` : s;
}

type PacketVital = NonNullable<PacketRecords["vitals"]>[number];

function summariseVitals(vs: PacketVital[], t: Dictionary) {
  const v = t.v3.vitals;
  const latest = new Map<Vital["kind"], PacketVital>();
  for (const x of vs) if (!latest.has(x.kind)) latest.set(x.kind, x);
  return [...latest.values()]
    .map((x) => (x.kind === "bp" ? `${v.short.bp} ${x.value}/${x.value2}` : `${v.short[x.kind]} ${x.value} ${v.unit[x.kind]}`))
    .join(" · ");
}

function Dashboard({ r, t, lang }: { r: PacketRecords; t: Dictionary; lang: Language }) {
  const c = t.v3.clinician;
  const days = r.dose_days ?? [];
  const taken = days.reduce((n, d) => n + d.taken, 0);
  const due = days.reduce((n, d) => n + d.taken + d.skipped + d.no_entry, 0);
  const sugars = (r.vitals ?? []).filter((x) => x.kind === "sugar").map((x) => x.value);
  const avg = sugars.length ? Math.round(sugars.reduce((a, b) => a + b, 0) / sugars.length) : null;
  const range = days.length ? `${fmtDate(days[0].date, lang, "short")} – ${fmtDate(days[days.length - 1].date, lang, "short")}` : "";
  return (
    <Card delay={3}>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <CardTitle>{c.dashboard(range)}</CardTitle>
          <p className="text-lg text-ink-muted">{c.dashboardHint}</p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          {due ? <Chip tone="leaf">{c.dosesChip(taken, due, Math.round((100 * taken) / due))}</Chip> : null}
          {avg ? <Chip>{c.sugarAvg(avg)}</Chip> : null}
        </div>
      </div>
      {days.length ? (
        <>
          <DayLegend t={t} />
          <StackedDays days={days} t={t} lang={lang} height={200} lastIsToday={false} />
        </>
      ) : null}
    </Card>
  );
}
