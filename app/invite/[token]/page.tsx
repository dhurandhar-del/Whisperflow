import Link from "next/link";
import { getMe, getT } from "@/lib/api-server";
import type { Params } from "@/lib/page-types";
import { AcceptInvite } from "@/components/family/accept-invite";
import { Notice, PageHeader, btn } from "@/components/ui";

/**
 * Public route: the token survives sign-in through ?next=/invite/<token>.
 * Acceptance needs a signed-in account whose email the invite was sent to.
 */
export default async function InvitePage({ params }: { params: Params<"token"> }) {
  const { token } = await params;
  const [me, t] = await Promise.all([getMe(), getT()]);
  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title={t.invite.title} />
      {me ? (
        <AcceptInvite token={token} />
      ) : (
        <div className="flex flex-col gap-4">
          <Notice kind="info">{t.invite.signInFirst}</Notice>
          <Link href={`/signin?next=${encodeURIComponent(`/invite/${token}`)}`} className={btn.primary}>
            {t.invite.signIn}
          </Link>
        </div>
      )}
    </div>
  );
}
