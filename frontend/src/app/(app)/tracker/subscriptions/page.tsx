import Link from "next/link";
import { Ban, Edit, PlusCircle, RefreshCw, Trash2 } from "lucide-react";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getSubscriptions } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { cancelSubscriptionAction, renewSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";

function money(value: string, language = "en") {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return new Intl.NumberFormat(language === "pt" ? "pt-PT" : "en", { style: "currency", currency: "EUR" }).format(number);
}

export default async function SubscriptionsPage() {
  const [payload, bootstrap] = await Promise.all([getSubscriptions(), getBootstrap()]);
  if (!payload) {
    redirect("/");
  }
  const translations = bootstrap?.translations;
  const language = bootstrap?.user.language || "en";
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{t("subscriptions", "Subscriptions")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("subscriptions_title", "Recurring transactions")}</h1>
          <p className="mt-2 text-sm text-slate-600">{t("subscriptions_description", "Track repeating income and costs.")}</p>
        </div>
        <Button asChild>
          <Link href="/tracker/create-subscriptions/">
            <PlusCircle className="h-4 w-4" />
            {t("add_subscription", "Add subscription")}
          </Link>
        </Button>
      </section>

      <section className="grid gap-4 md:grid-cols-4">
        {[
          [t("subscriptions_daily_rhythm", "Daily rhythm"), payload.summary.dailySpend],
          [t("subscriptions_weekly_rhythm", "Weekly rhythm"), payload.summary.weeklySpend],
          [t("subscriptions_monthly_spend", "Monthly spend"), payload.summary.monthlySpend],
          [t("subscriptions_annual_total", "Annual total"), payload.summary.totalAnnualSpend],
        ].map(([label, value]) => (
          <Card key={label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{label}</p>
            </CardHeader>
            <CardContent>
              <strong className="text-2xl font-semibold text-slate-950">{money(value, language)}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-slate-950">{t("subscriptions_active", "Active subscriptions")}</h2>
            <p className="text-sm text-slate-500">
              {payload.subscriptions.length} {t("subscriptions_active_count_suffix", "active recurring records")}
            </p>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {payload.subscriptions.length ? (
            <div className="divide-y divide-slate-100">
              {payload.subscriptions.map((subscription) => (
                <article key={subscription.id} className="grid gap-4 px-5 py-4 md:grid-cols-[1fr_auto]">
                  <div className="min-w-0">
                    <h3 className="text-base font-semibold text-slate-950">{subscription.name}</h3>
                    <p className="mt-1 text-sm text-slate-500">
                      {subscription.description || subscription.category} · {subscription.periodicity}
                    </p>
                    <p className="mt-2 text-xs text-slate-500">
                      {t("subscriptions_starts", "Starts")} {subscription.startDate}
                      {subscription.nextTransactionDate ? ` · ${t("subscriptions_next", "next")} ${subscription.nextTransactionDate}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 md:justify-end">
                    <strong className="mr-2 text-base font-semibold text-slate-950">{money(subscription.amount, language)}</strong>
                    <form action={renewSubscriptionAction}>
                      <input type="hidden" name="subscription_id" value={subscription.id} />
                      <Button size="icon" variant="secondary" aria-label={`${t("add_and_renew", "Renew")} ${subscription.name}`}>
                        <RefreshCw className="h-4 w-4" />
                      </Button>
                    </form>
                    <Button asChild size="icon" variant="secondary">
                      <Link href={`/tracker/edit-subscription/${subscription.id}/`} aria-label={`${t("edit", "Edit")} ${subscription.name}`}>
                        <Edit className="h-4 w-4" />
                      </Link>
                    </Button>
                    <form action={cancelSubscriptionAction}>
                      <input type="hidden" name="subscription_id" value={subscription.id} />
                      <Button size="icon" variant="secondary" aria-label={`${t("cancel_subscription", "Cancel subscription")} ${subscription.name}`}>
                        <Ban className="h-4 w-4" />
                      </Button>
                    </form>
                    <Button asChild size="icon" variant="danger">
                      <Link href={`/tracker/subscriptions/delete/${subscription.id}/`} aria-label={`${t("delete", "Delete")} ${subscription.name}`}>
                        <Trash2 className="h-4 w-4" />
                      </Link>
                    </Button>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="px-5 py-10 text-sm text-slate-500">{t("no_subscriptions_available", "No active subscriptions yet.")}</div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
