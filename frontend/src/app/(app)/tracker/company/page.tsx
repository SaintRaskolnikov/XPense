import Link from "next/link";
import { randomUUID } from "crypto";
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
import { getBootstrap, getCompanyOverview } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { CompanyReimbursementForm } from "./company-reimbursement-form";
import { CompanySelector } from "./company-selector";
import { reimburseCompanyExpenseAction, correctCompanyReimbursementAction } from "./company-actions";

type CompanyPageProps = {
  searchParams: Promise<{ year?: string; month?: string }>;
};

function amountClass(value: string) {
  return Number(value) < 0 ? "text-rose-700" : "text-slate-950";
}

const structureResourceSlugs = new Set([
  "employees",
  "vehicles",
  "infrastructures",
  "bank-accounts",
  "counterparties",
  "expense-rules",
  "cost-centers",
  "members",
]);

export default async function CompanyPage({ searchParams }: CompanyPageProps) {
  const filters = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanyOverview(filters), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if (payload.needsSetup || !payload.profile) {
    redirect("/tracker/company/setup/");
  }

  const period = payload.period;
  const alerts = payload.alerts;
  const access = payload.profile.access;
  const translations = bootstrap.translations;
  const missingDocumentRecords = alerts?.missingDocumentRecords || [];
  const structureResources = (payload.resources || []).filter((resource) => structureResourceSlugs.has(resource.slug));

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_workspace", "Company workspace")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.profile.displayName}</h1>
          <p className="mt-2 text-sm text-slate-600">
            NIPC {payload.profile.nipc || translate(translations, "company_nipc_missing", "not set")} · {period?.label}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/create/">
              <PlusCircle className="h-4 w-4" />
              {translate(translations, "company_create_new", "Create company")}
            </Link>
          </Button>
          {payload.profile.access.canManageRecords ? <Button asChild>
            <Link href="/tracker/company/records/add/">
              <PlusCircle className="h-4 w-4" />
              {translate(translations, "company_new_record", "New record")}
            </Link>
          </Button> : null}
          {payload.profile.access.canManageRecords ? (
            <Button asChild variant="secondary">
              <Link href="/tracker/company/services/">
                {translate(translations, "company_services", "Services provided")}
              </Link>
            </Button>
          ) : null}
          {payload.profile.access.canManageRecords && payload.profile.access.canManageDocuments ? <Button asChild variant="secondary">
            <Link href="/tracker/company/records/scan/">
              <QrCode className="h-4 w-4" />
              {translate(translations, "company_scan_invoice", "Scan invoice")}
            </Link>
          </Button> : null}
          {payload.profile.access.canManageProfile ? <Button asChild variant="secondary">
            <Link href="/tracker/company/settings/taxes/">
              <Settings className="h-4 w-4" />
              {translate(translations, "company_settings", "Settings")}
            </Link>
          </Button> : null}
          {payload.profile.access.canManageRecords ? <Button asChild variant="secondary">
            <Link href="/tracker/company/records/history/">
              {translate(translations, "company_record_history", "Record history")}
            </Link>
          </Button> : null}
        </div>
      </section>

      {bootstrap.companies.length > 1 ? (
        <CompanySelector
          companies={bootstrap.companies}
          selected={payload.profile.id}
          label={translate(translations, "company_select_workspace", "Select company")}
          activeLabel={translate(translations, "company_active_workspace", "Active company")}
          sharedSessionHelp={translate(translations, "company_shared_session_help", "Company selection is shared between tabs. Refresh other tabs after switching and check the active company before making changes.")}
          submitLabel={translate(translations, "company_switch_workspace", "Open company")}
        />
      ) : null}

      {payload.serviceReceivables ? (
        <Link href="/tracker/company/services/" className="block rounded-md border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950 hover:bg-emerald-100">
          <strong>{translate(translations, "company_service_pending", "Awaiting receipt")}: {payload.serviceReceivables.count}</strong>
          <p className="mt-1">{translate(translations, "company_service_known_outstanding", "Known outstanding on service notes")}: {payload.serviceReceivables.knownOutstanding} € · {translate(translations, "company_service_unknown_notes", "Notes with unknown total")}: {payload.serviceReceivables.unknownCount}</p>
          <p className="mt-1 text-xs">{translate(translations, "company_service_separate_totals", "Service notes are shown separately from financial movement totals to avoid double counting.")}</p>
        </Link>
      ) : null}

      {alerts && (alerts.missingDocumentsCount || alerts.criticalObligations.length || alerts.toReconcileCount) ? (
        <section className="grid gap-3 lg:grid-cols-3">
          {alerts.missingDocumentsCount ? (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
              <div className="flex items-start gap-3">
                <FileText className="mt-0.5 h-5 w-5" />
                <div className="min-w-0">
                  <strong>
                    {formatTranslation(translations, "company_records_need_documents", "{count} records need documents", {
                      count: alerts.missingDocumentsCount,
                    })}
                  </strong>
                  <p className="mt-1 text-amber-800">
                    {translate(translations, "company_missing_documents_help", "Upload or scan invoices for pending expenses.")}
                  </p>
                  {missingDocumentRecords.length ? (
                    <ul className="mt-3 space-y-1.5 border-t border-amber-200 pt-3">
                      {missingDocumentRecords.slice(0, 3).map((record) => (
                        <li key={record.id} className="min-w-0">
                          <Link href={access.canManageDocuments && access.canManageRecords ? record.addDocumentUrl : `/tracker/company/records/${record.id}/`} className="block truncate font-medium text-amber-950 underline">
                            {record.description}
                          </Link>
                          <span className="block truncate text-xs text-amber-800">
                            {[shortDate(record.issueDate, bootstrap.user.language), record.counterparty, money(record.totalAmount, bootstrap.user.language)]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {payload.profile.access.canManageDocuments && payload.profile.access.canManageRecords ? <Link href="/tracker/company/documents/add/?missing=1" className="mt-3 inline-block font-medium underline">
                    {translate(translations, "company_add_document", "Add document")}
                  </Link> : null}
                </div>
              </div>
            </div>
          ) : null}
          {alerts.toReconcileCount ? (
            <Link href="/tracker/company/bank-reconciliation/" className="rounded-md border border-sky-200 bg-sky-50 p-4 text-sm text-sky-950 hover:bg-sky-100">
              <div className="flex items-start gap-3">
                <Scale className="mt-0.5 h-5 w-5" />
                <div>
                  <strong>
                    {formatTranslation(translations, "company_bank_movements_to_match", "{count} bank movements to match", {
                      count: alerts.toReconcileCount,
                    })}
                  </strong>
                  <p className="mt-1 text-sky-800">
                    {translate(translations, "company_reconcile_imported_lines", "Reconcile imported bank lines with records.")}
                  </p>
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
                    {alerts.criticalObligations[0].typeLabel} · {translate(translations, "company_due", "due")} {shortDate(alerts.criticalObligations[0].dueDate)}
                  </p>
                </div>
              </div>
            </Link>
          ) : null}
        </section>
      ) : null}

      {alerts?.employeeBalances?.length ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold">{translate(translations, "company_employee_balances", "Owed to employees")}</h2>
            <p className="text-sm text-slate-600">{translate(translations, "company_employee_balances_help", "Open an expense to record a full or partial reimbursement.")}</p>
          </CardHeader>
          <CardContent className="space-y-4">
            {alerts.employeeBalances.map((balance) => (
              <div key={balance.expenses[0].id} className="rounded-md border border-slate-200 p-3">
                <strong>{balance.employee} · {money(balance.total, bootstrap.user.language)}</strong>
                <ul className="mt-2 space-y-1">
                  {balance.expenses.map((expense) => (
                    <li key={expense.id}>
                      <Link className="text-sm text-emerald-700 underline" href={expense.url}>
                        {expense.description} · {money(expense.outstanding, bootstrap.user.language)}
                      </Link>
                      {payload.profile?.access.canManageRecords ? (
                        <details className="mt-2 mb-3 rounded bg-slate-50 p-3">
                          <summary className="cursor-pointer text-sm font-medium text-emerald-700">{translate(translations, "company_reimbursement_record", "Record reimbursement")}</summary>
                          <div className="mt-3">
                            <CompanyReimbursementForm
                              action={reimburseCompanyExpenseAction.bind(null, expense.id)}
                              correctionAction={correctCompanyReimbursementAction.bind(null, expense.id)}
                              reimbursement={{ employee: balance.employee, outstanding: expense.outstanding, canPay: true, bankAccounts: payload.bankAccounts || [], payments: [] }}
                              requestKey={randomUUID()}
                              today={new Date().toISOString().slice(0, 10)}
                              translations={translations}
                            />
                          </div>
                        </details>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 md:flex-row md:items-end md:justify-between">
          <form action="/tracker/company/" className="grid gap-3 sm:grid-cols-[120px_120px_auto]">
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">
                {translate(translations, "company_year", "Year")}
              </span>
              <Input name="year" type="number" min="2020" max="2100" defaultValue={period?.year} />
            </label>
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">
                {translate(translations, "company_month", "Month")}
              </span>
              <Input name="month" type="number" min="1" max="12" defaultValue={period?.month} />
            </label>
            <Button className="sm:self-end">
              <Calendar className="h-4 w-4" />
              {translate(translations, "company_update", "Update")}
            </Button>
          </form>
          {period ? (
            <Button asChild variant="secondary">
              <Link href={`/tracker/company/export/${period.year}/${period.month}/`}>
                {translate(translations, "company_export_month", "Export month")}
              </Link>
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
                <h2 className="text-lg font-semibold text-slate-950">
                  {translate(translations, "company_cashflow_forecast", "Cashflow forecast")}
                </h2>
                <p className="text-sm text-slate-500">
                  {translate(translations, "company_cashflow_forecast_desc", "Projected bank position from open records and obligations.")}
                </p>
                <p className="text-xs text-slate-500">
                  {translate(translations, "company_reimbursement_forecast_note", "Employee reimbursements have no due date and are not included in this forecast.")}
                </p>
              </div>
            </CardHeader>
            <CardContent className="grid gap-3 sm:grid-cols-3">
              {(payload.cashflowProjection || []).map((item) => (
                <div key={item.days} className="rounded-md border border-slate-200 bg-white px-3 py-3">
                  <p className="text-sm text-slate-500">
                    {formatTranslation(translations, "company_days", "{count} days", { count: item.days })}
                  </p>
                  <strong className={`mt-1 block text-xl font-semibold ${amountClass(item.amount)}`}>{money(item.amount)}</strong>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-slate-950">
                  {translate(translations, "company_latest_records", "Latest records")}
                </h2>
                <p className="text-sm text-slate-500">
                  {translate(translations, "company_recent_financial_movements", "Recent financial movements.")}
                </p>
              </div>
              <Button asChild variant="secondary" size="sm">
                <Link href="/tracker/company/records/">
                  {translate(translations, "company_all_records", "All records")}
                </Link>
              </Button>
            </CardHeader>
            <CardContent className="divide-y divide-slate-100 p-0">
              {payload.recentRecords?.length ? (
                payload.recentRecords.map((record) => {
                  const isIncome = record.recordType === "income" || record.isReimbursementCorrection;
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
                <div className="px-5 py-10 text-sm text-slate-500">
                  {translate(translations, "company_no_records_yet", "No records yet.")}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">
                {translate(translations, "company_daily_actions", "Daily actions")}
              </h2>
            </CardHeader>
            <CardContent className="grid gap-2">
              {([
                ["/tracker/company/records/scan/", translate(translations, "company_scan_invoice", "Scan invoice"), payload.profile.access.canManageRecords && payload.profile.access.canManageDocuments],
                ["/tracker/company/documents/add/", translate(translations, "company_upload_document", "Upload document"), payload.profile.access.canManageDocuments],
                ["/tracker/company/bank-reconciliation/", translate(translations, "company_reconcile_bank", "Reconcile bank"), payload.profile.access.canManageRecords],
                ["/tracker/company/calculators/fiscal/", translate(translations, "company_fiscal_calculator", "Tax calculators"), payload.profile.access.canManageRecords],
                [
                  "/tracker/company/scheduled/",
                  formatTranslation(translations, "company_scheduled_count", "{count} scheduled", {
                    count: alerts?.scheduledRecordsCount || 0,
                  }),
                  payload.profile.access.canManageRecords,
                ],
                [
                  "/tracker/company/activities/",
                  formatTranslation(translations, "company_late_tasks_count", "{count} late tasks", {
                    count: alerts?.activityLateCount || 0,
                  }),
                  true,
                ],
              ] as Array<[string, string, boolean]>).filter(([, , allowed]) => allowed).map(([href, label]) => (
                <Button key={href} asChild variant="secondary" className="justify-start">
                  <Link href={href}>{label}</Link>
                </Button>
              ))}
            </CardContent>
          </Card>

          {structureResources.length ? (
            <Card>
              <CardHeader>
                <h2 className="text-lg font-semibold text-slate-950">
                  {translate(translations, "company_structure_setup", "Company structure")}
                </h2>
                <p className="text-sm text-slate-500">
                  {translate(translations, "company_structure_setup_desc", "Create and edit employees, vehicles, accounts, entities, rules and access.")}
                </p>
              </CardHeader>
              <CardContent className="space-y-2">
                {structureResources.map((resource) => {
                  const listHref = resource.url || `/tracker/company/${resource.slug}/`;
                  const addHref = `${listHref.replace(/\/?$/, "/")}add/`;
                  return (
                    <div key={resource.slug} className="grid gap-2 rounded-md border border-slate-200 px-3 py-3 sm:grid-cols-[1fr_auto] sm:items-center">
                      <Link href={listHref} className="min-w-0 hover:text-emerald-700">
                        <strong className="block truncate text-sm text-slate-950">{resource.title}</strong>
                        <span className="mt-1 block text-xs text-slate-500">
                          {formatTranslation(translations, "company_resource_count", "{count} registered", {
                            count: resource.count || 0,
                          })}
                        </span>
                      </Link>
                      <Button asChild variant="secondary" size="sm" className="justify-start">
                        <Link href={addHref}>
                          <PlusCircle className="h-4 w-4" />
                          {translate(translations, "add", "Add")}
                        </Link>
                      </Button>
                    </div>
                  );
                })}
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Landmark className="h-5 w-5 text-slate-500" />
                <h2 className="text-lg font-semibold text-slate-950">
                  {translate(translations, "company_fiscal_snapshot", "Fiscal snapshot")}
                </h2>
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
                <p className="text-sm text-slate-500">
                  {translate(translations, "company_no_fiscal_calculations", "No fiscal calculations yet.")}
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">
                {translate(translations, "company_bank_accounts_title", "Bank accounts")}
              </h2>
            </CardHeader>
            <CardContent className="space-y-2">
              {payload.bankAccounts?.length ? (
                payload.bankAccounts.map((account) => (
                  <Link key={account.id} href={account.url} className="block rounded-md border border-slate-200 px-3 py-2 hover:bg-slate-50">
                    <span className="flex items-center justify-between gap-3">
                      <strong className="truncate text-sm text-slate-950">{account.label}</strong>
                      <span className="text-sm font-semibold">{money(account.currentBalance)}</span>
                    </span>
                    <span className="mt-1 block truncate text-xs text-slate-500">
                      {account.bankName || account.iban || translate(translations, "company_bank_account", "Bank account")}
                    </span>
                  </Link>
                ))
              ) : (
                <p className="text-sm text-slate-500">
                  {translate(translations, "company_no_bank_accounts_yet", "No bank accounts yet.")}
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">
                {translate(translations, "company_documents", "Documents")}
              </h2>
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
                <p className="text-sm text-slate-500">
                  {translate(translations, "company_no_documents_yet", "No documents yet.")}
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      </section>
    </div>
  );
}
