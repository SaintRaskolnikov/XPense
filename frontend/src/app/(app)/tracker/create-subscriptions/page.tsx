import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getSubscriptions } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { createSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";
import { SubscriptionForm } from "@/app/(app)/tracker/subscription-form";

export default async function CreateSubscriptionPage() {
  const [payload, bootstrap] = await Promise.all([getSubscriptions(), getBootstrap()]);
  if (!payload) {
    redirect("/");
  }
  const translations = bootstrap?.translations;

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-emerald-700">{translate(translations, "subscriptions", "Subscriptions")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{translate(translations, "add_subscription", "Add subscription")}</h1>
      </header>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{translate(translations, "subscriptions_recurring_transaction", "Recurring transaction")}</h2>
        </CardHeader>
        <CardContent>
          <SubscriptionForm
            action={createSubscriptionAction}
            categoryChoices={payload.categoryChoices}
            periodicityChoices={payload.periodicityChoices}
            submitLabel={translate(translations, "create_subscription", "Create subscription")}
            translations={translations}
          />
        </CardContent>
      </Card>
    </div>
  );
}
