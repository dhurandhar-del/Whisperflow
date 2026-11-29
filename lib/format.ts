import type { Language } from "@/lib/types";

/** BCP 47 locales for Intl formatting. Indian English uses en-IN. */
export const LOCALES: Record<Language, string> = { en: "en-IN", hi: "hi-IN", te: "te-IN" };

export const LANGUAGE_LABELS: Record<Language, string> = { en: "English", hi: "हिन्दी", te: "తెలుగు" };

/** "20:00" -> "8:00 pm" in the reader's language (wall-clock time, no zone shift). */
export function fmtClock(hhmm: string, lang: Language): string {
  const d = new Date(`1970-01-01T${hhmm.slice(0, 5)}:00Z`);
  if (Number.isNaN(d.getTime())) return hhmm;
  return new Intl.DateTimeFormat(LOCALES[lang], { hour: "numeric", minute: "2-digit", timeZone: "UTC" }).format(d);
}

/** "2026-11-29" -> "Sunday, 29 November" (a calendar date, no zone shift). */
export function fmtDate(isoDate: string, lang: Language, style: "long" | "short" | "weekday" | "day" | "dayShort" = "long"): string {
  const d = new Date(`${isoDate.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return isoDate;
  const opts: Intl.DateTimeFormatOptions =
    style === "long"
      ? { weekday: "long", day: "numeric", month: "long", year: "numeric" }
      : style === "short"
        ? { day: "numeric", month: "short" }
        : style === "day"
          ? { weekday: "long", day: "numeric", month: "long" }
          : style === "dayShort"
            ? { weekday: "short", day: "numeric", month: "short" }
            : { weekday: "short" };
  return new Intl.DateTimeFormat(LOCALES[lang], { ...opts, timeZone: "UTC" }).format(d);
}

/** An instant shown in a given time zone, e.g. a visit slot in the patient's zone. */
export function fmtDateTime(iso: string, lang: Language, timeZone: string): string {
  return new Intl.DateTimeFormat(LOCALES[lang], {
    weekday: "long",
    day: "numeric",
    month: "long",
    hour: "numeric",
    minute: "2-digit",
    timeZone,
  }).format(new Date(iso));
}

export function fmtTimeIn(iso: string, lang: Language, timeZone: string): string {
  return new Intl.DateTimeFormat(LOCALES[lang], { hour: "numeric", minute: "2-digit", timeZone }).format(new Date(iso));
}

/** The calendar date of an instant in a zone, as YYYY-MM-DD. */
export function dateIn(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone }).format(new Date(iso));
}

export function addDays(isoDate: string, n: number): string {
  const d = new Date(`${isoDate.slice(0, 10)}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
