import { apiGet, getT, requireRole } from "@/lib/api-server";
import type { HelpContact, Sharing } from "@/lib/types";
import { SharingClient } from "@/components/family/sharing-client";
import { PageHeader } from "@/components/ui";

export default async function FamilyPage() {
  const me = await requireRole("patient");
  const [t, sharing, help] = await Promise.all([
    getT(),
    apiGet<Sharing>("/v2/family/sharing"),
    apiGet<{ contacts: HelpContact[] }>("/v2/help/contacts"),
  ]);
  return (
    <>
      <PageHeader title={t.family.title} subtitle={t.family.subtitle} />
      <SharingClient initial={sharing} timeZone={me.profile!.time_zone} helpNames={help.contacts.map((c) => c.name)} />
    </>
  );
}
