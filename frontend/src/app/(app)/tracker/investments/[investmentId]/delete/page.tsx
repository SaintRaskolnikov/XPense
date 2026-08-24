import Link from "next/link";
import { redirect } from "next/navigation";
import { AlertTriangle, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { deleteInvestmentAction } from "@/app/(app)/tracker/investment-actions";
import { getBootstrap, getInvestment } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

type DeleteInvestmentPageProps = { params: Promise<{ investmentId: string }> };

export default async function DeleteInvestmentPage({ params }: DeleteInvestmentPageProps) {
  const { investmentId } = await params;
  const [payload, bootstrap] = await Promise.all([getInvestment(investmentId), getBootstrap()]);
  if (!payload || !bootstrap) redirect("/");
  const t = (key: string, fallback: string) => translate(bootstrap.translations, key, fallback);
  return (
    <div className="max-w-xl space-y-6">
      <header><p className="text-sm font-medium text-emerald-700">{t("investments", "Investments")}</p><h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("investments_delete_title", "Delete investment")}</h1></header>
      <Card><CardHeader className="flex flex-row items-center gap-3"><AlertTriangle className="h-5 w-5 text-rose-600" /><h2 className="text-lg font-semibold text-slate-950">{payload.investment.name}</h2></CardHeader><CardContent className="space-y-5"><p className="text-sm leading-relaxed text-slate-600">{t("investments_delete_help", "This removes only the saved investment record. It does not affect any external account or product.")}</p><form action={deleteInvestmentAction} className="flex flex-wrap gap-2"><input type="hidden" name="investment_id" value={payload.investment.id} /><Button variant="danger"><Trash2 className="h-4 w-4" />{t("delete", "Delete")}</Button><Button asChild variant="secondary"><Link href="/tracker/investments/">{t("cancel", "Cancel")}</Link></Button></form></CardContent></Card>
    </div>
  );
}
