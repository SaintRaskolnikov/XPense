import Link from "next/link";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getSubscription } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { deleteSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";

type DeleteSubscriptionPageProps = {
  params: Promise<{ subscriptionId: string }>;
};

export default async function DeleteSubscriptionPage({ params }: DeleteSubscriptionPageProps) {
  const { subscriptionId } = await params;
  const [payload, bootstrap] = await Promise.all([getSubscription(subscriptionId), getBootstrap()]);
  if (!payload) {
    redirect("/");
  }
  const translations = bootstrap?.translations;

  return (
    <Card>
      <CardHeader>
        <h1 className="text-xl font-semibold text-slate-950">{translate(translations, "delete_subscription", "Delete subscription")}</h1>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-slate-600">
          {translate(translations, "delete_subscription_prompt", "Delete")} <strong>{payload.subscription.name}</strong>? {translate(translations, "delete_subscription_keeps_transactions", "This keeps existing transactions untouched.")}
        </p>
        <form action={deleteSubscriptionAction} className="flex flex-wrap gap-2">
          <input type="hidden" name="subscription_id" value={payload.subscription.id} />
          <Button variant="danger">{translate(translations, "delete", "Delete")}</Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/subscriptions/">{translate(translations, "cancel", "Cancel")}</Link>
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
