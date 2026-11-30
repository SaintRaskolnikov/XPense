import Link from "next/link";
import { Edit, PiggyBank, PlusCircle, TrendingDown, TrendingUp, Trash2 } from "lucide-react";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getInvestments } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { InvestmentContributionForm } from "./contribution-form";

export default async function InvestmentsPage() {
  const [payload, bootstrap] = await Promise.all([getInvestments(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const language = bootstrap.user.language;
  const today = new Date().toISOString().slice(0, 10);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const gainIsPositive = Number(payload.summary.totalGain) >= 0;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{t("investments", "Investments")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("investments_title", "Savings and investments")}</h1>
          <p className="mt-2 max-w-2xl text-sm text-slate-600">{t("investments_description", "Monitor the value, return and indicative projection of each plan.")}</p>
        </div>
        <Button asChild>
          <Link href="/tracker/investments/add/"><PlusCircle className="h-4 w-4" />{t("add_investment", "Add investment")}</Link>
        </Button>
      </section>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          [t("investments_current_total", "Current value"), money(payload.summary.totalCurrentValue, language)],
          [t("investments_initial_total", "Initial capital"), money(payload.summary.totalInitialAmount, language)],
          [t("investments_gain_loss", "Recorded gain / loss"), money(payload.summary.totalGain, language)],
          [t("investments_projected_total", "Indicative projection"), money(payload.summary.totalProjectedValue, language)],
        ].map(([label, value], index) => (
          <Card key={label}>
            <CardHeader><p className="text-sm font-medium text-slate-500">{label}</p></CardHeader>
            <CardContent className="flex items-center justify-between gap-3">
              <strong className="text-2xl font-semibold text-slate-950">{value}</strong>
              {index === 2 ? (gainIsPositive ? <TrendingUp className="h-5 w-5 text-emerald-600" /> : <TrendingDown className="h-5 w-5 text-rose-600" />) : null}
            </CardContent>
          </Card>
        ))}
      </section>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-950">{t("investments_portfolio", "Portfolio")}</h2>
            <p className="mt-1 text-sm text-slate-500">{payload.summary.activeInvestments} {t("investments_active_count", "active plans")} · {t("investments_indicative", "Projection is indicative")}</p>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {payload.investments.length ? (
            <div className="divide-y divide-slate-100">
              {payload.investments.map((investment) => {
                const projection = investment.projection;
                return (
                  <article key={investment.id} className="grid gap-5 px-5 py-5 xl:grid-cols-[minmax(0,1fr)_auto]">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-start gap-3">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-emerald-50 text-emerald-700"><PiggyBank className="h-5 w-5" /></div>
                        <div className="min-w-0">
                          <h3 className="truncate text-base font-semibold text-slate-950">{investment.name}</h3>
                          <p className="mt-1 text-sm text-slate-500">{investment.investmentTypeLabel} · {investment.entity}</p>
                        </div>
                        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">{investment.statusLabel}</span>
                      </div>
                      <dl className="mt-5 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
                        <div><dt className="text-slate-500">{t("investments_current_value", "Current value")}</dt><dd className="mt-1 font-semibold text-slate-950">{money(investment.currentValue, language)}</dd></div>
                        <div><dt className="text-slate-500">{t("investments_actual_gain", "Recorded gain / loss")}</dt><dd className="mt-1 font-semibold text-slate-950">{money(projection.actualGain, language)}</dd></div>
                        <div><dt className="text-slate-500">{t("investments_annual_rate_short", "Annual rate")}</dt><dd className="mt-1 font-semibold text-slate-950">{investment.annualInterestRate}%</dd></div>
                        <div><dt className="text-slate-500">{t("investments_maturity", "Maturity")}</dt><dd className="mt-1 font-semibold text-slate-950">{investment.endDate ? shortDate(investment.endDate, language) : t("investments_open_ended", "Open-ended")}</dd></div>
                      </dl>
                      <div className="mt-5 grid gap-3 rounded-md border border-emerald-100 bg-emerald-50/60 p-4 sm:grid-cols-3">
                        <div><p className="text-xs font-medium text-emerald-800">{t("investments_projected_label", "Projected value")}</p><strong className="mt-1 block text-lg text-emerald-950">{money(projection.projectedValue, language)}</strong><p className="mt-1 text-xs text-emerald-800">{shortDate(projection.projectionDate, language)}</p></div>
                        <div><p className="text-xs font-medium text-emerald-800">{t("investments_net_interest", "Estimated net interest")}</p><strong className="mt-1 block text-lg text-emerald-950">{money(projection.netInterest, language)}</strong><p className="mt-1 text-xs text-emerald-800">{investment.interestCompounds ? investment.compoundingFrequencyLabel : t("investments_paid_out", "Paid out, not reinvested")}</p></div>
                        <div><p className="text-xs font-medium text-emerald-800">{t("investments_costs_tax", "Estimated fees and tax")}</p><strong className="mt-1 block text-lg text-emerald-950">{money(projection.estimatedFees, language)} · {money(projection.estimatedTax, language)}</strong><p className="mt-1 text-xs text-emerald-800">{t("investments_indicative", "Indicative only")}</p></div>
                      </div>
                      {projection.nextRateChange ? <p className="mt-3 text-xs text-slate-500">{t("investments_next_rate", "Next rate change")}: {shortDate(projection.nextRateChange.effectiveDate, language)} · {projection.nextRateChange.annualRate}%</p> : null}
                      <details className="mt-4">
                        <summary className="cursor-pointer text-sm font-medium text-emerald-700">
                          {investment.status === "active" ? t("investments_add_contribution", "Add reinforcement") : t("investments_contribution_history", "Reinforcements")}
                        </summary>
                        {investment.status === "active" ? <InvestmentContributionForm investmentId={investment.id} today={today} translations={translations} /> : null}
                        <div className="mt-3">
                          <p className="text-xs font-medium text-slate-600">{t("investments_contribution_history", "Reinforcements")}</p>
                          {investment.contributions.length ? (
                            <ul className="mt-1 space-y-1 text-xs text-slate-600">
                              {investment.contributions.map((contribution) => (
                                <li key={contribution.id}>{shortDate(contribution.date, language)} · {money(contribution.amount, language)}</li>
                              ))}
                            </ul>
                          ) : <p className="mt-1 text-xs text-slate-500">{t("investments_no_contributions", "No reinforcements recorded.")}</p>}
                        </div>
                      </details>
                    </div>
                    <div className="flex shrink-0 flex-col items-stretch gap-2">
                      <Button asChild size="sm" variant="secondary"><Link href={`/tracker/investments/${investment.id}/edit/`}><Edit className="h-4 w-4" />{t("edit", "Edit")}</Link></Button>
                      <Button asChild size="sm" variant="secondary"><Link href={`/tracker/investments/${investment.id}/delete/`} className="text-rose-700"><Trash2 className="h-4 w-4" />{t("delete", "Delete")}</Link></Button>
                    </div>
                  </article>
                );
              })}
            </div>
          ) : (
            <div className="flex flex-col items-center gap-3 px-5 py-12 text-center">
              <PiggyBank className="h-8 w-8 text-slate-400" />
              <p className="text-sm text-slate-500">{t("investments_empty", "No investments recorded yet.")}</p>
              <Button asChild><Link href="/tracker/investments/add/">{t("add_investment", "Add investment")}</Link></Button>
            </div>
          )}
        </CardContent>
      </Card>

      <p className="text-xs leading-relaxed text-slate-500">{t("investments_disclaimer", "Projections are indicative. Confirm rates, fees and tax treatment with the product provider or a qualified adviser.")}</p>
    </div>
  );
}
