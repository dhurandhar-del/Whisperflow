"use client";

import { useState } from "react";
import { Check } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { useT } from "@/components/i18n-provider";
import { Notice, Spinner, btn } from "@/components/ui";

export function AcceptInvite({ token }: { token: string }) {
  const t = useT();
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const [patientId, setPatientId] = useState<string | null>(null);

  async function accept() {
    setState("busy");
    setError(null);
    try {
      const r = await api<{ status: string; patient_id: string }>("/v2/family/invites/accept", { json: { token } });
      setPatientId(r.patient_id);
      setState("done");
    } catch (e) {
      setError(errorText(t, e instanceof ApiError ? e.code : null));
      setState("error");
    }
  }

  if (state === "done") {
    return (
      <div className="flex flex-col gap-4">
        <Notice kind="success">{t.invite.accepted}</Notice>
        {/* Full navigation so the app shell picks up the new family role. */}
        <a href={patientId ? `/people/${patientId}` : "/"} className={btn.primary}>
          {t.invite.openPerson}
        </a>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      {error ? <Notice kind="error">{error}</Notice> : null}
      <button type="button" onClick={accept} disabled={state === "busy"} className={btn.primary}>
        {state === "busy" ? (
          <Spinner label={t.invite.accepting} />
        ) : (
          <>
            <Check aria-hidden="true" className="size-6" />
            {t.invite.accept}
          </>
        )}
      </button>
    </div>
  );
}
