import { apiGet, getT, requireRole } from "@/lib/api-server";
import type { Today } from "@/lib/types";
import { TodayClient } from "@/components/today/today-client";

export default async function TodayPage() {
  await requireRole("patient");
  const [t, today] = await Promise.all([getT(), apiGet<Today>("/v2/today")]);
  return (
    <>
      <h1 className="sr-only">{t.today.title}</h1>
      <TodayClient initialToday={today} />
    </>
  );
}
