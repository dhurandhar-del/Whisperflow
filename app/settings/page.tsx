import { getDisplay, getT, requireRole } from "@/lib/api-server";
import { SettingsClient } from "@/components/settings/settings-client";
import { PageHeader } from "@/components/ui";

export default async function SettingsPage() {
  const me = await requireRole("patient", "family", "clinician");
  const [t, display] = await Promise.all([getT(), getDisplay()]);
  return (
    <>
      <PageHeader title={t.settings.title} subtitle={me.account.email ? t.settings.account(me.account.email) : undefined} />
      <SettingsClient isPatient={me.role === "patient"} initial={display} />
    </>
  );
}
