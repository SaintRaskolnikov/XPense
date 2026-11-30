import Link from "next/link";
import {
  ArrowDownRight,
  ArrowUpRight,
  Pencil,
  ReceiptText,
  Target,
  Trash2,
  XCircle,
} from "lucide-react";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { getBalanceData, getBootstrap, getPersonalDashboard } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { cancelSubscriptionAction, renewSubscriptionAction } from "@/app/(app)/tracker/subscription-actions";
import type { BalanceDataRow } from "@/types/xpense";
import { ExportTransactionsPanel } from "./export-transactions-panel";
import { PaginationControls } from "@/components/pagination-controls";

function money(value: string, language = "en") {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return new Intl.NumberFormat(language === "pt" ? "pt-PT" : "en", { style: "currency", currency: "EUR" }).format(number);
}

function parseAmount(value: string) {
  const parsed = Number(String(value || "0").replace(",", ".").replace(/[^\d.-]/g, ""));
  return Number.isFinite(parsed) ? parsed : 0;
}

function sparklinePath(rows: BalanceDataRow[], width: number, height: number, padding: number) {
  const values = rows.map((row) => parseAmount(row.balance));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const usableWidth = width - padding * 2;
  const usableHeight = height - padding * 2;
  const points = values.map((value, index) => {
    const x = padding + (rows.length <= 1 ? 0 : (index / (rows.length - 1)) * usableWidth);
    const y = padding + (1 - (value - min) / range) * usableHeight;
    return [x, y] as const;
  });
  const line = points.map(([x, y], index) => `${index === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const area = `${line} L ${(padding + usableWidth).toFixed(1)} ${(height - padding).toFixed(1)} L ${padding.toFixed(1)} ${(height - padding).toFixed(1)} Z`;
  return { line, area, min, max };
}

function BalanceTrendCard({
  rows,
  language,
  translations,
}: {
  rows: BalanceDataRow[];
  language: string;
  translations?: Record<string, string>;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  if (!rows.length) {
    return null;
  }
  const width = 720;
  const height = 220;
  const padding = 18;
  const { line, area, min, max } = sparklinePath(rows, width, height, padding);
  const first = rows[0];
  const last = rows[rows.length - 1];
  const delta = parseAmount(last.balance) - parseAmount(first.balance);

  return (
    <Card>
      <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{t("dashboard_trend", "Trend")}</p>
          <h2 className="text-lg font-semibold text-slate-950">{t("dashboard_balance_activity", "Balance activity")}</h2>
          <p className="text-sm text-slate-500">{t("dashboard_balance_activity_help", "Daily net balance over the last 30 days.")}</p>
        </div>
        <div className="rounded-md border border-slate-200 px-3 py-2 text-right">
          <span className="block text-xs font-medium text-slate-500">{t("dashboard_30_days", "30 days")}</span>
          <strong className={delta < 0 ? "text-rose-700" : "text-emerald-700"}>{money(String(delta), language)}</strong>
        </div>
      </CardHeader>
      <CardContent>
        <div className="overflow-hidden rounded-md border border-slate-200 bg-white">
          <svg
            viewBox={`0 0 ${width} ${height}`}
            role="img"
            aria-label={t("dashboard_balance_activity", "Balance activity")}
            className="h-56 w-full"
            preserveAspectRatio="none"
          >
            <defs>
              <linearGradient id="dashboard-balance-area" x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor="#10b981" stopOpacity="0.22" />
                <stop offset="100%" stopColor="#10b981" stopOpacity="0.02" />
              </linearGradient>
            </defs>
            <path d={area} fill="url(#dashboard-balance-area)" />
            <path d={line} fill="none" stroke="#059669" strokeLinecap="round" strokeLinejoin="round" strokeWidth="4" vectorEffect="non-scaling-stroke" />
            <line x1={padding} x2={width - padding} y1={height - padding} y2={height - padding} stroke="#e2e8f0" strokeWidth="1" vectorEffect="non-scaling-stroke" />
          </svg>
          <div className="grid grid-cols-3 gap-3 border-t border-slate-100 px-4 py-3 text-xs text-slate-500">
            <span>{first.date}</span>
            <span className="text-center">
              {money(String(min), language)} / {money(String(max), language)}
            </span>
            <span className="text-right">{last.date}</span>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function BalanceTrendFallback({ translations }: { translations?: Record<string, string> }) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  return (
    <Card>
      <CardHeader>
        <p className="text-sm font-medium text-emerald-700">{t("dashboard_trend", "Trend")}</p>
        <h2 className="text-lg font-semibold text-slate-950">{t("dashboard_balance_activity", "Balance activity")}</h2>
        <p className="text-sm text-slate-500">{t("dashboard_balance_activity_help", "Daily net balance over the last 30 days.")}</p>
      </CardHeader>
      <CardContent>
        <div className="h-56 animate-pulse rounded-md border border-slate-200 bg-slate-100" />
      </CardContent>
    </Card>
  );
}

async function BalanceTrendSection({
  result,
  language,
  translations,
}: {
  result: Promise<{ rows: BalanceDataRow[] | null } | { error: unknown }>;
  language: string;
  translations?: Record<string, string>;
}) {
  const trend = await result;
  if ("error" in trend) {
    throw trend.error;
  }
  if (!trend.rows) {
    redirect("/");
  }
  return <BalanceTrendCard rows={trend.rows} language={language} translations={translations} />;
}

type DashboardPageProps = {
  searchParams: Promise<{
    start?: string;
    end?: string;
    page?: string;
    page_size?: string;
  }>;
};

export default async function DashboardPage({ searchParams }: DashboardPageProps) {
  const filters = await searchParams;
  const balanceTrend = getBalanceData().then(
    (rows) => ({ rows }),
    (error: unknown) => ({ error }),
  );
  const [dashboard, bootstrap] = await Promise.all([
    getPersonalDashboard({
      start: filters.start,
      end: filters.end,
      page: filters.page,
      pageSize: filters.page_size,
    }),
    getBootstrap(),
  ]);
  if (!dashboard) {
    redirect("/");
  }
  const translations = bootstrap?.translations;
  const language = bootstrap?.user.language || "en";
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const selectedExportHref = `/tracker/export-transactions/selected/?${new URLSearchParams({
    start: dashboard.startDate,
    end: dashboard.endDate,
  }).toString()}`;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{t("personal_dashboard", "Personal dashboard")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("dashboard_title", "Your money, at a glance")}</h1>
          <p className="mt-2 text-sm text-slate-600">
            {dashboard.startDate} {t("to", "to")} {dashboard.endDate}
          </p>
        </div>
      </section>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 md:flex-row md:items-end md:justify-between">
          <form action="/tracker/dashboard/" className="grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
            <input type="hidden" name="page_size" value={dashboard.pagination.pageSize} />
            <div>
              <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="start">
                {t("start_date", "Start date")}
              </label>
              <Input id="start" name="start" type="date" defaultValue={dashboard.startDate} />
            </div>
            <div>
              <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="end">
                {t("end_date", "End date")}
              </label>
              <Input id="end" name="end" type="date" defaultValue={dashboard.endDate} />
            </div>
            <Button className="sm:self-end">{t("company_apply_filters", "Apply filters")}</Button>
          </form>
          <ExportTransactionsPanel startDate={dashboard.startDate} endDate={dashboard.endDate} translations={translations} />
        </CardContent>
      </Card>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          [t("dashboard_annual_income", "Year income"), money(dashboard.annualSummary.income, language)],
          [t("dashboard_annual_expenses", "Year expenses"), money(dashboard.annualSummary.expenses, language)],
          [t("dashboard_annual_net", "Year net"), money(dashboard.annualSummary.net, language)],
          [t("dashboard_annual_transactions", "Movements this year"), String(dashboard.annualSummary.transactionCount)],
        ].map(([label, value]) => (
          <Card key={label}>
            <CardHeader><p className="text-sm font-medium text-slate-500">{label} · {dashboard.annualSummary.year}</p></CardHeader>
            <CardContent><strong className="text-3xl font-semibold text-slate-950">{value}</strong></CardContent>
          </Card>
        ))}
      </section>

      <Suspense fallback={<BalanceTrendFallback translations={translations} />}>
        <BalanceTrendSection result={balanceTrend} language={language} translations={translations} />
      </Suspense>

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <h2 className="text-lg font-semibold text-slate-950">{t("dashboard_recent_activity", "Recent activity")}</h2>
              <p className="text-sm text-slate-500">{t("dashboard_recent_activity_help", "Recent personal and shared movements.")}</p>
            </div>
            <Button asChild variant="secondary" size="sm">
              <Link href={selectedExportHref}>{t("export", "Export")}</Link>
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
                        {money(transaction.signedAmount, language)}
                      </strong>
                      <div className="col-span-2 flex gap-1 md:col-span-1">
                        {transaction.editUrl ? (
                          <Link
                            href={transaction.editUrl}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-950"
                            aria-label={`${t("edit", "Edit")} ${transaction.description}`}
                          >
                            <Pencil className="h-4 w-4" />
                          </Link>
                        ) : null}
                        {transaction.deleteUrl ? (
                          <Link
                            href={transaction.deleteUrl}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-md text-rose-500 hover:bg-rose-50 hover:text-rose-700"
                            aria-label={`${t("delete", "Delete")} ${transaction.description}`}
                          >
                            <Trash2 className="h-4 w-4" />
                          </Link>
                        ) : null}
                      </div>
                    </article>
                  );
                })
              ) : (
                <div className="px-5 py-10 text-sm text-slate-500">{t("no_transactions", "No transactions in this period.")}</div>
              )}
            </div>
          </CardContent>
          <PaginationControls pagination={dashboard.pagination} basePath="/tracker/dashboard/" query={filters} translations={translations} />
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{t("dashboard_quick_paths", "Quick paths")}</h2>
            </CardHeader>
            <CardContent className="grid gap-2">
              <Button asChild variant="secondary" className="justify-start">
                <Link href="/tracker/subscriptions/">
                  <ReceiptText className="h-4 w-4" />
                  {t("subscriptions", "Subscriptions")}
                </Link>
              </Button>
              <Button asChild variant="secondary" className="justify-start">
                <Link href="/tracker/goals-progress/">
                  <Target className="h-4 w-4" />
                  {t("goals_button", "Goals")}
                </Link>
              </Button>
              <Button asChild variant="secondary" className="justify-start">
                <Link href="/tracker/integrated-position/">
                  <ReceiptText className="h-4 w-4" />
                  {t("integrated_position", "Integrated position")}
                </Link>
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{t("dashboard_renewals", "Renewals")}</h2>
            </CardHeader>
            <CardContent className="space-y-3">
              {dashboard.subscriptionWarnings.length ? (
                dashboard.subscriptionWarnings.map((subscription) => (
                  <div key={subscription.id} className="rounded-md border border-amber-200 bg-amber-50 px-3 py-3 text-sm text-amber-950">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <strong className="block">{subscription.name}</strong>
                        <span>{money(subscription.amount, language)}</span>
                        {subscription.nextDate ? (
                          <span className="block text-xs text-amber-800">{t("company_due", "Due")} {subscription.nextDate}</span>
                        ) : null}
                      </div>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <form action={renewSubscriptionAction}>
                        <input type="hidden" name="subscription_id" value={subscription.id} />
                        <Button size="sm">
                          <ReceiptText className="h-4 w-4" />
                          {t("dashboard_accept_this_month", "Accept this month")}
                        </Button>
                      </form>
                      <form action={cancelSubscriptionAction}>
                        <input type="hidden" name="subscription_id" value={subscription.id} />
                        <Button size="sm" variant="secondary">
                          <XCircle className="h-4 w-4" />
                          {t("cancel_subscription", "Cancel subscription")}
                        </Button>
                      </form>
                    </div>
                  </div>
                ))
              ) : (
                <p className="text-sm text-slate-500">{t("dashboard_no_renewals", "No renewals need attention.")}</p>
              )}
            </CardContent>
          </Card>
        </div>
      </section>
    </div>
  );
}
