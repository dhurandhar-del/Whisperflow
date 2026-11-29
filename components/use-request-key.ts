"use client";

import { useRef } from "react";
import { newKey } from "@/lib/api";

/**
 * One idempotency key per user action. Keep it while the outcome is unknown
 * (so a retry cannot write twice); reset it once the API answered.
 */
export function useRequestKey() {
  const ref = useRef<string | null>(null);
  return {
    get: () => (ref.current ??= newKey()),
    reset: () => {
      ref.current = null;
    },
  };
}
