import Link from "next/link";
import { ChevronLeft } from "lucide-react";
import { apiGetOrNull, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";
import { fmtDateTime } from "@/lib/format";
import type { Packet } from "@/lib/types";
import type { Params } from "@/lib/page-types";
import { PacketView } from "@/components/packet-view";
import { Notice, btn } from "@/components/ui";

export default async function PacketPage({ params }: { params: Params<"id"> }) {
  const { id } = await params;
  await requireRole("clinician");
  const [{ lang }, packet] = await Promise.all([getDisplay(), apiGetOrNull<Packet>(`/v2/visits/${encodeURIComponent(id)}/packet`)]);
  const t = getDictionary(lang);
  const tz = packet?.patient?.time_zone ?? "Asia/Kolkata";

  return (
    <div className="flex flex-col gap-6">
      <Link href="/clinician" className={`${btn.quiet} self-start -ml-3`}>
        <ChevronLeft aria-hidden="true" className="size-5" />
        {t.clinician.back}
      </Link>
      {packet ? (
        <>
          <header>
            <p className="text-base font-semibold text-ink-muted">{t.packet.patient}</p>
            <h1 className="text-3xl font-bold">{packet.patient?.display_name}</h1>
            <p className="mt-2 text-lg">
              <span className="font-semibold">{t.packet.visitTime}: </span>
              {fmtDateTime(packet.appointment.starts_at, lang, tz)} ({tz.replace(/_/g, " ")})
            </p>
            <p className="text-base text-ink-muted">{t.doctor.visitStatus[packet.appointment.status]}</p>
          </header>
          <PacketView records={packet.records} />
        </>
      ) : (
        <Notice kind="info">{t.clinician.unavailable}</Notice>
      )}
    </div>
  );
}
