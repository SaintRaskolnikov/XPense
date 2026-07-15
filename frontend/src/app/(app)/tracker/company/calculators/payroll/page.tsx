import Link from "next/link";
import { redirect } from "next/navigation";
import { Badge, Building2, CalendarCheck, Settings } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { createCompanyPayrollAction, payCompanyPayrollAction } from "@/app/(app)/tracker/company/company-actions";
import { PayrollCalculatorForm } from "@/app/(app)/tracker/company/calculators/payroll/payroll-calculator-form";
import { getBootstrap, getCompanyPayrollCalculator } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

export default async function CompanyPayrollCalculatorPage() {
  const [payload, bootstrap] = await Promise.all([getCompanyPayrollCalculator(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_calculator", "Calculator")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_payroll", "Payroll")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {translate(translations, "company_payroll_description", "Salaries, management pay and other payments with contributions and withholding.")}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/employees/">
              <Badge className="h-4 w-4" />
              {translate(translations, "company_employees", "Employees")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/bank-accounts/">
              <Building2 className="h-4 w-4" />
              {translate(translations, "company_bank_accounts_title", "Bank accounts")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/settings/taxes/">
              <Settings className="h-4 w-4" />
              {translate(translations, "company_taxes", "Taxes")}
            </Link>
          </Button>
        </div>
      </section>

      <section className="grid gap-3 sm:grid-cols-3">
        {[
          [translate(translations, "company_employees", "Employees"), payload.context.employeesCount],
          [translate(translations, "company_bank_accounts_title", "Bank accounts"), payload.context.bankAccountsCount],
          [translate(translations, "company_scheduled", "Scheduled"), payload.context.scheduledCount],
        ].map(([label, value]) => (
          <Card key={String(label)}>
            <CardContent className="p-4">
              <p className="text-sm text-slate-500">{label}</p>
              <strong className="mt-1 block text-2xl font-semibold text-slate-950">{value}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_payroll_values", "Base values")}
            </h2>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_execute_when_paid", "Execute when the payment is made.")}
            </p>
          </div>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/scheduled/">
              <CalendarCheck className="h-4 w-4" />
              {translate(translations, "company_scheduled", "Scheduled")}
            </Link>
          </Button>
        </CardHeader>
        <CardContent>
          <PayrollCalculatorForm
            fields={payload.fields}
            recent={payload.context.recent}
            translations={translations}
            action={createCompanyPayrollAction}
            paymentAction={payCompanyPayrollAction}
          />
        </CardContent>
      </Card>
    </div>
  );
}
