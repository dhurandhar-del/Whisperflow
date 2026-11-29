import type { Language, TextSize } from "@/lib/types";
import { LANGUAGES } from "@/lib/types";

/**
 * Display preferences that are not health data. A patient's are stored in
 * their profile (PATCH /v2/me/preferences); these cookies mirror them so the
 * sign-in screen, family members and clinicians get the same choices.
 */
export const LANG_COOKIE = "mm_lang";
export const TEXT_COOKIE = "mm_text";
export const MOTION_COOKIE = "mm_motion";

export const TEXT_SIZES: TextSize[] = ["normal", "large", "xlarge"];

export function asLanguage(v: unknown): Language | null {
  return LANGUAGES.includes(v as Language) ? (v as Language) : null;
}

export function asTextSize(v: unknown): TextSize | null {
  return TEXT_SIZES.includes(v as TextSize) ? (v as TextSize) : null;
}

/** Client only: remember a display preference for a year. */
export function setPrefCookie(name: string, value: string) {
  document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=31536000; samesite=lax`;
}

/** Client only: apply display preferences to the page immediately. */
export function applyDisplay(prefs: { lang?: Language; textSize?: TextSize; reducedMotion?: boolean }) {
  const root = document.documentElement;
  if (prefs.lang) root.lang = prefs.lang;
  if (prefs.textSize) root.dataset.textSize = prefs.textSize;
  if (prefs.reducedMotion !== undefined) root.dataset.reducedMotion = String(prefs.reducedMotion);
}
