import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { updateInvestmentAction } from "@/app/(app)/tracker/investment-actions";
import { InvestmentForm } from "@/app/(app)/tracker/investment-form";
import { getBootstrap, getInvestment } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

type EditInvestmentPageProps = { params: Promise<{ investmentId: string }> };

export default async function EditInvestmentPage({ params }: EditInvestmentPageProps) {
  const { investmentId } = await params;
  const [payload, bootstrap] = await Promise.all([getInvestment(investmentId), getBootstrap()]);
  if (!payload || !bootstrap) redirect("/");
  const t = (key: string, fallback: string) => translate(bootstrap.translations, key, fallback);
  return (
    <div className="space-y-6">
      <header><p className="text-sm font-medium text-emerald-700">{t("investments", "Investments")}</p><h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("edit_investment", "Edit investment")}</h1></header>
      <Card><CardHeader><h2 className="truncate text-lg font-semibold text-slate-950">{payload.investment.name}</h2></CardHeader><CardContent><InvestmentForm action={updateInvestmentAction} investment={payload.investment} investmentTypeChoices={payload.investmentTypeChoices} rateModeChoices={payload.rateModeChoices} compoundingFrequencyChoices={payload.compoundingFrequencyChoices} statusChoices={payload.statusChoices} submitLabel={t("save_changes", "Save changes")} translations={bootstrap.translations} /></CardContent></Card>
    </div>
  );
}
