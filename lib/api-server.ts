import "server-only";

import { cache } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { Language, Me, Role, TextSize } from "@/lib/types";
import { getDictionary } from "@/lib/i18n";
import { LANG_COOKIE, MOTION_COOKIE, TEXT_COOKIE, asLanguage, asTextSize } from "@/lib/prefs";

/**
 * Server-side reads of the API, forwarding the browser's session cookie.
 * Server components use these for the first render; client components then
 * talk to /v2/* through the same-origin rewrite (lib/api.ts).
 */
export const API_ORIGIN = (process.env.API_ORIGIN ?? "http://localhost:8000").replace(/\/$/, "");
const SESSION_COOKIE = "mm_sid";

export class ServerApiError extends Error {
  constructor(
    public status: number,
    public code: string,
  ) {
    super(code);
  }
}

async function sessionHeader(): Promise<string | null> {
  const sid = (await cookies()).get(SESSION_COOKIE)?.value;
  return sid ? `${SESSION_COOKIE}=${sid}` : null;
}

async function rawGet(path: string): Promise<Response | null> {
  const cookie = await sessionHeader();
  if (!cookie) return null;
  return fetch(`${API_ORIGIN}${path}`, { headers: { cookie, accept: "application/json" }, cache: "no-store" });
}

/** GET a JSON resource. A missing or expired session goes to /signin. */
export async function apiGet<T>(path: string): Promise<T> {
  const res = await rawGet(path);
  if (!res || res.status === 401) redirect("/signin");
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { error?: { code?: string } } | null;
    throw new ServerApiError(res.status, body?.error?.code ?? "internal_error");
  }
  return (await res.json()) as T;
}

/** Like apiGet but returns null for 403/404 (record not visible to this account). */
export async function apiGetOrNull<T>(path: string): Promise<T | null> {
  try {
    return await apiGet<T>(path);
  } catch (e) {
    if (e instanceof ServerApiError && (e.status === 404 || e.status === 403)) return null;
    throw e;
  }
}

/** The signed-in account, or null. Deduplicated per request. */
export const getMe = cache(async (): Promise<Me | null> => {
  try {
    const res = await rawGet("/v2/me");
    if (!res || !res.ok) return null;
    return (await res.json()) as Me;
  } catch {
    return null;
  }
});

/** Send the account to the screen that fits its role unless it has one of `roles`. */
export async function requireRole(...roles: Role[]): Promise<Me> {
  const me = await getMe();
  if (!me) redirect("/signin");
  if (!roles.includes(me.role)) redirect(homeFor(me.role));
  return me;
}

export function homeFor(role: Role): string {
  return role === "new" ? "/onboarding" : role === "clinician" ? "/clinician" : "/";
}

export type Display = {
  lang: Language;
  textSize: TextSize;
  reducedMotion: boolean;
  simplified: boolean;
};

/** Display preferences: the patient profile when there is one, else cookies. */
export const getDisplay = cache(async (): Promise<Display> => {
  const [me, jar] = await Promise.all([getMe(), cookies()]);
  const p = me?.profile;
  return {
    lang: p?.locale ?? asLanguage(jar.get(LANG_COOKIE)?.value) ?? "en",
    textSize: p?.text_size ?? asTextSize(jar.get(TEXT_COOKIE)?.value) ?? "normal",
    reducedMotion: p?.reduced_motion ?? jar.get(MOTION_COOKIE)?.value === "true",
    simplified: p?.simplified ?? false,
  };
});

export async function getT() {
  return getDictionary((await getDisplay()).lang);
}
