import { apiGet, getT, requireRole } from "@/lib/api-server";
import type { Note, Slot, Visit } from "@/lib/types";
import { DoctorClient } from "@/components/doctor/doctor-client";
import { PageHeader } from "@/components/ui";

export default async function DoctorPage() {
  await requireRole("patient");
  const [t, slots, visits, notes] = await Promise.all([
    getT(),
    apiGet<{ time_zone: string; slots: Slot[] }>("/v2/visits/slots"),
    apiGet<{ time_zone: string; visits: Visit[] }>("/v2/visits"),
    apiGet<{ notes: Note[] }>("/v2/notes"),
  ]);
  return (
    <>
      <PageHeader title={t.doctor.title} subtitle={t.doctor.subtitle} />
      <DoctorClient timeZone={slots.time_zone} initialSlots={slots.slots} initialVisits={visits.visits} notes={notes.notes} />
    </>
  );
}
