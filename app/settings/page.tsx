import { apiGet, getDisplay, getT, requireRole } from "@/lib/api-server";
import type { HelpContact } from "@/lib/types";
import { SettingsClient } from "@/components/settings/settings-client";
import { PageHeader } from "@/components/ui";

export default async function SettingsPage() {
  const me = await requireRole("patient", "family", "clinician");
  const isPatient = me.role === "patient";
  const [t, display, help] = await Promise.all([
    getT(),
    getDisplay(),
    isPatient ? apiGet<{ contacts: HelpContact[] }>("/v2/help/contacts") : null,
  ]);
  const contact = help?.contacts.find((c) => c.auto_contact) ?? help?.contacts[0] ?? null;
  return (
    <>
      <PageHeader title={t.settings.title} subtitle={me.account.email ? t.settings.account(me.account.email) : undefined} />
      <SettingsClient
        isPatient={isPatient}
        helpContact={contact}
        initial={{
          ...display,
          voiceSpeed: me.profile?.voice_speed ?? "slow",
          reminders: me.profile?.reminders_enabled ?? true,
        }}
      />
    </>
  );
}
