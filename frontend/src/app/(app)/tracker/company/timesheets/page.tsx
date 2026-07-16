import { redirect } from "next/navigation";
import { CalendarDays } from "lucide-react";
import { Button } from "@/components/ui/button";
import { getBootstrap, getCompanyTimesheets } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { TimesheetClient } from "./timesheet-client";
import { saveCompanyTimesheetAction, deleteCompanyTimesheetAction } from "@/app/(app)/tracker/company/company-actions";

export default async function CompanyTimesheetsPage({ searchParams }: { searchParams: Promise<{ month?: string }> }) {
  const params = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanyTimesheets(params.month), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  return (
    <div className="min-w-0 space-y-6">
      <div>
        <p className="text-sm font-medium text-emerald-700">{translate(translations, "company", "Company")}</p>
        <h1 className="mt-1 text-3xl font-semibold text-slate-950">{translate(translations, "company_timesheets_title", "Timesheets")}</h1>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-600">
          {translate(translations, "company_timesheets_description", "Register every work interval. Multiple intervals and entities on the same day are supported; paid overtime remains marked as settled.")}
        </p>
      </div>
      <form method="get" className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <label className="grid gap-1.5 text-sm font-medium text-slate-700">
          {translate(translations, "company_timesheet_period", "Period")}
          <input type="month" name="month" defaultValue={payload.period.slice(0, 7)} className="h-11 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100" />
        </label>
        <Button type="submit" variant="secondary"><CalendarDays className="h-4 w-4" />{translate(translations, "update", "Update")}</Button>
      </form>
      <TimesheetClient
        payload={payload}
        translations={translations}
        saveAction={saveCompanyTimesheetAction}
        deleteAction={deleteCompanyTimesheetAction}
      />
    </div>
  );
}
