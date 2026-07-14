import Link from "next/link";
import { redirect } from "next/navigation";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Calendar,
  FileText,
  Landmark,
  PlusCircle,
  QrCode,
  Scale,
  Settings,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getCompanyOverview } from "@/lib/django/bootstrap";
import { money, shortDate } from "@/lib/xpense-format";

type CompanyPageProps = {
  searchParams: Promise<{ year?: string; month?: string }>;
};

function amountClass(value: string) {
  return Number(value) < 0 ? "text-rose-700" : "text-slate-950";
}

export default async function CompanyPage({ searchParams }: CompanyPageProps) {
  const filters = await searchParams;
  const payload = await getCompanyOverview(filters);
  if (!payload) {
    redirect("/");
  }
  if (payload.needsSetup || !payload.profile) {
    redirect("/tracker/company/setup/");
  }

  const period = payload.period;
  const alerts = payload.alerts;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Company workspace</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.profile.displayName}</h1>
          <p className="mt-2 text-sm text-slate-600">
            NIPC {payload.profile.nipc || "not set"} · {period?.label}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild>
            <Link href="/tracker/company/records/add/">
              <PlusCircle className="h-4 w-4" />
              New record
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/records/scan/">
              <QrCode className="h-4 w-4" />
              Scan invoice
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/settings/taxes/">
              <Settings className="h-4 w-4" />
              Settings
            </Link>
          </Button>
        </div>
      </section>

      {alerts && (alerts.missingDocumentsCount || alerts.criticalObligations.length || alerts.toReconcileCount) ? (
        <section className="grid gap-3 lg:grid-cols-3">
          {alerts.missingDocumentsCount ? (
            <Link href="/tracker/company/documents/add/" className="rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950 hover:bg-amber-100">
              <div className="flex items-start gap-3">
                <FileText className="mt-0.5 h-5 w-5" />
                <div>
                  <strong>{alerts.missingDocumentsCount} records need documents</strong>
                  <p className="mt-1 text-amber-800">Upload or scan invoices for pending expenses.</p>
                </div>
              </div>
            </Link>
          ) : null}
          {alerts.toReconcileCount ? (
            <Link href="/tracker/company/bank-reconciliation/" className="rounded-md border border-sky-200 bg-sky-50 p-4 text-sm text-sky-950 hover:bg-sky-100">
              <div className="flex items-start gap-3">
                <Scale className="mt-0.5 h-5 w-5" />
                <div>
                  <strong>{alerts.toReconcileCount} bank movements to match</strong>
                  <p className="mt-1 text-sky-800">Reconcile imported bank lines with records.</p>
                </div>
              </div>
            </Link>
          ) : null}
          {alerts.criticalObligations[0] ? (
            <Link href={alerts.criticalObligations[0].url} className="rounded-md border border-rose-200 bg-rose-50 p-4 text-sm text-rose-950 hover:bg-rose-100">
              <div className="flex items-start gap-3">
                <AlertTriangle className="mt-0.5 h-5 w-5" />
                <div>
                  <strong>{alerts.criticalObligations[0].title}</strong>
                  <p className="mt-1 text-rose-800">
                    {alerts.criticalObligations[0].typeLabel} · due {shortDate(alerts.criticalObligations[0].dueDate)}
                  </p>
                </div>
              </div>
            </Link>
          ) : null}
        </section>
      ) : null}

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 md:flex-row md:items-end md:justify-between">
          <form action="/tracker/company/" className="grid gap-3 sm:grid-cols-[120px_120px_auto]">
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">Year</span>
              <Input name="year" type="number" min="2020" max="2100" defaultValue={period?.year} />
            </label>
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">Month</span>
              <Input name="month" type="number" min="1" max="12" defaultValue={period?.month} />
            </label>
            <Button className="sm:self-end">
              <Calendar className="h-4 w-4" />
              Update
            </Button>
          </form>
          {period ? (
            <Button asChild variant="secondary">
              <Link href={`/tracker/company/export/${period.year}/${period.month}/`}>Export month</Link>
            </Button>
          ) : null}
        </CardContent>
      </Card>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {(payload.stats || []).map((stat) => (
          <Card key={stat.label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{stat.label}</p>
            </CardHeader>
            <CardContent>
              <strong className={`text-2xl font-semibold ${amountClass(stat.value)}`}>{stat.value}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-6">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-slate-950">Cashflow forecast</h2>
                <p className="text-sm text-slate-500">Projected bank position from open records and obligations.</p>
              </div>
            </CardHeader>
            <CardContent className="grid gap-3 sm:grid-cols-3">
              {(payload.cashflowProjection || []).map((item) => (
                <div key={item.days} className="rounded-md border border-slate-200 bg-white px-3 py-3">
                  <p className="text-sm text-slate-500">{item.days} days</p>
                  <strong className={`mt-1 block text-xl font-semibold ${amountClass(item.amount)}`}>{money(item.amount)}</strong>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-slate-950">Latest records</h2>
                <p className="text-sm text-slate-500">Recent financial movements.</p>
              </div>
              <Button asChild variant="secondary" size="sm">
                <Link href="/tracker/company/records/">All records</Link>
              </Button>
            </CardHeader>
            <CardContent className="divide-y divide-slate-100 p-0">
              {payload.recentRecords?.length ? (
                payload.recentRecords.map((record) => {
                  const isIncome = record.recordType === "income";
                  return (
                    <Link key={record.id} href={record.url} className="grid gap-3 px-5 py-4 hover:bg-slate-50 sm:grid-cols-[auto_1fr_auto]">
                      <span className={`flex h-9 w-9 items-center justify-center rounded-md ${isIncome ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>
                        {isIncome ? <ArrowUpRight className="h-4 w-4" /> : <ArrowDownRight className="h-4 w-4" />}
                      </span>
                      <span className="min-w-0">
                        <strong className="block truncate text-sm text-slate-950">{record.description}</strong>
                        <span className="mt-1 block truncate text-xs text-slate-500">
                          {record.recordTypeLabel} · {record.category} · {shortDate(record.issueDate)}
                          {record.counterparty ? ` · ${record.counterparty}` : ""}
                        </span>
                      </span>
                      <strong className={isIncome ? "text-emerald-700" : "text-slate-950"}>{money(record.totalAmount)}</strong>
                    </Link>
                  );
                })
              ) : (
                <div className="px-5 py-10 text-sm text-slate-500">No records yet.</div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">Daily actions</h2>
            </CardHeader>
            <CardContent className="grid gap-2">
              {[
                ["/tracker/company/records/scan/", "Scan invoice"],
                ["/tracker/company/documents/add/", "Upload document"],
                ["/tracker/company/bank-reconciliation/", "Reconcile bank"],
                ["/tracker/company/calculators/fiscal/", "Tax calculators"],
                ["/tracker/company/scheduled/", `${alerts?.scheduledRecordsCount || 0} scheduled`],
                ["/tracker/company/activities/", `${alerts?.activityLateCount || 0} late tasks`],
              ].map(([href, label]) => (
                <Button key={href} asChild variant="secondary" className="justify-start">
                  <Link href={href}>{label}</Link>
                </Button>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Landmark className="h-5 w-5 text-slate-500" />
                <h2 className="text-lg font-semibold text-slate-950">Fiscal snapshot</h2>
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              {payload.fiscalPeriodSummary?.obligations.length ? (
                payload.fiscalPeriodSummary.obligations.slice(0, 4).map((item) => (
                  <Link key={item.key} href="/tracker/company/calculators/fiscal/" className="block rounded-md border border-slate-200 px-3 py-2 hover:bg-slate-50">
                    <span className="flex items-center justify-between gap-3">
                      <strong className="truncate text-sm text-slate-950">{item.label}</strong>
                      <span className="text-sm font-semibold">{money(item.amount)}</span>
                    </span>
                    <span className="mt-1 block truncate text-xs text-slate-500">{item.entity}</span>
                  </Link>
                ))
              ) : (
                <p className="text-sm text-slate-500">No fiscal calculations yet.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">Bank accounts</h2>
            </CardHeader>
            <CardContent className="space-y-2">
              {payload.bankAccounts?.length ? (
                payload.bankAccounts.map((account) => (
                  <Link key={account.id} href={account.url} className="block rounded-md border border-slate-200 px-3 py-2 hover:bg-slate-50">
                    <span className="flex items-center justify-between gap-3">
                      <strong className="truncate text-sm text-slate-950">{account.label}</strong>
                      <span className="text-sm font-semibold">{money(account.currentBalance)}</span>
                    </span>
                    <span className="mt-1 block truncate text-xs text-slate-500">{account.bankName || account.iban || "Bank account"}</span>
                  </Link>
                ))
              ) : (
                <p className="text-sm text-slate-500">No bank accounts yet.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">Documents</h2>
            </CardHeader>
            <CardContent className="space-y-2">
              {payload.recentDocuments?.length ? (
                payload.recentDocuments.slice(0, 5).map((document) => (
                  <Link key={document.id} href={document.url} className="block rounded-md border border-slate-200 px-3 py-2 hover:bg-slate-50">
                    <strong className="block truncate text-sm text-slate-950">{document.title}</strong>
                    <span className="mt-1 block truncate text-xs text-slate-500">
                      {document.documentTypeLabel} · {document.accountingStatusLabel}
                    </span>
                  </Link>
                ))
              ) : (
                <p className="text-sm text-slate-500">No documents yet.</p>
              )}
            </CardContent>
          </Card>
        </div>
      </section>
    </div>
  );
}
