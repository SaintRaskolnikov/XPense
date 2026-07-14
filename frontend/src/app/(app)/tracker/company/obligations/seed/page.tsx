import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, Calendar, FilePlus2, Landmark, Settings } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { seedCompanyFiscalObligationsAction } from "@/app/(app)/tracker/company/company-actions";
import { SeedObligationsForm } from "@/app/(app)/tracker/company/obligations/seed/seed-obligations-form";
import { getBootstrap, getCompanyFiscalCalculator } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";

type CompanySeedObligationsPageProps = {
  searchParams?: Promise<{
    year?: string;
    month?: string;
  }>;
};

export default async function CompanySeedObligationsPage({ searchParams }: CompanySeedObligationsPageProps) {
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
  const period = payload.periodSummary.period;
  const summary = payload.periodSummary.summary;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_tax_obligations", "Tax obligations")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_seed_obligations", "Seed obligations")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {translate(translations, "company_seed_obligations_desc", "Create tax obligation templates from the company fiscal profile.")}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/obligations/">
              <Landmark className="h-4 w-4" />
              {translate(translations, "company_tax_obligations", "Tax obligations")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/settings/taxes/">
              <Settings className="h-4 w-4" />
              {translate(translations, "company_fiscal_settings", "Fiscal settings")}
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

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 md:flex-row md:items-end md:justify-between">
          <form action="/tracker/company/obligations/seed/" className="grid gap-3 sm:grid-cols-[120px_120px_auto]">
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">
                {translate(translations, "company_year", "Year")}
              </span>
              <Input name="year" type="number" min="2020" max="2100" defaultValue={period.year} />
            </label>
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">
                {translate(translations, "company_month", "Month")}
              </span>
              <Input name="month" type="number" min="1" max="12" defaultValue={period.month} />
            </label>
            <Button className="sm:self-end">
              <Calendar className="h-4 w-4" />
              {translate(translations, "company_update", "Update")}
            </Button>
          </form>
          <Button asChild>
            <Link href="/tracker/company/obligations/add/">
              <FilePlus2 className="h-4 w-4" />
              {translate(translations, "company_add_obligation", "Add obligation")}
            </Link>
          </Button>
        </CardContent>
      </Card>

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {[
          [translate(translations, "company_fiscal_vat_payable", "VAT payable"), summary.vatNetPayable],
          [translate(translations, "company_fiscal_withholding_payable", "Withholding payable"), summary.withholdingPayable],
          [translate(translations, "company_fiscal_social_security", "Social Security"), summary.socialSecurityPayable],
          [translate(translations, "company_fiscal_irc_estimate", "Estimated IRC"), summary.annualIrcEstimate],
        ].map(([label, value]) => (
          <Card key={label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{label}</p>
            </CardHeader>
            <CardContent>
              <strong className="text-2xl font-semibold text-slate-950">{money(value, language)}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_fiscal_period_obligations", "Period obligations")}
            </h2>
            <p className="text-sm text-slate-500">
              {String(period.month).padStart(2, "0")}/{period.year}
            </p>
          </CardHeader>
          <CardContent className="space-y-2">
            {payload.periodSummary.obligations.length ? (
              payload.periodSummary.obligations.map((item) => (
                <article key={item.key} className="rounded-md border border-slate-200 px-3 py-3">
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                      <strong className="block text-sm text-slate-950">{item.label}</strong>
                      <span className="mt-1 block text-xs text-slate-500">{item.entity}</span>
                    </div>
                    <strong className="text-sm text-slate-950">{money(item.amount, language)}</strong>
                  </div>
                  <p className="mt-2 text-xs text-slate-500">{item.responsibleParty}</p>
                  {item.notes ? <p className="mt-1 text-xs text-slate-500">{item.notes}</p> : null}
                </article>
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
              {translate(translations, "company_fiscal_seed", "Generate obligations")}
            </h2>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_fiscal_seed_help", "Create calculated obligations for")} {String(period.month).padStart(2, "0")}/{period.year}.
            </p>
          </CardHeader>
          <CardContent>
            <SeedObligationsForm
              action={seedCompanyFiscalObligationsAction}
              year={period.year}
              month={period.month}
              translations={translations}
            />
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
