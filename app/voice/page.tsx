import { getT, requireRole } from "@/lib/api-server";
import { VoiceClient } from "@/components/voice/voice-client";

export default async function VoicePage() {
  await requireRole("patient");
  const t = await getT();
  return (
    <>
      {/* The design opens straight onto the microphone; the title stays for screen readers. */}
      <h1 className="sr-only">{t.voice.title}</h1>
      <VoiceClient />
    </>
  );
}
