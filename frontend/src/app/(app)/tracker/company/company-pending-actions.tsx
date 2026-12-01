import Link from "next/link";
import { randomUUID } from "crypto";
import { AlertTriangle, FileText, Scale } from "lucide-react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { formatTranslation, translate, type TranslationMap } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import type { CompanyBankAccount, CompanyMissingDocumentRecord, CompanyObligation, CompanyRecord } from "@/types/xpense";
import { CompanyIncomePaymentForm } from "./company-income-payment-form";
import { CompanyReimbursementForm } from "./company-reimbursement-form";
import { correctCompanyReimbursementAction, markCompanyIncomePaidAction, reimburseCompanyExpenseAction } from "./company-actions";

type EmployeeBalance = { employee: string; total: string; expenses: Array<{ id: number; description: string; outstanding: string; url: string }> };

export function CompanyPendingActions({
  translations, language, today, canManageRecords, canManageDocuments, pendingIncomeRecords = [],
  employeeBalances = [], bankAccounts = [], missingDocumentsCount = 0, missingDocumentRecords = [],
  toReconcileCount = 0, criticalObligations = [], serviceReceivables,
}: {
  translations?: TranslationMap;
  language: string;
  today: string;
  canManageRecords: boolean;
  canManageDocuments: boolean;
  pendingIncomeRecords?: CompanyRecord[];
  employeeBalances?: EmployeeBalance[];
  bankAccounts?: CompanyBankAccount[];
  missingDocumentsCount?: number;
  missingDocumentRecords?: CompanyMissingDocumentRecord[];
  toReconcileCount?: number;
  criticalObligations?: CompanyObligation[];
  serviceReceivables?: { count: number; unknownCount: number; knownOutstanding: string } | null;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const totalActions = pendingIncomeRecords.length + employeeBalances.reduce((n, item) => n + item.expenses.length, 0)
    + missingDocumentsCount + toReconcileCount + (criticalObligations.length ? 1 : 0) + (serviceReceivables?.count || 0);

  return (
    <Card>
      <CardHeader>
        <h2 className="text-lg font-semibold">{t("company_pending_actions", "Pending actions")}</h2>
        <p className="text-sm text-slate-600">{t("company_pending_actions_help", "Resolve outstanding items directly from this list.")}</p>
      </CardHeader>
      <CardContent className="space-y-3">
        {!totalActions ? <p className="text-sm text-slate-500">{t("company_no_pending_actions", "You are all caught up.")}</p> : null}
        {serviceReceivables?.count ? <Link href="/tracker/company/services/" className="block rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-950 hover:bg-emerald-100">
          <strong>{formatTranslation(translations, "company_services_pending_count", "{count} services provided awaiting receipt", { count: serviceReceivables.count })}</strong>
          {serviceReceivables.knownOutstanding !== "0.00" ? <span className="ml-2">{money(serviceReceivables.knownOutstanding, language)}</span> : null}
        </Link> : null}
        {pendingIncomeRecords.map((record) => <article key={`income-${record.id}`} className="rounded-md border border-amber-300 bg-amber-50/80 p-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <Link href={record.url} className="min-w-0 flex-1">
              <strong className="block truncate text-sm text-slate-950">{record.description}</strong>
              <span className="mt-1 block text-xs text-amber-900">{record.counterparty} · {shortDate(record.dueDate || record.issueDate, language)} · {record.paymentStatusLabel}</span>
            </Link>
            <strong className="text-amber-900">{money(record.totalAmount, language)}</strong>
          </div>
          {canManageRecords && record.canMarkPaid ? <CompanyIncomePaymentForm action={markCompanyIncomePaidAction.bind(null, record.id)} today={today} translations={translations} /> : null}
        </article>)}
        {employeeBalances.flatMap((balance) => balance.expenses.map((expense) => <details key={`reimburse-${expense.id}`} className="rounded-md border border-amber-200 p-3">
          <summary className="cursor-pointer text-sm"><strong>{balance.employee}</strong> · {expense.description} · <strong>{money(expense.outstanding, language)}</strong></summary>
          {canManageRecords ? <div className="mt-3">
            <CompanyReimbursementForm
              action={reimburseCompanyExpenseAction.bind(null, expense.id)}
              correctionAction={correctCompanyReimbursementAction.bind(null, expense.id)}
              reimbursement={{ employee: balance.employee, outstanding: expense.outstanding, canPay: true, bankAccounts, payments: [] }}
              requestKey={randomUUID()} today={today} translations={translations}
            />
          </div> : null}
        </details>))}
        {missingDocumentsCount ? <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">
          <div className="flex items-center gap-2"><FileText className="h-4 w-4" /><strong>{formatTranslation(translations, "company_records_need_documents", "{count} records need documents", { count: missingDocumentsCount })}</strong></div>
          <ul className="mt-2 space-y-1">{missingDocumentRecords.slice(0, 3).map((record) => <li key={record.id}><Link className="underline" href={canManageDocuments && canManageRecords ? record.addDocumentUrl : record.url}>{record.description} · {money(record.totalAmount, language)}</Link></li>)}</ul>
          {canManageDocuments && canManageRecords ? <Link href="/tracker/company/documents/add/?missing=1" className="mt-2 inline-block font-medium underline">{t("company_add_document", "Add document")}</Link> : null}
        </div> : null}
        {toReconcileCount ? <Link href="/tracker/company/bank-reconciliation/" className="flex items-center gap-3 rounded-md border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950 hover:bg-sky-100"><Scale className="h-5 w-5 shrink-0" /><strong>{formatTranslation(translations, "company_bank_movements_to_match", "{count} bank movements to match", { count: toReconcileCount })}</strong></Link> : null}
        {criticalObligations[0] ? <Link href={criticalObligations[0].url} className="flex items-center gap-3 rounded-md border border-rose-200 bg-rose-50 p-3 text-sm text-rose-950 hover:bg-rose-100"><AlertTriangle className="h-5 w-5 shrink-0" /><span><strong>{criticalObligations[0].title}</strong><span className="block text-xs">{criticalObligations[0].typeLabel} · {t("company_due", "due")} {shortDate(criticalObligations[0].dueDate, language)}</span></span></Link> : null}
      </CardContent>
    </Card>
  );
}
