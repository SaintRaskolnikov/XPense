import Link from "next/link";
import { ArrowDownRight, ArrowUpRight, Building2, PlusCircle, ReceiptText, Target } from "lucide-react";
import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { getPersonalDashboard } from "@/lib/django/bootstrap";

function money(value: string) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return new Intl.NumberFormat("en", { style: "currency", currency: "EUR" }).format(number);
}

export default async function DashboardPage() {
  const dashboard = await getPersonalDashboard();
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
              <p className="text-sm text-slate-500">Migrated read view, Django-backed data.</p>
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
                      className="grid grid-cols-[auto_1fr_auto] gap-3 px-5 py-4"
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
                  <div key={subscription.id} className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
                    <strong className="block">{subscription.name}</strong>
                    <span>{money(subscription.amount)}</span>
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
