"use client";

import { useTransition } from "react";
import { useRouter } from "next/navigation";
import { RefreshCw } from "lucide-react";
import { useT } from "@/components/i18n-provider";
import { btn } from "@/components/ui";

export function RefreshButton() {
  const t = useT();
  const router = useRouter();
  const [pending, start] = useTransition();
  return (
    <button type="button" className={btn.secondary} disabled={pending} onClick={() => start(() => router.refresh())}>
      <RefreshCw aria-hidden="true" className={`size-5 ${pending ? "spin" : ""}`} />
      {t.common.refresh}
    </button>
  );
}
