import { getT, requireRole } from "@/lib/api-server";
import { OnboardingForm } from "@/components/auth/onboarding-form";
import { PageHeader } from "@/components/ui";

export default async function OnboardingPage() {
  const me = await requireRole("new");
  const t = await getT();
  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title={t.onboarding.title} subtitle={t.onboarding.subtitle} />
      <OnboardingForm defaultName={me.account.display_name} email={me.account.email ?? ""} />
    </div>
  );
}
