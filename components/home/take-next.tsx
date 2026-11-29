"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Check, Undo2 } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtClock, fmtTimeIn } from "@/lib/format";
import type { Occurrence } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { LiveRegion, Notice, Spinner, btn } from "@/components/ui";

/**
 * "I took it" for the next dose, right on Home. Shows "Taken" only after
 * the API returns the committed occurrence, then offers Undo. The request
 * key is derived from the occurrence and revision, so a retried tap never
 * records twice.
 */
export function TakeNext({ occurrence, timeZone }: { occurrence: Occurrence; timeZone: string }) {
  const t = useT();
  const lang = useLanguage();
  const router = useRouter();
  const [occ, setOcc] = useState(occurrence);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const time = fmtClock(occ.local_time, lang);

  async function act(kind: "taken" | "undo") {
    setBusy(true);
    setMsg(null);
    try {
      const res = await api<{ occurrence: Occurrence }>(`/v2/doses/${occ.id}/events`, {
        json: { kind, expected_revision: occ.revision },
        key: `dose-${occ.id}-${kind}-${occ.revision}`,
      });
      setOcc(res.occurrence);
      setMsg({
        kind: "success",
        text: kind === "taken" ? t.today.savedTaken(occ.medicine_name, time) : t.today.undone(occ.medicine_name, time),
      });
      router.refresh();
    } catch (e) {
      setMsg({
        kind: "error",
        text: isUncertain(e) ? t.errors.unknownOutcome : errorText(t, e instanceof ApiError ? e.code : null),
      });
    } finally {
      setBusy(false);
    }
  }

  const taken = occ.state === "taken";
  return (
    <div className="flex flex-col gap-4">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      <div className="mt-2 flex flex-wrap gap-4">
        {taken ? (
          <button type="button" disabled={busy} onClick={() => act("undo")} className={btn.secondary}>
            {busy ? <Spinner label={t.common.saving} /> : (<><Undo2 aria-hidden="true" className="size-6" />{t.today.undo}</>)}
          </button>
        ) : occ.can_confirm ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => act("taken")}
            aria-label={t.today.takeLabel(occ.medicine_name, time)}
            className={btn.primary}
          >
            {busy ? <Spinner label={t.common.saving} /> : (<><Check aria-hidden="true" className="size-6" strokeWidth={3} />{t.v3.home.tookIt}</>)}
          </button>
        ) : null}
        <Link href="/today" className={btn.secondary}>
          {t.v3.home.seeToday}
        </Link>
      </div>
      {taken && occ.state_at ? (
        <p className="saved-in text-lg font-bold text-success">{t.v3.today.takenAt(fmtTimeIn(occ.state_at, lang, timeZone))}</p>
      ) : null}
      {msg?.kind === "error" ? <Notice kind="error">{msg.text}</Notice> : null}
    </div>
  );
}
