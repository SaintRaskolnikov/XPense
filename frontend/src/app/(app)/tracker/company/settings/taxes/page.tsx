import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyFiscalSettingsForm } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { saveCompanyFiscalSettingsAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";

export default async function CompanyFiscalSettingsPage() {
  const [payload, bootstrap] = await Promise.all([getCompanyFiscalSettingsForm(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">
          {translate(translations, "company", "Company")}
        </p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {translate(translations, "company_fiscal_settings", "Fiscal settings")}
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          {translate(translations, "company_fiscal_settings_desc", "Rates used by records, mileage, and payroll helpers.")}
        </p>
      </section>
      <section className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
        <p>{translate(translations, "company_fiscal_scope_notice", "These calculations are estimates. Tax exemptions, deduction limits, surcharges, incentives, and annual municipal rates can change the final tax due. Confirm the applicable treatment before filing or paying.")}</p>
        <h2 className="mt-3 font-medium">{translate(translations, "company_fiscal_legal_sources", "Official sources")}</h2>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-2 text-amber-900 underline decoration-amber-400 underline-offset-2">
          <a href="https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/CIRC_2R/Pages/irc87.aspx" target="_blank" rel="noreferrer">
            {translate(translations, "company_fiscal_link_irc_rates", "CIRC, Article 87 (IRC rates)")}
          </a>
          <a href="https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/CIRC_2R/pages/irc87a.aspx" target="_blank" rel="noreferrer">
            {translate(translations, "company_fiscal_link_state_surcharge", "CIRC, Article 87-A (State surcharge)")}
          </a>
          <a href="https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/CIRC_2R/Pages/irc88.aspx" target="_blank" rel="noreferrer">
            {translate(translations, "company_fiscal_link_autonomous", "CIRC, Article 88 (autonomous taxation)")}
          </a>
          <a href="https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/civa_rep/ra/Pages/iva18ra_202503.aspx" target="_blank" rel="noreferrer">
            {translate(translations, "company_fiscal_link_vat", "CIVA, Article 18 (VAT rates)")}
          </a>
          <a href="https://www.portaldasfinancas.gov.pt/pt/taxasIMI/consultarTaxasIRCMunicipiosForm.jsp" target="_blank" rel="noreferrer">
            {translate(translations, "company_fiscal_link_municipal", "AT municipal IRC surcharge rates")}
          </a>
          <a href="https://diariadarepublica.pt/dr/detalhe/decreto-lei/137-2010-306615" target="_blank" rel="noreferrer">
            {translate(translations, "company_fiscal_link_mileage", "Official Gazette: Decree-Law 137/2010 (travel allowance)")}
          </a>
        </div>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_tax_defaults", "Tax defaults")}
          </h2>
        </CardHeader>
        <CardContent>
          <CompanyForm
            action={saveCompanyFiscalSettingsAction}
            fields={payload.fields}
            translations={translations}
            submitLabel={translate(translations, "company_save_settings", "Save settings")}
            cancelHref="/tracker/company/"
          />
        </CardContent>
      </Card>
    </div>
  );
}
