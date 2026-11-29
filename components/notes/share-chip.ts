import type { Dictionary } from "@/lib/i18n";
import type { Note } from "@/lib/types";

/** The design's single summary chip for a note: who can see it, or that its reading went to vitals. */
export function shareChip(n: Note, t: Dictionary): string {
  const shared = n.shared_with ?? [];
  const clinician = shared.find((s) => s.kind === "clinician");
  const family = shared.filter((s) => s.kind === "family").map((s) => s.name.split(" ")[0]);
  if (clinician) return t.v3.notes.sharedWith(shortDoctor(clinician.name));
  if (family.length) return t.v3.notes.sharedWith(family.join(", "));
  if (n.vitals?.length) return t.v3.notes.addedToVitals;
  return t.v3.notes.onlyMe;
}

/** "Dr. Meera Rao" -> "Dr. Rao", as the design abbreviates clinicians. */
export function shortDoctor(name: string): string {
  const parts = name.trim().split(/\s+/);
  return parts.length >= 3 && /^dr\.?$/i.test(parts[0]) ? `${parts[0]} ${parts[parts.length - 1]}` : name;
}

/** Every chip for a note card (family, clinician, vitals), or "Only me". */
export function shareChips(n: Note, t: Dictionary): string[] {
  const shared = n.shared_with ?? [];
  const out = shared.map((s) => t.v3.notes.sharedWith(s.kind === "clinician" ? shortDoctor(s.name) : s.name.split(" ")[0]));
  if (n.vitals?.length) out.push(t.v3.notes.addedToVitals);
  return out.length ? out : [t.v3.notes.onlyMe];
}
