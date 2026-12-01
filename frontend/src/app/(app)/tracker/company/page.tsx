import Link from "next/link";
import { redirect } from "next/navigation";
import { Calendar, PlusCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getBootstrap, getCompanyOverview } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { CompanyPendingActions } from "./company-pending-actions";
import { CompanyDashboardDetailsSection } from "./company-dashboard-details";
import { MileageMapGenerator } from "./mileage-map-generator";
import { generateCompanyMileageReimbursementsAction } from "./company-actions";

type CompanyPageProps = {
  searchParams: Promise<{ year?: string; month?: string; recent_page?: string; page_size?: string }>;
};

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
  const [payload, bootstrap] = await Promise.all([getCompanyOverview({ ...filters, summary: true }), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if (payload.needsSetup || !payload.profile) {
    redirect("/edit-profile/");
  }

  const period = payload.period;
  const alerts = payload.alerts;
  const access = payload.profile.access;
  const translations = bootstrap.translations;
  const today = new Date().toISOString().slice(0, 10);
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
            NIPC {payload.profile.nipc || translate(translations, "company_nipc_missing", "not set")} · {translate(translations, "company_year", "Year")} {period?.year}
          </p>
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        <Card>
          <CardHeader><p className="text-sm font-medium text-slate-500">{translate(translations, "company_stat_bank_balance", "Bank balance")}</p></CardHeader>
          <CardContent><strong className="text-2xl font-semibold text-slate-950">{new Intl.NumberFormat(bootstrap.user.language, { style: "currency", currency: "EUR" }).format(Number(payload.bankBalance || 0))}</strong></CardContent>
        </Card>
        <Card className="border-amber-200 bg-amber-50/60">
          <CardHeader><p className="text-sm font-medium text-amber-900">{translate(translations, "company_employee_balances", "Owed to employees")}</p></CardHeader>
          <CardContent>
            <strong className="text-2xl font-semibold text-amber-950">{new Intl.NumberFormat(bootstrap.user.language, { style: "currency", currency: "EUR" }).format(Number(payload.employeeReimbursementTotal || 0))}</strong>
            <p className="mt-1 text-xs text-amber-800">{translate(translations, "company_reimbursement_not_bank_balance", "Amounts awaiting employee reimbursement are not included in the bank balance.")}</p>
          </CardContent>
        </Card>
      </section>

      <CompanyPendingActions
        translations={translations}
        language={bootstrap.user.language}
        today={today}
        canManageRecords={access.canManageRecords}
        canManageDocuments={access.canManageDocuments}
        pendingIncomeRecords={payload.pendingIncomeRecords}
        employeeBalances={alerts?.employeeBalances}
        bankAccounts={payload.bankAccounts}
        missingDocumentsCount={alerts?.missingDocumentsCount}
        missingDocumentRecords={alerts?.missingDocumentRecords}
        toReconcileCount={alerts?.toReconcileCount}
        criticalObligations={alerts?.criticalObligations}
        serviceReceivables={payload.serviceReceivables}
      />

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
          <div className="flex flex-col gap-3">
            {period && access.canManagePayroll ? (
              <MileageMapGenerator
                action={generateCompanyMileageReimbursementsAction}
                year={period.year}
                month={period.month}
                translations={translations}
              />
            ) : null}
            {period ? (
              access.canViewReports ? (
                <Button asChild variant="secondary">
                  <a
                    href={`/tracker/company/export-mileage/${period.year}/${period.month}/`}
                    download
                    className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-50"
                  >
                    {translate(translations, "company_mileage_export_excel", "Export mileage Excel")}
                  </a>
                </Button>
              ) : null
            ) : null}
            {period ? (
              <Button asChild variant="secondary">
                <a href={`/tracker/company/export/${period.year}/${period.month}/`} download className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-50">
                  {translate(translations, "company_export_month", "Export month")}
                </a>
              </Button>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <CompanyDashboardDetailsSection
        year={period?.year?.toString()}
        month={filters.month}
        page={filters.recent_page}
        pageSize={filters.page_size}
        today={today}
        language={bootstrap.user.language}
        canManageRecords={access.canManageRecords}
        translations={translations}
      />

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader><h2 className="text-lg font-semibold text-slate-950">{translate(translations, "company_daily_actions", "Daily actions")}</h2></CardHeader>
          <CardContent className="grid gap-2">
            {([
              ["/tracker/company/records/scan/", translate(translations, "company_scan_invoice", "Scan invoice"), access.canManageRecords && access.canManageDocuments],
              ["/tracker/company/documents/add/", translate(translations, "company_upload_document", "Upload document"), access.canManageDocuments],
              ["/tracker/company/bank-reconciliation/", translate(translations, "company_reconcile_bank", "Reconcile bank"), access.canManageRecords],
              ["/tracker/company/calculators/fiscal/", translate(translations, "company_fiscal_calculator", "Tax calculators"), access.canManageRecords],
              ["/tracker/company/scheduled/", formatTranslation(translations, "company_scheduled_count", "{count} scheduled", { count: alerts?.scheduledRecordsCount || 0 }), access.canManageRecords],
              ["/tracker/company/activities/", formatTranslation(translations, "company_late_tasks_count", "{count} late tasks", { count: alerts?.activityLateCount || 0 }), true],
            ] as Array<[string, string, boolean]>).filter(([, , allowed]) => allowed).map(([href, label]) => (
              <Button key={href} asChild variant="secondary" className="justify-start"><Link href={href}>{label}</Link></Button>
            ))}
          </CardContent>
        </Card>
        {structureResources.length ? <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">{translate(translations, "company_structure_setup", "Company structure")}</h2>
            <p className="text-sm text-slate-500">{translate(translations, "company_structure_setup_desc", "Create and edit employees, vehicles, accounts, entities, rules and access.")}</p>
          </CardHeader>
          <CardContent className="space-y-2">
            {structureResources.map((resource) => {
              const listHref = resource.url || `/tracker/company/${resource.slug}/`;
              const addHref = `${listHref.replace(/\/?$/, "/")}add/`;
              return <div key={resource.slug} className="grid gap-2 rounded-md border border-slate-200 px-3 py-3 sm:grid-cols-[1fr_auto] sm:items-center">
                <Link href={listHref} className="min-w-0 hover:text-emerald-700">
                  <strong className="block truncate text-sm text-slate-950">{resource.title}</strong>
                  <span className="mt-1 block text-xs text-slate-500">{formatTranslation(translations, "company_resource_count", "{count} registered", { count: resource.count || 0 })}</span>
                </Link>
                <Button asChild variant="secondary" size="sm" className="justify-start"><Link href={addHref}><PlusCircle className="h-4 w-4" />{translate(translations, "add", "Add")}</Link></Button>
              </div>;
            })}
          </CardContent>
        </Card> : null}
      </section>
    </div>
  );
}
