import Link from "next/link";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getSubscription } from "@/lib/django/bootstrap";
import { deleteSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";

type DeleteSubscriptionPageProps = {
  params: Promise<{ subscriptionId: string }>;
};

export default async function DeleteSubscriptionPage({ params }: DeleteSubscriptionPageProps) {
  const { subscriptionId } = await params;
  const payload = await getSubscription(subscriptionId);
  if (!payload) {
    redirect("/");
  }

  return (
    <Card>
      <CardHeader>
        <h1 className="text-xl font-semibold text-slate-950">Delete subscription</h1>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-slate-600">
          Delete <strong>{payload.subscription.name}</strong>? This keeps existing transactions untouched.
        </p>
        <form action={deleteSubscriptionAction} className="flex flex-wrap gap-2">
          <input type="hidden" name="subscription_id" value={payload.subscription.id} />
          <Button variant="danger">Delete</Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/subscriptions/">Cancel</Link>
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
