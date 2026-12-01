import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, CheckCircle2, PlusCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyScheduledRecords } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { executeScheduledCompanyRecordsAction } from "@/app/(app)/tracker/company/company-actions";
import { PaginationControls } from "@/components/pagination-controls";

export default async function CompanyScheduledPage({ searchParams }: { searchParams: Promise<{ page?: string; page_size?: string }> }) {
  const query = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanyScheduledRecords({ page: query.page, pageSize: query.page_size }), getBootstrap()]);
  if (!payload || !payload.profile || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_records", "Company records")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_scheduled_transactions", "Scheduled transactions")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {payload.profile.displayName} · {translate(translations, "company_projected_delta", "projected delta")} {money(payload.projectedDelta || "0")}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/">
              <ArrowLeft className="h-4 w-4" />
              {translate(translations, "company", "Company")}
            </Link>
          </Button>
          <Button asChild>
            <Link href="/tracker/company/records/add/">
              <PlusCircle className="h-4 w-4" />
              {translate(translations, "company_add_scheduled_record", "Add scheduled record")}
            </Link>
          </Button>
        </div>
      </section>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_execute_pending_records", "Execute pending records")}
          </h2>
        </CardHeader>
        <CardContent>
          <form action={executeScheduledCompanyRecordsAction} className="space-y-4">
            <div className="grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
              <label className="space-y-1.5">
                <span className="text-sm font-medium text-slate-700">
                  {translate(translations, "company_fallback_bank_account", "Fallback bank account")}
                </span>
                <select
                  name="fallback_bank_account"
                  className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
                >
                  <option value="">
                    {translate(translations, "company_use_each_record_account", "Use each record account")}
                  </option>
                  {(payload.bankAccounts || []).map((account) => (
                    <option key={account.id} value={account.id}>
                      {account.label}
                    </option>
                  ))}
                </select>
              </label>
              <Button>
                <CheckCircle2 className="h-4 w-4" />
                {translate(translations, "company_execute_selected", "Execute selected")}
              </Button>
            </div>

            <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
              {payload.records?.length ? (
                payload.records.map((record) => (
                  <label key={record.id} className="grid cursor-pointer gap-3 px-4 py-3 hover:bg-slate-50 md:grid-cols-[auto_1fr_auto] md:items-center">
                    <input name="record_ids" value={record.id} type="checkbox" className="mt-1 h-4 w-4 md:mt-0" />
                    <span className="min-w-0">
                      <strong className="block truncate text-sm text-slate-950">{record.description}</strong>
                      <span className="mt-1 block truncate text-xs text-slate-500">
                        {record.recordTypeLabel} · {record.category} · {translate(translations, "company_scheduled_for", "scheduled")} {shortDate(record.scheduledFor || record.dueDate || record.issueDate)}
                        {record.bankAccount ? ` · ${record.bankAccount}` : ""}
                      </span>
                    </span>
                    <strong>{record.displayAmount === null ? translate(translations, "company_debt_amount_unknown", "Outstanding amount unknown") : money(record.displayAmount)}</strong>
                  </label>
                ))
              ) : (
                <div className="px-4 py-10 text-center text-sm text-slate-500">
                  {translate(translations, "company_no_scheduled_records_to_execute", "No scheduled records to execute.")}
                </div>
              )}
            </div>
          </form>
        </CardContent>
      </Card>
      {payload.pagination ? <PaginationControls pagination={payload.pagination} basePath="/tracker/company/scheduled/" query={query} translations={translations} /> : null}
    </div>
  );
}
