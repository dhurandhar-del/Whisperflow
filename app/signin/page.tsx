import { redirect } from "next/navigation";
import { getMe, getT, homeFor } from "@/lib/api-server";
import { safeNext } from "@/lib/next-path";
import { SignInForm } from "@/components/auth/signin-form";
import { LanguagePicker } from "@/components/auth/language-picker";
import { LogoMark, Wordmark } from "@/components/brand";
import type { SearchParams } from "@/lib/page-types";

export default async function SignInPage({ searchParams }: { searchParams: SearchParams }) {
  const { next: rawNext } = await searchParams;
  const next = safeNext(rawNext);
  const me = await getMe();
  if (me) redirect(next ?? homeFor(me.role));
  const t = await getT();

  return (
    <div className="grid min-h-[calc(100dvh-6rem)] items-center gap-10 py-4 md:gap-12 lg:grid-cols-2">
      <div className="flex flex-col gap-5 md:gap-6">
        <LogoMark size={96} animated />
        <h1 className="text-5xl leading-[1.1] font-semibold md:text-[3.111rem]">
          <Wordmark />
        </h1>
        <p className="text-xl leading-normal md:text-2xl">{t.v3.signin.tagline}</p>
        <LanguagePicker />
      </div>
      <section className="glass mm-in rounded-3xl p-6 md:p-10" style={{ animationDelay: "0.08s" }}>
        <SignInForm next={next} invite={Boolean(next?.startsWith("/invite/"))} />
      </section>
    </div>
  );
}
