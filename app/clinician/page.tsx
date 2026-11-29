import { apiGet, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";
import type { CalendarSlot } from "@/lib/types";
import { ClinicianCalendar } from "@/components/clinician/clinician-calendar";
import { PageHeader } from "@/components/ui";

/** The doctor's home: appointment requests to approve, then their calendar. */
export default async function ClinicianHome() {
  await requireRole("clinician");
  const [{ lang }, cal] = await Promise.all([
    getDisplay(),
    apiGet<{ time_zone: string; slots: CalendarSlot[]; requests: CalendarSlot[] }>("/v2/clinician/calendar"),
  ]);
  const t = getDictionary(lang);
  return (
    <>
      <PageHeader title={t.v3.clinician.title} />
      <ClinicianCalendar initial={cal} />
    </>
  );
}
