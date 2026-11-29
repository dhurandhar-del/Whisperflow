"use client";

import { useEffect, useRef, useState } from "react";
import { Mic, MicOff, PhoneCall, PhoneOff } from "lucide-react";
import { api, ApiError, newKey } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { useT } from "@/components/i18n-provider";
import { LiveRegion, Notice, Spinner, btn } from "@/components/ui";

type ConnectionData = { Meeting: Record<string, unknown>; Attendee: Record<string, unknown> };
type StartResponse =
  | { provider: "connect"; call: { contact_id: string; connection_data: ConnectionData }; recipient: { name: string } }
  | { provider: "twilio"; token: string; params: Record<string, string>; recipient: { name: string } };

/** A live call, whichever provider placed it. */
type Live = { hangUp: () => void; mute: (on: boolean) => void };
type Phase = "idle" | "starting" | "connecting" | "live" | "ended" | "error";

/** The parts of the Chime meeting session this component uses. */
type Session = {
  audioVideo: {
    listAudioInputDevices: () => Promise<{ deviceId: string }[]>;
    startAudioInput: (device: string) => Promise<unknown>;
    bindAudioElement: (el: HTMLAudioElement) => Promise<void>;
    addObserver: (o: { audioVideoDidStart?: () => void; audioVideoDidStop?: () => void }) => void;
    start: () => void;
    stop: () => void;
    realtimeMuteLocalAudio: () => boolean;
    realtimeUnmuteLocalAudio: () => boolean;
    stopAudioInput: () => Promise<void>;
  };
};

const fmt = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

/**
 * Call a help contact from this browser, with no phone. With Twilio the
 * browser dials through the Voice SDK and our webhook connects it to the
 * contact's phone; with Amazon Connect the page joins the call's audio
 * through the Chime SDK. Either SDK loads only when a call starts, and the
 * server always picks the number from the patient's saved contacts.
 */
export function WebCall({ contactId, name, className = "" }: { contactId: string; name: string; className?: string }) {
  const t = useT();
  const h = t.v3.help;
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const session = useRef<Session | null>(null);
  const live = useRef<Live | null>(null);
  const callId = useRef<string | null>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const key = useRef(newKey());

  useEffect(() => {
    if (phase !== "live") return;
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [phase]);

  // Leaving the page ends the call.
  useEffect(
    () => () => {
      live.current?.hangUp();
      session.current?.audioVideo.stop();
      if (callId.current) void api(`/v2/help/web-calls/${callId.current}/end`, { method: "POST" }).catch(() => null);
    },
    [],
  );

  async function start() {
    setPhase("starting");
    setError(null);
    setSeconds(0);
    try {
      // Ask for the microphone first, inside the tap, so a refusal is clear.
      const probe = await navigator.mediaDevices.getUserMedia({ audio: true }).catch(() => null);
      if (!probe) {
        setPhase("error");
        setError(t.voice.micDenied);
        return;
      }
      probe.getTracks().forEach((tr) => tr.stop());
      const res = await api<StartResponse>("/v2/help/web-calls", { json: { contact_id: contactId }, key: key.current });
      setPhase("connecting");
      if (res.provider === "twilio") {
        // Twilio: the browser dials; our webhook decides the number.
        const { Device } = await import("@twilio/voice-sdk");
        const device = new Device(res.token, { closeProtection: true });
        const call = await device.connect({ params: res.params });
        const done = () => {
          device.destroy();
          live.current = null;
          key.current = newKey();
        };
        live.current = { hangUp: () => call.disconnect(), mute: (on) => call.mute(on) };
        call.on("accept", () => setPhase("live"));
        call.on("disconnect", () => {
          setPhase("ended");
          done();
        });
        call.on("cancel", () => {
          setPhase("ended");
          done();
        });
        call.on("error", () => {
          setPhase("error");
          setError(t.v3.errors.web_call_unavailable);
          done();
        });
        return;
      }
      callId.current = res.call.contact_id;
      const chime = await import("amazon-chime-sdk-js");
      const logger = new chime.ConsoleLogger("medimantra-call", chime.LogLevel.WARN);
      const config = new chime.MeetingSessionConfiguration(
        { Meeting: res.call.connection_data.Meeting },
        { Attendee: res.call.connection_data.Attendee },
      );
      const s = new chime.DefaultMeetingSession(config, logger, new chime.DefaultDeviceController(logger)) as unknown as Session;
      session.current = s;
      const inputs = await s.audioVideo.listAudioInputDevices();
      if (inputs[0]) await s.audioVideo.startAudioInput(inputs[0].deviceId);
      if (audio.current) await s.audioVideo.bindAudioElement(audio.current);
      s.audioVideo.addObserver({
        audioVideoDidStart: () => setPhase("live"),
        audioVideoDidStop: () => {
          setPhase((p) => (p === "error" ? p : "ended"));
          callId.current = null;
          key.current = newKey();
        },
      });
      s.audioVideo.start();
    } catch (e) {
      setPhase("error");
      setError(errorText(t, e instanceof ApiError ? e.code : null));
      key.current = newKey();
    }
  }

  async function hangUp() {
    if (live.current) {
      live.current.hangUp();
      live.current = null;
      setPhase("ended");
      key.current = newKey();
      return;
    }
    const id = callId.current;
    session.current?.audioVideo.stop();
    await session.current?.audioVideo.stopAudioInput().catch(() => null);
    session.current = null;
    setPhase("ended");
    if (id) await api(`/v2/help/web-calls/${id}/end`, { method: "POST" }).catch(() => null);
    callId.current = null;
    key.current = newKey();
  }

  function toggleMute() {
    if (live.current) {
      live.current.mute(!muted);
      setMuted(!muted);
      return;
    }
    const s = session.current;
    if (!s) return;
    if (muted) s.audioVideo.realtimeUnmuteLocalAudio();
    else s.audioVideo.realtimeMuteLocalAudio();
    setMuted(!muted);
  }

  const inCall = phase === "connecting" || phase === "live";
  const status =
    phase === "starting" || phase === "connecting" ? h.webConnecting(name) : phase === "live" ? h.webOnCall(name, fmt(seconds)) : phase === "ended" ? h.webEnded : null;

  return (
    <div className={`flex w-full max-w-xl flex-col items-center gap-3 ${className}`}>
      <audio ref={audio} className="hidden" />
      <LiveRegion message={status} />
      {inCall || phase === "starting" ? (
        <div className="flex w-full flex-col items-center gap-4 rounded-3xl border-[1.5px] border-success/30 bg-success-soft px-6 py-5">
          <p role="status" className="text-xl font-bold text-success md:text-2xl">
            {phase === "live" ? status : <Spinner label={status ?? ""} />}
          </p>
          <div className="flex flex-wrap justify-center gap-3">
            <button type="button" onClick={toggleMute} disabled={phase !== "live"} aria-pressed={muted} className={btn.secondary}>
              {muted ? <MicOff aria-hidden="true" className="size-6" /> : <Mic aria-hidden="true" className="size-6" />}
              {muted ? h.webUnmute : h.webMute}
            </button>
            <button type="button" onClick={hangUp} className={btn.help}>
              <PhoneOff aria-hidden="true" className="size-6" />
              {h.webHangUp}
            </button>
          </div>
        </div>
      ) : (
        <>
          <button type="button" onClick={start} className={`${btn.primary} w-full`}>
            <PhoneCall aria-hidden="true" className="size-6" />
            {h.webCall(name)}
          </button>
          <p className="text-base text-ink-muted">{phase === "ended" ? h.webEnded : h.webHint}</p>
        </>
      )}
      {error ? <Notice kind="error">{error}</Notice> : null}
    </div>
  );
}
