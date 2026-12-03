"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowDownRight, ArrowUpRight, Landmark } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { PaginationControls } from "@/components/pagination-controls";
import { translate, type TranslationMap } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import type { CompanyDashboardDetails } from "@/types/xpense";
import { CompanyIncomePaymentForm } from "./company-income-payment-form";
import { loadCompanyDashboardDetails, markCompanyIncomePaidAction } from "./company-actions";

export function CompanyDashboardDetailsSection({
  year, month, page, pageSize, today, language, canManageRecords, translations,
}: {
  year?: string;
  month?: string;
  page?: string;
  pageSize?: string;
  today: string;
  language: string;
  canManageRecords: boolean;
  translations?: TranslationMap;
}) {
  const sectionRef = useRef<HTMLElement>(null);
  const [details, setDetails] = useState<CompanyDashboardDetails | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const loaded = useRef(false);
  const load = useCallback(async () => {
    if (loaded.current) return;
    loaded.current = true;
    setLoading(true);
    setError(false);
    try {
      const result = await loadCompanyDashboardDetails({ year, month, recent_page: page, page_size: pageSize });
      if (!result) throw new Error("Dashboard details unavailable");
      setDetails(result);
    } catch {
      loaded.current = false;
      setError(true);
    } finally {
      setLoading(false);
    }
  }, [year, month, page, pageSize]);

  useEffect(() => {
    const node = sectionRef.current;
    if (!node) return;
    if (typeof IntersectionObserver === "undefined") {
      const timer = window.setTimeout(() => void load(), 0);
      return () => window.clearTimeout(timer);
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        void load();
        observer.disconnect();
      }
    }, { rootMargin: "250px 0px" });
    observer.observe(node);
    return () => observer.disconnect();
  }, [load]);

  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  return <section ref={sectionRef} className="space-y-6" aria-label={t("company_dashboard_details", "Dashboard details")}>
    {!details ? <Card><CardContent className="flex min-h-24 items-center justify-between gap-4 p-5">
      <p className="text-sm text-slate-600">{error ? t("company_dashboard_details_error", "Unable to load the dashboard details.") : loading ? t("loading", "Loading…") : t("company_dashboard_details_deferred", "More financial details load as you reach this section.")}</p>
      {(error || !loading) ? <Button variant="secondary" size="sm" onClick={() => void load()}>{error ? t("retry", "Retry") : t("company_load_details", "Load details")}</Button> : null}
    </CardContent></Card> : <>
      <section aria-label={t("company_monthly_summary", "Monthly summary")}>
        <h2 className="mb-3 text-lg font-semibold text-slate-950">{t("company_monthly_summary", "Monthly summary")} · {details.period?.label}</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          {(details.stats || []).slice(1, 4).map((stat) => <Card key={stat.label}>
            <CardHeader><p className="text-sm font-medium text-slate-500">{stat.label}</p></CardHeader>
            <CardContent><strong className={`text-2xl font-semibold ${Number(stat.value) < 0 ? "text-rose-700" : "text-slate-950"}`}>{stat.value}</strong></CardContent>
          </Card>)}
        </div>
      </section>
      <section aria-label={t("company_annual_summary", "Annual summary")}>
        <h2 className="mb-3 text-lg font-semibold text-slate-950">{t("company_annual_summary", "Annual summary")} · {year}</h2>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {(details.annualStats || []).map((stat) => <Card key={stat.label}>
            <CardHeader><p className="text-sm font-medium text-slate-500">{stat.label}</p></CardHeader>
            <CardContent><strong className={`text-2xl font-semibold ${Number(stat.value) < 0 ? "text-rose-700" : "text-slate-950"}`}>{stat.value}</strong>
              {stat.secondaryValue ? <p className="mt-1 text-xs text-slate-500">({t("company_income_if_all_paid", "If all pending invoices are paid")}: {stat.secondaryValue})</p> : null}
            </CardContent>
          </Card>)}
        </div>
      </section>
      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div><h2 className="text-lg font-semibold text-slate-950">{t("company_latest_records", "Latest records")}</h2><p className="text-sm text-slate-500">{t("company_recent_financial_movements", "Recent financial movements.")}</p></div>
            <Button asChild variant="secondary" size="sm"><Link href="/tracker/company/records/">{t("company_all_records", "All records")}</Link></Button>
          </CardHeader>
          <CardContent className="divide-y divide-slate-100 p-0">
            {details.recentRecords?.length ? details.recentRecords.map((record) => {
              const isIncome = record.recordType === "income" || record.isReimbursementCorrection;
              const isPending = record.paymentStatus !== "paid" && record.paymentStatus !== "cancelled";
              return <article key={record.id} className={`flex flex-col gap-3 border-l-4 px-5 py-4 transition-colors ${isPending ? "border-amber-400 bg-amber-50/40 hover:bg-amber-50/50" : "border-emerald-200 bg-emerald-50/15 hover:bg-emerald-50/25"}`}>
                <Link href={record.url} className="grid min-w-0 flex-1 grid-cols-[auto_1fr_auto] items-center gap-3">
                  <span className={`flex h-9 w-9 items-center justify-center rounded-md ${isPending ? "bg-amber-100 text-amber-800" : isIncome ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>{isIncome ? <ArrowUpRight className="h-4 w-4" /> : <ArrowDownRight className="h-4 w-4" />}</span>
                  <span className="min-w-0"><strong className="block truncate text-sm text-slate-950">{record.description}</strong><span className="mt-1 block truncate text-xs text-slate-600">{record.recordTypeLabel} · {record.category} · {shortDate(record.issueDate, language)}{record.counterparty ? ` · ${record.counterparty}` : record.counterpartyTaxId ? ` · ${record.counterpartyTaxId}` : ""}{isPending ? ` · ${record.paymentStatusLabel}` : ""}</span></span>
                  <strong className={isPending ? "text-amber-800" : isIncome ? "text-emerald-700" : "text-slate-950"}>{record.displayAmount === null ? t("company_debt_amount_unknown", "Outstanding amount unknown") : money(record.displayAmount, language)}</strong>
                </Link>
                {canManageRecords && record.canMarkPaid ? <CompanyIncomePaymentForm action={markCompanyIncomePaidAction.bind(null, record.id)} today={today} translations={translations} record={record} bankAccounts={details.bankAccounts} /> : null}
              </article>;
            }) : <p className="px-5 py-10 text-sm text-slate-500">{t("company_no_records_yet", "No records yet.")}</p>}
            {details.recentRecordsPagination ? <PaginationControls pagination={details.recentRecordsPagination} basePath="/tracker/company/" pageParam="recent_page" query={{ year, month, page_size: pageSize }} translations={translations} /> : null}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div className="flex items-center gap-2"><Landmark className="h-5 w-5 text-slate-500" /><h2 className="text-lg font-semibold text-slate-950">{t("company_fiscal_snapshot", "Fiscal snapshot")}</h2></div></CardHeader>
          <CardContent className="space-y-2">
            {details.fiscalPeriodSummary?.obligations.length ? details.fiscalPeriodSummary.obligations.slice(0, 4).map((item) => <Link key={item.key} href="/tracker/company/calculators/fiscal/" className="block rounded-md border border-slate-200 px-3 py-2 hover:bg-slate-50"><span className="flex items-center justify-between gap-3"><strong className="truncate text-sm text-slate-950">{item.label}</strong><span className="text-sm font-semibold">{money(item.amount, language)}</span></span><span className="mt-1 block truncate text-xs text-slate-500">{item.entity}</span></Link>) : <p className="text-sm text-slate-500">{t("company_no_fiscal_calculations", "No fiscal calculations yet.")}</p>}
          </CardContent>
        </Card>
      </section>
    </>}
  </section>;
}
