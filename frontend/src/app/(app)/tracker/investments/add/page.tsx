import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { createInvestmentAction } from "@/app/(app)/tracker/investment-actions";
import { InvestmentForm } from "@/app/(app)/tracker/investment-form";
import { getBootstrap, getInvestments } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

export default async function AddInvestmentPage() {
  const [payload, bootstrap] = await Promise.all([getInvestments(), getBootstrap()]);
  if (!payload || !bootstrap) redirect("/");
  const t = (key: string, fallback: string) => translate(bootstrap.translations, key, fallback);
  return (
    <div className="space-y-6">
      <header><p className="text-sm font-medium text-emerald-700">{t("investments", "Investments")}</p><h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("add_investment", "Add investment")}</h1><p className="mt-2 text-sm text-slate-600">{t("investments_form_help", "Record the plan value and its conditions to monitor it over time.")}</p></header>
      <Card><CardHeader><h2 className="text-lg font-semibold text-slate-950">{t("investments_details", "Investment plan")}</h2></CardHeader><CardContent><InvestmentForm action={createInvestmentAction} investmentTypeChoices={payload.investmentTypeChoices} rateModeChoices={payload.rateModeChoices} compoundingFrequencyChoices={payload.compoundingFrequencyChoices} statusChoices={payload.statusChoices} submitLabel={t("save_investment", "Save investment")} translations={bootstrap.translations} /></CardContent></Card>
    </div>
  );
}
