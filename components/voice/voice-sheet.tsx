"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { X } from "lucide-react";
import { useT } from "@/components/i18n-provider";
import { VoiceClient } from "@/components/voice/voice-client";

const VoiceContext = createContext<{ open: () => void } | null>(null);

/**
 * "Tap to speak" from any screen: a modal voice panel over the current
 * page, so the patient never loses their place. Listening starts at once;
 * a confirmed save refreshes the page underneath (Today, Notes, Vitals…).
 * The native <dialog> gives focus trapping and Escape to close. Closing
 * unmounts the conversation, which stops the microphone.
 */
export function VoiceProvider({ enabled, children }: { enabled: boolean; children: React.ReactNode }) {
  const t = useT();
  const router = useRouter();
  const pathname = usePathname();
  const ref = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [path, setPath] = useState(pathname);

  // A link inside the panel (Get help, Doctor…) navigated: close it.
  if (path !== pathname) {
    setPath(pathname);
    setOpen(false);
  }

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  return (
    <VoiceContext.Provider value={enabled ? { open: () => setOpen(true) } : null}>
      {children}
      {enabled ? (
        <dialog
          ref={ref}
          aria-label={t.voice.title}
          onClose={() => setOpen(false)}
          onClick={(e) => {
            // A click on the backdrop (outside the panel) closes it.
            if (e.target === e.currentTarget) setOpen(false);
          }}
          className="voice-sheet m-0 border border-line-strong bg-page shadow-[var(--shadow-nav)] mt-auto max-h-[92dvh] w-full max-w-none overflow-y-auto rounded-t-3xl rounded-b-none p-0 text-ink md:m-auto md:max-h-[88dvh] md:w-[min(720px,calc(100vw-2rem))] md:rounded-3xl"
        >
          <div className="relative px-4 pt-4 pb-8 md:px-8 md:pt-6">
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label={t.common.close}
              className="absolute top-3 right-3 z-10 inline-flex size-12 min-h-12 items-center justify-center rounded-full border-[1.5px] border-line bg-surface text-accent hover:bg-accent-soft"
            >
              <X aria-hidden="true" className="size-6" />
            </button>
            {open ? <VoiceClient autoListen compact onCommitted={() => { router.refresh(); setTimeout(() => router.refresh(), 4000); }} /> : null}
          </div>
        </dialog>
      ) : null}
    </VoiceContext.Provider>
  );
}

/**
 * Opens the voice panel. Falls back to the /voice page where there is no
 * panel (for example before the provider has mounted).
 */
export function VoiceTrigger({ className, children, label }: { className: string; children: React.ReactNode; label?: string }) {
  const voice = useContext(VoiceContext);
  if (!voice) {
    return (
      <Link href="/voice" className={className} aria-label={label}>
        {children}
      </Link>
    );
  }
  return (
    <button type="button" onClick={voice.open} aria-haspopup="dialog" aria-label={label} className={className}>
      {children}
    </button>
  );
}
