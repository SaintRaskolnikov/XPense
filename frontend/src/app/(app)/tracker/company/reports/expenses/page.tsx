import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, Download, Settings } from "lucide-react";
import { Button } from "@/components/ui/button";
import { getBootstrap, getCompanyExpenseAnalysis } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import {
  deleteCompanyExpenseAnalysisViewAction,
  saveCompanyExpenseAnalysisViewAction,
} from "@/app/(app)/tracker/company/company-actions";
import { CompanyExpenseAnalysisClient } from "@/app/(app)/tracker/company/reports/expenses/company-expense-analysis-client";

type CompanyExpenseAnalysisPageProps = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export default async function CompanyExpenseAnalysisPage({ searchParams }: CompanyExpenseAnalysisPageProps) {
  const filters = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanyExpenseAnalysis(filters), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }

  const translations = bootstrap.translations;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_reports", "Reports")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_expense_analysis_title", "Expense analysis")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {payload.profile.displayName} · {payload.period.startDate} - {payload.period.endDate}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/">
              <ArrowLeft className="h-4 w-4" />
              {translate(translations, "company", "Company")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/expense-rules/">
              <Settings className="h-4 w-4" />
              {translate(translations, "company_expense_rules_short", "Expense rules")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <a href={`/tracker/company/export/${payload.period.startDate.slice(0, 4)}/${Number(payload.period.startDate.slice(5, 7)) || 1}/`} download>
              <Download className="h-4 w-4" />
              {translate(translations, "company_export_month", "Export month")}
            </a>
          </Button>
        </div>
      </section>

      <CompanyExpenseAnalysisClient
        payload={payload}
        translations={translations}
        saveAction={saveCompanyExpenseAnalysisViewAction}
        deleteAction={deleteCompanyExpenseAnalysisViewAction}
      />
    </div>
  );
}
