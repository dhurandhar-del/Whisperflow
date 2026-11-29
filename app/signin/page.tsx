import { redirect } from "next/navigation";
import { Pill } from "lucide-react";
import { getMe, getT, homeFor } from "@/lib/api-server";
import { safeNext } from "@/lib/next-path";
import { SignInForm } from "@/components/auth/signin-form";
import type { SearchParams } from "@/lib/page-types";

export default async function SignInPage({ searchParams }: { searchParams: SearchParams }) {
  const { next: rawNext } = await searchParams;
  const next = safeNext(rawNext);
  const me = await getMe();
  if (me) redirect(next ?? homeFor(me.role));
  const t = await getT();

  return (
    <div className="mx-auto flex max-w-md flex-col gap-6 py-6">
      <header className="flex flex-col items-center gap-3 text-center">
        <Pill aria-hidden="true" className="size-14 text-accent" />
        <h1 className="text-3xl font-bold">{t.appName}</h1>
        <p className="text-lg text-ink-muted">{t.signin.subtitle}</p>
      </header>
      <h2 className="text-2xl font-bold">{t.signin.title}</h2>
      <SignInForm next={next} invite={Boolean(next?.startsWith("/invite/"))} />
    </div>
  );
}
