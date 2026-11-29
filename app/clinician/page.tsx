import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { apiGet, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";
import { fmtDateTime } from "@/lib/format";
import type { VisitStatus } from "@/lib/types";
import { PageHeader, SimulatedBadge } from "@/components/ui";

export default async function ClinicianHome() {
  const me = await requireRole("clinician");
  const [{ lang }, data] = await Promise.all([
    getDisplay(),
    apiGet<{
      visits: {
        id: string;
        status: VisitStatus;
        starts_at: string;
        ends_at: string;
        patient_name: string | null;
        patient_time_zone: string | null;
      }[];
    }>("/v2/clinician/visits"),
  ]);
  const t = getDictionary(lang);
  return (
    <>
      <PageHeader title={t.clinician.title} subtitle={t.clinician.subtitle}>
        {me.provider?.simulated ? (
          <p className="mt-3">
            <SimulatedBadge label={t.clinician.simulated} />
          </p>
        ) : null}
      </PageHeader>
      {data.visits.length === 0 ? (
        <p className="rounded-2xl border-2 border-dashed border-line px-5 py-8 text-center text-lg text-ink-muted">{t.clinician.empty}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {data.visits.map((v) => (
            <li key={v.id}>
              <Link
                href={`/clinician/visits/${v.id}`}
                className="flex min-h-touch items-center justify-between gap-3 rounded-2xl border-2 border-line bg-surface-muted px-5 py-4 hover:border-accent"
              >
                <span>
                  <span className="block text-xl font-bold">{v.patient_name ?? "—"}</span>
                  <span className="block text-lg">{fmtDateTime(v.starts_at, lang, v.patient_time_zone ?? "Asia/Kolkata")}</span>
                  <span className="block text-base text-ink-muted">
                    {t.doctor.visitStatus[v.status]} · {t.clinician.open}
                  </span>
                </span>
                <ChevronRight aria-hidden="true" className="size-7 shrink-0 text-accent" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
