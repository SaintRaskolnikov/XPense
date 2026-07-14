import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getSubscription } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { updateSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";
import { SubscriptionForm } from "@/app/(app)/tracker/subscription-form";

type EditSubscriptionPageProps = {
  params: Promise<{ subscriptionId: string }>;
};

export default async function EditSubscriptionPage({ params }: EditSubscriptionPageProps) {
  const { subscriptionId } = await params;
  const [payload, bootstrap] = await Promise.all([getSubscription(subscriptionId), getBootstrap()]);
  if (!payload) {
    redirect("/");
  }
  const translations = bootstrap?.translations;

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-emerald-700">{translate(translations, "subscriptions", "Subscriptions")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{translate(translations, "edit_subscription", "Edit subscription")}</h1>
      </header>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.subscription.name}</h2>
        </CardHeader>
        <CardContent>
          <SubscriptionForm
            action={updateSubscriptionAction}
            categoryChoices={payload.categoryChoices}
            periodicityChoices={payload.periodicityChoices}
            subscription={payload.subscription}
            submitLabel={translate(translations, "update_subscription", "Save subscription")}
            translations={translations}
          />
        </CardContent>
      </Card>
    </div>
  );
}
