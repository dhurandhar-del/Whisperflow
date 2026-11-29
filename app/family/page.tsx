import Link from "next/link";
import { Settings } from "lucide-react";
import { apiGet, getT, requireRole } from "@/lib/api-server";
import type { Sharing } from "@/lib/types";
import { SharingClient } from "@/components/family/sharing-client";
import { PageHeader, btn } from "@/components/ui";

export default async function FamilyPage() {
  const me = await requireRole("patient");
  const [t, sharing] = await Promise.all([getT(), apiGet<Sharing>("/v2/family/sharing")]);
  return (
    <>
      <PageHeader title={t.family.title} subtitle={t.family.subtitle} />
      <SharingClient initial={sharing} timeZone={me.profile!.time_zone} />
      <Link href="/settings" className={`${btn.secondary} mt-8`}>
        <Settings aria-hidden="true" className="size-6" />
        {t.family.settingsLink}
      </Link>
    </>
  );
}
