"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Clock, PhoneCall, PhoneMissed, PhoneOff } from "lucide-react";
import { api } from "@/lib/api";
import type { Relay } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { LOCALES } from "@/lib/format";
import { Chip, LiveRegion, Spinner } from "@/components/ui";

const ACTIVE = new Set(["queued", "calling", "answered"]);
const POLL_MS = 2500;
const POLL_FOR_MS = 4 * 60 * 1000;
const FINAL = new Set(["responded", "no_answer", "failed"]);
// One announcement per call per page, even when the pop-up and Home both show it.
const announced = new Set<string>();

/** Say how the call ended, aloud: server speech first, the browser's voice if that fails. */
async function announce(relayId: string, lang: string) {
  if (announced.has(relayId)) return;
  announced.add(relayId);
  let text = "";
  try {
    const a = await api<{ display_text: string; speech_url: string }>(`/v2/help/relays/${relayId}/announce`, { method: "POST" });
    text = a.display_text;
    const res = await fetch(a.speech_url, { credentials: "same-origin", cache: "no-store" });
    const blob = res.ok ? await res.blob() : null;
    if (!blob || blob.size === 0) throw new Error("no audio");
    const audio = new Audio(URL.createObjectURL(blob));
    await audio.play();
  } catch {
    try {
      if (text && "speechSynthesis" in window) {
        const u = new SpeechSynthesisUtterance(text);
        u.lang = lang;
        window.speechSynthesis.speak(u);
      }
    } catch {
      // The same words are on screen.
    }
  }
}

/**
 * A call MediMantra is making for the patient ("Call Ravi, I'm having a
 * diabetes issue"), from ringing to the contact's own answer: "Ravi is on
 * the way". Polls while the call is live; shows only what the call reported.
 */
export function RelayStatus({ initial, compact = false }: { initial: Relay; compact?: boolean }) {
  const t = useT();
  const lang = useLanguage();
  const r = t.v3.relay;
  const [relay, setRelay] = useState(initial);
  // Answered but silent for a while: they heard the message, no reply came.
  const [quiet, setQuiet] = useState(false);
  const name = relay.contact.name;
  const live = ACTIVE.has(relay.state);

  useEffect(() => {
    if (!live) return;
    const until = new Date(initial.created_at).getTime() + POLL_FOR_MS;
    const id = setInterval(async () => {
      if (Date.now() > until) return clearInterval(id);
      try {
        const res = await api<{ relay: Relay }>(`/v2/help/relays/${initial.id}`);
        setRelay(res.relay);
        // The call just finished while the patient watched: say the outcome aloud.
        if (FINAL.has(res.relay.state)) void announce(initial.id, LOCALES[lang]);
        setQuiet(res.relay.state === "answered" && Date.now() - new Date(res.relay.updated_at).getTime() > 90_000);
      } catch {
        // Keep the last known state; the next poll may succeed.
      }
    }, POLL_MS);
    return () => clearInterval(id);
  }, [live, initial.id, initial.created_at, lang]);

  const headline =
    relay.state === "responded" && relay.response_status
      ? r.status[relay.response_status](name)
      : relay.state === "answered"
        ? quiet
          ? r.heardNoReply(name)
          : r.answered(name)
        : relay.state === "no_answer"
          ? r.noAnswer(name)
          : relay.state === "failed"
            ? r.failed(name)
            : relay.state === "unknown"
              ? r.unknown(name)
              : r.calling(name);

  const tone =
    relay.state === "responded"
      ? relay.response_status === "cannot_come"
        ? "border-warning/40 bg-warning-soft text-warning"
        : "border-success/40 bg-success-soft text-success"
      : relay.state === "no_answer" || relay.state === "failed"
        ? "border-danger-line bg-danger-soft text-danger"
        : "border-line-strong bg-surface text-ink";
  const Icon =
    relay.state === "responded"
      ? relay.response_status === "cannot_come"
        ? PhoneOff
        : CheckCircle2
      : relay.state === "no_answer" || relay.state === "failed"
        ? PhoneMissed
        : relay.state === "answered"
          ? Clock
          : PhoneCall;

  return (
    <div className={`saved-in flex flex-col gap-2 rounded-2xl border-[1.5px] px-5 py-4 ${tone}`}>
      <LiveRegion message={headline} />
      <p className={`flex items-center gap-2.5 font-bold ${compact ? "text-lg" : "text-xl md:text-2xl"}`}>
        {live && relay.state !== "answered" ? (
          <Spinner label={headline} />
        ) : (
          <>
            <Icon aria-hidden="true" className="size-6 shrink-0" />
            {headline}
          </>
        )}
      </p>
      {relay.response_text ? (
        <p className="text-lg text-ink">
          <span className="font-bold">{r.said(name)}:</span> “{relay.response_text}”
        </p>
      ) : null}
      {!compact && relay.issue ? (
        <p className="text-base text-ink-muted">
          {r.message}: “{relay.issue}”
        </p>
      ) : null}
      {relay.simulated && relay.state === "responded" ? <Chip tone="amber" className="self-start">{r.simulated}</Chip> : null}
    </div>
  );
}
