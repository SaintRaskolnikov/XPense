import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getSubscription } from "@/lib/django/bootstrap";
import { updateSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";
import { SubscriptionForm } from "@/app/(app)/tracker/subscription-form";

type EditSubscriptionPageProps = {
  params: Promise<{ subscriptionId: string }>;
};

export default async function EditSubscriptionPage({ params }: EditSubscriptionPageProps) {
  const { subscriptionId } = await params;
  const payload = await getSubscription(subscriptionId);
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-emerald-700">Subscriptions</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Edit subscription</h1>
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
            submitLabel="Save subscription"
          />
        </CardContent>
      </Card>
    </div>
  );
}
