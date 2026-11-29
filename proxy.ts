import { NextResponse, type NextRequest } from "next/server";

/**
 * Optimistic sign-in routing (Next 16 "proxy", formerly middleware).
 *
 * This only checks that the API's session cookie is present. The API is the
 * authority: pages fetch /v2/me server-side and send a stale session back to
 * /signin themselves.
 */
const SESSION_COOKIE = "mm_sid";

export function proxy(request: NextRequest) {
  if (request.method !== "GET" && request.method !== "HEAD") return NextResponse.next();
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();

  const { pathname, search } = request.nextUrl;
  const url = new URL("/signin", request.url);
  if (pathname !== "/") url.searchParams.set("next", pathname + search);
  return NextResponse.redirect(url);
}

export const config = {
  // Everything except the sign-in and invitation pages, the proxied API and
  // identity emulator, and static assets.
  matcher: ["/((?!signin|invite|v2|dev-idp|_next/static|_next/image|favicon.ico|icon|robots.txt).*)"],
};
