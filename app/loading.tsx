import { cookies } from "next/headers";
import { getDictionary } from "@/lib/i18n";
import { LANG_COOKIE, asLanguage } from "@/lib/prefs";
import { Spinner } from "@/components/ui";

// Shown instantly while a screen loads. Language comes from the cookie, so
// this renders before any API call returns.
export default async function Loading() {
  const t = getDictionary(asLanguage((await cookies()).get(LANG_COOKIE)?.value) ?? "en");
  return (
    <div role="status" className="flex min-h-[40vh] items-center justify-center text-xl text-ink-muted">
      <Spinner label={t.common.loading} />
    </div>
  );
}
