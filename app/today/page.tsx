import { apiGet, getDisplay, getT, requireRole } from "@/lib/api-server";
import { addDays } from "@/lib/format";
import type { DoseHistory, Today } from "@/lib/types";
import { TodayClient } from "@/components/today/today-client";

export default async function TodayPage() {
  await requireRole("patient");
  const [t, display, today] = await Promise.all([getT(), getDisplay(), apiGet<Today>("/v2/today")]);
  const history = await apiGet<DoseHistory>(
    `/v2/doses?from=${addDays(today.local_date, -6)}&to=${today.local_date}`,
  );
  return (
    <>
      <h1 className="sr-only">{t.today.title}</h1>
      <TodayClient initialToday={today} initialHistory={history} simplified={display.simplified} />
    </>
  );
}
