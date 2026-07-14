import { redirect } from "next/navigation";
import { ArrowDownRight, ArrowUpRight, Scale } from "lucide-react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCategoryReport, getIntegratedPosition, getMonthlyReport } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";

export default async function IntegratedPositionPage() {
  const [position, monthly, categories, bootstrap] = await Promise.all([
    getIntegratedPosition(),
    getMonthlyReport(),
    getCategoryReport(),
    getBootstrap(),
  ]);
  if (!position || !monthly || !categories || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const language = bootstrap.user.language;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{t("reports", "Reports")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("integrated_position", "Integrated position")}</h1>
        <p className="mt-2 text-sm text-slate-600">
          {formatTranslation(translations, "integrated_position_help", "Year-to-date income, expenses, and category movement for {year}.", {
            year: position.year,
          })}
        </p>
      </section>

      <section className="grid gap-4 md:grid-cols-4">
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">{t("income", "Income")}</p>
          </CardHeader>
          <CardContent className="flex items-center gap-3">
            <ArrowUpRight className="h-5 w-5 text-emerald-700" />
            <strong className="text-2xl font-semibold text-slate-950">{money(position.totalIncome, language)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">{t("expenses", "Expenses")}</p>
          </CardHeader>
          <CardContent className="flex items-center gap-3">
            <ArrowDownRight className="h-5 w-5 text-rose-700" />
            <strong className="text-2xl font-semibold text-slate-950">{money(position.totalExpense, language)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">{t("profit", "Profit")}</p>
          </CardHeader>
          <CardContent className="flex items-center gap-3">
            <Scale className="h-5 w-5 text-slate-600" />
            <strong className="text-2xl font-semibold text-slate-950">{money(position.profit, language)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">{t("profit_rate", "Profit ratio")}</p>
          </CardHeader>
          <CardContent>
            <strong className="text-2xl font-semibold text-slate-950">{position.profitRatio}%</strong>
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">{t("monthly_balance", "Monthly balance")}</h2>
          </CardHeader>
          <CardContent className="p-0">
            <div className="divide-y divide-slate-100">
              {monthly.map((row) => (
                <div key={row.month} className="grid grid-cols-3 gap-3 px-5 py-3 text-sm">
                  <span className="font-medium text-slate-950">{row.month}</span>
                  <span className="text-emerald-700">{money(row.income, language)}</span>
                  <span className="text-rose-700">{money(row.expense, language)}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">{t("expenses_per_category", "Expenses by category")}</h2>
          </CardHeader>
          <CardContent className="p-0">
            {categories.length ? (
              <div className="divide-y divide-slate-100">
                {categories.map((row) => (
                  <div key={row.category} className="grid grid-cols-[1fr_auto] gap-3 px-5 py-3 text-sm">
                    <span className="font-medium text-slate-950">{row.category}</span>
                    <span className="text-slate-700">{money(row.expense, language)}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="px-5 py-8 text-sm text-slate-500">{t("no_category_expenses", "No category expenses yet.")}</p>
            )}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
