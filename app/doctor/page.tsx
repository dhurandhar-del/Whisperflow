import { apiGet, apiGetOrNull, getT, requireRole } from "@/lib/api-server";
import type { Note, Packet, Slot, Visit } from "@/lib/types";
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
  const upcoming = visits.visits
    .filter((v) => (v.status === "requested" || v.status === "confirmed") && new Date(v.ends_at) > new Date())
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0];
  const packet = upcoming ? await apiGetOrNull<Packet>(`/v2/visits/${upcoming.id}/packet`) : null;
  return (
    <>
      <PageHeader title={t.v3.home.doctorTitle} />
      <DoctorClient
        timeZone={slots.time_zone}
        initialSlots={slots.slots}
        initialVisits={visits.visits}
        notes={notes.notes}
        upcomingPacket={packet}
      />
    </>
  );
}
