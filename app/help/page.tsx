import { apiGet, getT, requireRole } from "@/lib/api-server";
import type { HelpContact, Relay } from "@/lib/types";
import type { SearchParams } from "@/lib/page-types";
import { HelpClient } from "@/components/help/help-client";
import { PageHeader } from "@/components/ui";

export default async function HelpPage({ searchParams }: { searchParams: SearchParams }) {
  await requireRole("patient");
  const [t, data, relays, sp] = await Promise.all([
    getT(),
    apiGet<{ contacts: HelpContact[]; simulated: boolean; web_calling?: boolean }>("/v2/help/contacts"),
    apiGet<{ relays: Relay[] }>("/v2/help/relays"),
    searchParams,
  ]);
  return (
    <div data-urgent>
      <PageHeader title={t.help.title} />
      <HelpClient initialContacts={data.contacts} simulated={data.simulated} autoStart={sp.start === "1"} webCalling={Boolean(data.web_calling)} relays={relays.relays} />
    </div>
  );
}
