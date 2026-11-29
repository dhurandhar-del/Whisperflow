import Link from "next/link";
import { Check } from "lucide-react";
import { apiGetOrNull, getDisplay } from "@/lib/api-server";
import { getDictionary, type Dictionary } from "@/lib/i18n";
import { fmtTimeIn } from "@/lib/format";
import type { Me, Today } from "@/lib/types";
import { Avatar, Card, Chip, PageHeader, btn } from "@/components/ui";

/** Today's counts as the design's chips: taken, due now, no entry, later. */
export function TodayChips({ today, t }: { today: Today; t: Dictionary }) {
  const c = today.counts;
  return (
    <div className="flex flex-wrap gap-3">
      {c.recorded ? <Chip tone="leaf" icon={Check}>{t.v3.today.taken(c.recorded)}</Chip> : null}
      {c.due ? <Chip tone="coral">{t.v3.today.dueNow(c.due)}</Chip> : null}
      {c.overdue ? <Chip tone="amber">{t.v3.today.noEntry(c.overdue)}</Chip> : null}
      {c.skipped ? <Chip>{t.v3.today.skipped(c.skipped)}</Chip> : null}
      {c.upcoming ? <Chip>{t.v3.today.later(c.upcoming)}</Chip> : null}
    </div>
  );
}

/** Family role home: "People you care for". */
export async function FamilyHome({ me }: { me: Me }) {
  const { lang } = await getDisplay();
  const t = getDictionary(lang);
  const people = await Promise.all(
    me.shared_with_me.map(async (s) => ({
      s,
      today: s.scopes.includes("doses")
        ? await apiGetOrNull<Today>(`/v2/today?patient_id=${encodeURIComponent(s.patient_id)}`)
        : null,
    })),
  );
  const first = me.shared_with_me[0]?.display_name.split(" ")[0];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t.v3.people.title} />
      {people.length === 0 ? (
        <Card>
          <p className="text-lg text-ink-muted">{t.familyHome.empty}</p>
        </Card>
      ) : (
        people.map(({ s, today }, i) => (
          <Card key={s.grant_id} delay={i + 1}>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-4">
                <Avatar name={s.display_name} size="lg" />
                <div>
                  {/* The grant's relationship is written from the patient's side ("Son"), so it is not shown here. */}
                  <p className="text-[1.444rem] leading-tight font-bold">{s.display_name}</p>
                  {today ? (
                    <p className="text-lg text-ink-muted">{t.v3.people.updated(fmtTimeIn(today.refreshed_at, lang, today.patient.time_zone))}</p>
                  ) : null}
                </div>
              </div>
              <Link href={`/people/${s.patient_id}`} aria-label={t.familyHome.open(s.display_name)} className={btn.primary}>
                {t.v3.people.open}
              </Link>
            </div>
            {today ? <TodayChips today={today} t={t} /> : null}
          </Card>
        ))
      )}
      {first ? <p className="text-lg text-ink-muted">{t.v3.people.readOnly(first)}</p> : null}
    </div>
  );
}
