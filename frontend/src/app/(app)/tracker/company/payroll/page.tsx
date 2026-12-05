import Link from "next/link";
import { redirect } from "next/navigation";
import { CalendarDays, Settings } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { payCompanySalaryAction } from "@/app/(app)/tracker/company/company-actions";
import { SalaryPaymentForm } from "@/app/(app)/tracker/company/payroll/salary-payment-form";
import { getBootstrap, getCompanySalaryPayment } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

export default async function CompanySalaryPaymentPage({ searchParams }: { searchParams: Promise<{ month?: string }> }) {
  const query = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanySalaryPayment(query.month), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{translate(translations, "company", "Company")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_salary_payment_title", "Salary payments")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {translate(translations, "company_salary_payment_description", "Select an employee to create and pay this month's salary using the configured company rates.")}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/scheduled/">
              <CalendarDays className="h-4 w-4" />
              {translate(translations, "company_scheduled", "Scheduled")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/settings/taxes/">
              <Settings className="h-4 w-4" />
              {translate(translations, "company_taxes", "Tax settings")}
            </Link>
          </Button>
        </div>
      </section>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.periodLabel}</h2>
          <p className="text-sm text-slate-500">
            {translate(translations, "company_salary_rates_configured_help", "Rates come from the company's fiscal settings and the employee's configured salary.")}
          </p>
        </CardHeader>
        <CardContent>
          <form action="/tracker/company/payroll/" className="mb-5 flex flex-wrap items-end gap-3 border-b border-slate-200 pb-5">
            <label className="space-y-1.5 text-sm font-medium text-slate-700">
              Mês de processamento
              <input type="month" name="month" defaultValue={payload.period.slice(0, 7)} required className="block h-11 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950" />
            </label>
            <Button type="submit" variant="secondary">
              <CalendarDays className="h-4 w-4" />
              Alterar mês
            </Button>
          </form>
          <SalaryPaymentForm
            employees={payload.employees}
            periodLabel={payload.periodLabel}
            bankAccount={payload.bankAccount}
            bankAccountsUrl={payload.bankAccountsUrl}
            overtimePolicies={payload.overtimePolicies}
            translations={translations}
            action={payCompanySalaryAction}
            periodMonth={payload.period.slice(0, 7)}
          />
        </CardContent>
      </Card>
    </div>
  );
}
