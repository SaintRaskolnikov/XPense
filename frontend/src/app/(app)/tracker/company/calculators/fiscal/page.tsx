import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, Calculator, ReceiptText, Settings } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyFiscalCalculator } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";
import {
  calculateCompanyFiscalAction,
  seedCompanyFiscalObligationsAction,
} from "@/app/(app)/tracker/company/company-actions";
import { FiscalCalculatorForm } from "@/app/(app)/tracker/company/calculators/fiscal/fiscal-calculator-form";

type FiscalPageProps = {
  searchParams?: Promise<{
    year?: string;
    month?: string;
  }>;
};

export default async function CompanyFiscalCalculatorPage({ searchParams }: FiscalPageProps) {
  const params = searchParams ? await searchParams : {};
  const [payload, bootstrap] = await Promise.all([
    getCompanyFiscalCalculator({ year: params.year, month: params.month }),
    getBootstrap(),
  ]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const language = bootstrap.user.language;
  const summary = payload.periodSummary.summary;
  const period = payload.periodSummary.period;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_fiscal_compliance", "Fiscal compliance")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_fiscal_calculator", "Tax calculators")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {payload.profile.displayName} · {String(period.month).padStart(2, "0")}/{period.year}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/settings/taxes/">
              <Settings className="h-4 w-4" />
              {translate(translations, "company_settings", "Settings")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/">
              <ArrowLeft className="h-4 w-4" />
              {translate(translations, "company", "Company")}
            </Link>
          </Button>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {[
          [translate(translations, "company_fiscal_vat_payable", "VAT payable"), summary.vatNetPayable, translate(translations, "company_fiscal_vat_credit", "VAT credit") + ": " + money(summary.vatCredit, language)],
          [translate(translations, "company_fiscal_withholding_payable", "Withholding payable"), summary.withholdingPayable, translate(translations, "company_fiscal_withholding_credit", "Withholding credit") + ": " + money(summary.withholdingCredit, language)],
          [translate(translations, "company_fiscal_social_security", "Social Security"), summary.socialSecurityPayable, translate(translations, "company_fiscal_social_security_note", "Worker + employer")],
          [translate(translations, "company_fiscal_irc_estimate", "Estimated IRC"), summary.annualIrcEstimate, translate(translations, "company_fiscal_profit_estimate", "Estimated profit") + ": " + money(summary.annualTaxableProfitEstimate, language)],
        ].map(([label, value, note]) => (
          <Card key={label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{label}</p>
            </CardHeader>
            <CardContent>
              <strong className="text-2xl font-semibold text-slate-950">{money(value, language)}</strong>
              <p className="mt-1 text-xs text-slate-500">{note}</p>
            </CardContent>
          </Card>
        ))}
      </section>

      <section className="grid min-w-0 gap-6 2xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card className="min-w-0">
          <CardHeader>
            <div className="flex items-center gap-2">
              <Calculator className="h-5 w-5 text-slate-500" />
              <h2 className="text-lg font-semibold text-slate-950">
                {translate(translations, "company_fiscal_calculators", "Calculators")}
              </h2>
            </div>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_fiscal_editable_assumptions", "Indicative values using editable fiscal assumptions.")}
            </p>
          </CardHeader>
          <CardContent>
            <FiscalCalculatorForm
              payload={payload}
              translations={translations}
              language={language}
              calculateAction={calculateCompanyFiscalAction}
              seedAction={seedCompanyFiscalObligationsAction}
            />
          </CardContent>
        </Card>

        <div className="min-w-0 space-y-4">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <ReceiptText className="h-5 w-5 text-slate-500" />
                <h2 className="text-lg font-semibold text-slate-950">
                  {translate(translations, "company_fiscal_values_by_entity", "Values by entity")}
                </h2>
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              {payload.periodSummary.obligations.map((item) => (
                <article key={item.key} className="rounded-md border border-slate-200 px-3 py-2">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <strong className="block text-sm text-slate-950">{item.label}</strong>
                      <span className="mt-1 block text-xs text-slate-500">{item.entity}</span>
                    </div>
                    <strong className="text-sm text-slate-950">{money(item.amount, language)}</strong>
                  </div>
                  <p className="mt-2 text-xs text-slate-500">{item.responsibleParty}</p>
                </article>
              ))}
            </CardContent>
          </Card>
        </div>
      </section>
    </div>
  );
}
