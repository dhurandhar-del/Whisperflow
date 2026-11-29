"use client";

import { useState } from "react";
import { LogOut } from "lucide-react";
import { api, hardNavigate } from "@/lib/api";
import { useT } from "@/components/i18n-provider";
import { btn } from "@/components/ui";

export function SignOutButton({ className = btn.secondary, labelClassName = "" }: { className?: string; labelClassName?: string }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      disabled={busy}
      className={className}
      onClick={async () => {
        setBusy(true);
        // Signing out locally must not depend on the request succeeding.
        await api("/v2/session", { method: "DELETE" }).catch(() => null);
        hardNavigate("/signin");
      }}
    >
      <LogOut aria-hidden="true" className="size-6" />
      <span className={labelClassName}>{t.nav.signOut}</span>
    </button>
  );
}
