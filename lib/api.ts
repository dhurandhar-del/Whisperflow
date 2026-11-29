/**
 * Browser fetch wrapper for the same-origin API (/v2/*, proxied to Python).
 *
 * - Cookies ride along automatically (the HTTP-only mm_sid session).
 * - Mutations the API makes idempotent get an Idempotency-Key. Pass the same
 *   key again to retry an action whose outcome is unknown (network failure):
 *   the API replays the stored result instead of writing twice.
 * - Errors become ApiError with the API's stable `code`; the UI maps codes to
 *   localized text with errorText() from lib/i18n.ts. A network failure is
 *   code "network" and means "not known to be saved".
 */

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    public retryable: boolean,
    public detail: Record<string, unknown> = {},
    public requestId: string | null = null,
  ) {
    super(code);
  }
}

// Endpoints that require an Idempotency-Key header.
const KEYED: RegExp[] = [
  /^\/v2\/prescriptions\/[^/]+\/publish$/,
  /^\/v2\/doses\/[^/]+\/events$/,
  /^\/v2\/notes$/,
  /^\/v2\/voice\/proposals\/[^/]+\/confirm$/,
  /^\/v2\/visits$/,
  /^\/v2\/help\/attempts$/,
];

export function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

type Options = {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  json?: unknown;
  form?: FormData;
  /** Idempotency key; generated automatically for keyed endpoints. */
  key?: string;
  signal?: AbortSignal;
};

export async function api<T>(path: string, opts: Options = {}): Promise<T> {
  const method = opts.method ?? (opts.json !== undefined || opts.form ? "POST" : "GET");
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  } else if (opts.form) {
    body = opts.form;
  }
  const bare = path.split("?")[0];
  if (opts.key || (method === "POST" && KEYED.some((r) => r.test(bare)))) {
    headers["Idempotency-Key"] = opts.key ?? newKey();
  }

  let res: Response;
  try {
    res = await fetch(path, { method, headers, body, credentials: "same-origin", cache: "no-store", signal: opts.signal });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "network", true);
  }

  if (res.status === 401 && typeof window !== "undefined" && !bare.startsWith("/v2/session")) {
    const next = window.location.pathname + window.location.search;
    hardNavigate(`/signin?next=${encodeURIComponent(next)}`);
  }

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const err = (data as { error?: { code?: string; retryable?: boolean; detail?: Record<string, unknown>; request_id?: string } })
      ?.error;
    throw new ApiError(
      res.status,
      err?.code ?? (res.status >= 500 ? "internal_error" : "unknown"),
      err?.retryable ?? res.status >= 500,
      err?.detail ?? {},
      err?.request_id ?? null,
    );
  }
  return data as T;
}

/** True when the outcome of the request is unknown and the same key may be retried. */
export function isUncertain(e: unknown): boolean {
  return e instanceof ApiError && (e.code === "network" || e.status >= 500);
}

/**
 * A full page load, used when the session changes (sign-in, sign-out,
 * onboarding, expiry): the server re-renders the app for the new role and
 * every in-memory draft from the previous session is dropped.
 */
export function hardNavigate(path: string) {
  window.location.assign(path);
}
