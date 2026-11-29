import { apiGet, getT, requireRole } from "@/lib/api-server";
import type { HelpContact } from "@/lib/types";
import { HelpClient } from "@/components/help/help-client";

export default async function HelpPage() {
  await requireRole("patient");
  const [t, data] = await Promise.all([getT(), apiGet<{ contacts: HelpContact[]; simulated: boolean }>("/v2/help/contacts")]);
  return (
    <div data-urgent>
      <h1 className="mb-5 text-3xl font-bold">{t.help.title}</h1>
      <HelpClient initialContacts={data.contacts} simulated={data.simulated} />
    </div>
  );
}
