import Link from "next/link";
import {
  ArrowDownRight,
  ArrowUpRight,
  Building2,
  Download,
  Pencil,
  PlusCircle,
  ReceiptText,
  Target,
  Trash2,
  XCircle,
} from "lucide-react";
import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { getPersonalDashboard } from "@/lib/django/bootstrap";
import { cancelSubscriptionAction, renewSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";

function money(value: string) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return new Intl.NumberFormat("en", { style: "currency", currency: "EUR" }).format(number);
}

type DashboardPageProps = {
  searchParams: Promise<{
    start?: string;
    end?: string;
  }>;
};

export default async function DashboardPage({ searchParams }: DashboardPageProps) {
  const filters = await searchParams;
  const dashboard = await getPersonalDashboard({
    start: filters.start,
    end: filters.end,
  });
  if (!dashboard) {
    redirect("/");
  }

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Personal dashboard</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Your money, at a glance</h1>
          <p className="mt-2 text-sm text-slate-600">
            {dashboard.startDate} to {dashboard.endDate}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild>
            <Link href="/tracker/add-transaction/">
              <PlusCircle className="h-4 w-4" />
              Add transaction
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/">
              <Building2 className="h-4 w-4" />
              Company
            </Link>
          </Button>
        </div>
      </section>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 md:flex-row md:items-end md:justify-between">
          <form action="/tracker/dashboard/" className="grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
            <div>
              <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="start">
                Start date
              </label>
              <Input id="start" name="start" type="date" defaultValue={dashboard.startDate} />
            </div>
            <div>
              <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="end">
                End date
              </label>
              <Input id="end" name="end" type="date" defaultValue={dashboard.endDate} />
            </div>
            <Button className="sm:self-end">Apply</Button>
          </form>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="secondary" size="sm">
              <Link href="/tracker/export-transactions/current_month/">
                <Download className="h-4 w-4" />
                Month
              </Link>
            </Button>
            <Button asChild variant="secondary" size="sm">
              <Link href="/tracker/export-transactions/current_year/">
                <Download className="h-4 w-4" />
                Year
              </Link>
            </Button>
            <Button asChild variant="secondary" size="sm">
              <Link href="/tracker/export-transactions/selected/">
                <Download className="h-4 w-4" />
                Selected
              </Link>
            </Button>
          </div>
        </CardContent>
      </Card>

      <section className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">Current balance</p>
          </CardHeader>
          <CardContent>
            <strong className="text-3xl font-semibold text-slate-950">{money(dashboard.currentBalance)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">Visible transactions</p>
          </CardHeader>
          <CardContent>
            <strong className="text-3xl font-semibold text-slate-950">{dashboard.transactions.length}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">Subscription renewals</p>
          </CardHeader>
          <CardContent>
            <strong className="text-3xl font-semibold text-slate-950">
              {dashboard.subscriptionWarnings.length}
            </strong>
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <h2 className="text-lg font-semibold text-slate-950">Recent activity</h2>
              <p className="text-sm text-slate-500">Django-backed data with preserved edit and delete flows.</p>
            </div>
            <Button asChild variant="secondary" size="sm">
              <Link href="/tracker/export-transactions/selected/">Export</Link>
            </Button>
          </CardHeader>
          <CardContent className="p-0">
            <div className="divide-y divide-slate-100">
              {dashboard.transactions.length ? (
                dashboard.transactions.map((transaction) => {
                  const isIncome = transaction.transactionType === "add";
                  return (
                    <article
                      key={`${transaction.kind}-${transaction.id}`}
                      className="grid grid-cols-[auto_1fr] gap-3 px-5 py-4 md:grid-cols-[auto_1fr_auto_auto]"
                    >
                      <span
                        className={`mt-1 flex h-9 w-9 items-center justify-center rounded-md ${
                          isIncome ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
                        }`}
                      >
                        {isIncome ? <ArrowUpRight className="h-4 w-4" /> : <ArrowDownRight className="h-4 w-4" />}
                      </span>
                      <div className="min-w-0">
                        <h3 className="truncate text-sm font-semibold text-slate-950">{transaction.description}</h3>
                        <p className="mt-1 truncate text-xs text-slate-500">
                          {transaction.category} {transaction.teamName ? `· ${transaction.teamName}` : ""} ·{" "}
                          {transaction.date}
                        </p>
                      </div>
                      <strong className={isIncome ? "text-emerald-700" : "text-slate-950"}>
                        {money(transaction.signedAmount)}
                      </strong>
                      <div className="col-span-2 flex gap-1 md:col-span-1">
                        {transaction.editUrl ? (
                          <Link
                            href={transaction.editUrl}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-950"
                            aria-label={`Edit ${transaction.description}`}
                          >
                            <Pencil className="h-4 w-4" />
                          </Link>
                        ) : null}
                        {transaction.deleteUrl ? (
                          <Link
                            href={transaction.deleteUrl}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-md text-rose-500 hover:bg-rose-50 hover:text-rose-700"
                            aria-label={`Delete ${transaction.description}`}
                          >
                            <Trash2 className="h-4 w-4" />
                          </Link>
                        ) : null}
                      </div>
                    </article>
                  );
                })
              ) : (
                <div className="px-5 py-10 text-sm text-slate-500">No transactions in this period.</div>
              )}
            </div>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">Quick paths</h2>
            </CardHeader>
            <CardContent className="grid gap-2">
              <Button asChild variant="secondary" className="justify-start">
                <Link href="/tracker/subscriptions/">
                  <ReceiptText className="h-4 w-4" />
                  Subscriptions
                </Link>
              </Button>
              <Button asChild variant="secondary" className="justify-start">
                <Link href="/tracker/goals-progress/">
                  <Target className="h-4 w-4" />
                  Goals
                </Link>
              </Button>
              <Button asChild variant="secondary" className="justify-start">
                <Link href="/tracker/integrated-position/">
                  <ReceiptText className="h-4 w-4" />
                  Integrated position
                </Link>
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">Renewals</h2>
            </CardHeader>
            <CardContent className="space-y-3">
              {dashboard.subscriptionWarnings.length ? (
                dashboard.subscriptionWarnings.map((subscription) => (
                  <div key={subscription.id} className="rounded-md border border-amber-200 bg-amber-50 px-3 py-3 text-sm text-amber-950">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <strong className="block">{subscription.name}</strong>
                        <span>{money(subscription.amount)}</span>
                        {subscription.nextDate ? (
                          <span className="block text-xs text-amber-800">Due {subscription.nextDate}</span>
                        ) : null}
                      </div>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <form action={renewSubscriptionAction}>
                        <input type="hidden" name="subscription_id" value={subscription.id} />
                        <Button size="sm">
                          <ReceiptText className="h-4 w-4" />
                          Accept this month
                        </Button>
                      </form>
                      <form action={cancelSubscriptionAction}>
                        <input type="hidden" name="subscription_id" value={subscription.id} />
                        <Button size="sm" variant="secondary">
                          <XCircle className="h-4 w-4" />
                          Cancel
                        </Button>
                      </form>
                    </div>
                  </div>
                ))
              ) : (
                <p className="text-sm text-slate-500">No renewals need attention.</p>
              )}
            </CardContent>
          </Card>
        </div>
      </section>
    </div>
  );
}
