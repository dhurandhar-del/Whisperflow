import { apiGet, getT, requireRole } from "@/lib/api-server";
import type { Schedule } from "@/lib/types";
import { SetupClient } from "@/components/setup/setup-client";
import { PageHeader } from "@/components/ui";

export default async function SetupPage() {
  await requireRole("patient");
  const [t, schedule] = await Promise.all([getT(), apiGet<Schedule>("/v2/schedule")]);
  return (
    <>
      <PageHeader title={t.setup.title} subtitle={t.setup.subtitle} />
      <SetupClient initialSchedule={schedule} />
    </>
  );
}
