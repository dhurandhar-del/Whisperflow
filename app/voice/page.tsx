import { getT, requireRole } from "@/lib/api-server";
import { VoiceClient } from "@/components/voice/voice-client";
import { PageHeader } from "@/components/ui";

export default async function VoicePage() {
  await requireRole("patient");
  const t = await getT();
  return (
    <>
      <PageHeader title={t.voice.title} subtitle={t.voice.subtitle} />
      <VoiceClient />
    </>
  );
}
