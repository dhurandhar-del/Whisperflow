import Link from "next/link";
import { apiGet, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";
import { dateIn, fmtDate, fmtTimeIn } from "@/lib/format";
import type { ClinicianVisit } from "@/lib/types";
import { Card, CardTitle, Chip, PageHeader, btn } from "@/components/ui";

/** The clinician's day: visits grouped by date, with age, records shared and status. */
export default async function ClinicianHome() {
  await requireRole("clinician");
  const [{ lang }, data] = await Promise.all([getDisplay(), apiGet<{ visits: ClinicianVisit[] }>("/v2/clinician/visits")]);
  const t = getDictionary(lang);
  const c = t.v3.clinician;

  const days = new Map<string, ClinicianVisit[]>();
  for (const v of data.visits) {
    const d = dateIn(v.starts_at, v.patient_time_zone);
    days.set(d, [...(days.get(d) ?? []), v]);
  }

  return (
    <>
      <PageHeader title={c.title} />
      {data.visits.length === 0 ? (
        <Card>
          <p className="text-center text-lg text-ink-muted">{t.clinician.empty}</p>
        </Card>
      ) : (
        <div className="flex flex-col gap-6">
          {[...days.entries()].map(([day, visits], i) => (
            <Card key={day} delay={i + 1}>
              <CardTitle>{fmtDate(day, lang, "day")}</CardTitle>
              <ul>
                {visits.map((v) => (
                  <li key={v.id} className="flex flex-wrap items-center justify-between gap-4 border-t-[1.5px] border-line py-5">
                    <div className="flex items-center gap-6">
                      <span className="min-w-[5.5rem] text-[1.222rem] font-bold text-accent md:min-w-[110px]">
                        {fmtTimeIn(v.starts_at, lang, v.patient_time_zone)}
                      </span>
                      <div>
                        <p className="text-[1.222rem] font-bold">{c.age(v.patient_name, v.patient_age)}</p>
                        <p className="text-lg text-ink-muted">
                          {v.status === "confirmed" ? `${c.video} · ${c.records(v.records_shared)}` : t.doctor.visitStatus[v.status]}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <Chip tone={v.status === "confirmed" ? "leaf" : "rose"}>{t.doctor.visitStatus[v.status]}</Chip>
                      <Link
                        href={`/clinician/visits/${v.id}`}
                        aria-label={`${t.clinician.open}: ${v.patient_name}`}
                        className={`${btn.primary} min-h-[3.25rem] text-lg`}
                      >
                        {t.v3.people.open}
                      </Link>
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
