/** Only same-site relative paths are allowed as a post-sign-in destination. */
export function safeNext(v: unknown): string | null {
  return typeof v === "string" && v.startsWith("/") && !v.startsWith("//") && !v.startsWith("/\\") ? v : null;
}
