import { apiGet, getT, requireRole } from "@/lib/api-server";
import { dateIn } from "@/lib/format";
import type { Note } from "@/lib/types";
import { NotesClient } from "@/components/notes/notes-client";
import { PageHeader } from "@/components/ui";

export default async function NotesPage() {
  const me = await requireRole("patient");
  const [t, data] = await Promise.all([getT(), apiGet<{ notes: Note[] }>("/v2/notes")]);
  // The patient's "today", for the date picker's default and maximum.
  const today = dateIn(new Date().toISOString(), me.profile!.time_zone);
  return (
    <>
      <PageHeader title={t.notes.title} subtitle={t.notes.subtitle} />
      <NotesClient initialNotes={data.notes} today={today} />
    </>
  );
}
