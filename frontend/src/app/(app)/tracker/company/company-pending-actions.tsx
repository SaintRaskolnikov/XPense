import Link from "next/link";
import { randomUUID } from "crypto";
import { AlertTriangle, ChevronDown, Scale } from "lucide-react";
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
  const reimbursementCount = employeeBalances.reduce((n, item) => n + item.expenses.length, 0);
  const totalActions = pendingIncomeRecords.length + reimbursementCount
    + missingDocumentsCount + toReconcileCount + criticalObligations.length + (serviceReceivables?.count || 0);
  const groupClass = "group rounded-lg border border-slate-200 bg-white shadow-sm open:border-slate-300";
  const summaryClass = "flex cursor-pointer list-none items-center justify-between gap-3 p-4 [&::-webkit-details-marker]:hidden";
  const countLabel = (count: number, singular: string, plural: string) => `${count} ${count === 1 ? singular : plural}`;

  return (
    <Card>
      <CardHeader>
        <h2 className="text-lg font-semibold">{t("company_pending_actions", "Pending actions")}</h2>
        <p className="text-sm text-slate-600">{t("company_pending_actions_help", "Resolve outstanding items directly from this list.")}</p>
      </CardHeader>
      <CardContent className="space-y-3">
        {!totalActions ? <p className="text-sm text-slate-500">{t("company_no_pending_actions", "You are all caught up.")}</p> : null}
        {serviceReceivables?.count ? <details className={`${groupClass} border-emerald-200`}>
          <summary className={`${summaryClass} bg-emerald-50/70 text-sm text-emerald-950`}>
            <strong>{formatTranslation(translations, "company_services_pending_count", "{count} services provided awaiting receipt", { count: serviceReceivables.count })}</strong>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="border-t border-emerald-100 p-4"><Link href="/tracker/company/services/" className="text-sm font-medium text-emerald-800 underline">{t("company_view_services", "Ver serviços")}</Link></div>
        </details> : null}
        {pendingIncomeRecords.length ? <details className={`${groupClass} border-amber-200`}>
          <summary className={`${summaryClass} bg-amber-50/70 text-sm text-amber-950`}>
            <strong>{countLabel(pendingIncomeRecords.length, "recebimento pendente", "recebimentos pendentes")}</strong>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="space-y-3 border-t border-amber-100 p-4">{pendingIncomeRecords.map((record) => <article key={`income-${record.id}`} className="rounded-md border border-amber-200 bg-amber-50/80 p-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <Link href={record.url} className="min-w-0 flex-1">
                <strong className="block truncate text-sm text-slate-950">{record.description}</strong>
                <span className="mt-1 block text-xs text-amber-900">{record.counterparty} · {shortDate(record.dueDate || record.issueDate, language)} · {record.paymentStatusLabel}</span>
              </Link>
              <strong className="text-amber-900">{money(record.totalAmount, language)}</strong>
            </div>
            {canManageRecords && record.canMarkPaid ? <CompanyIncomePaymentForm action={markCompanyIncomePaidAction.bind(null, record.id)} today={today} translations={translations} /> : null}
          </article>)}</div>
        </details> : null}
        {reimbursementCount ? <details className={`${groupClass} border-amber-200`}>
          <summary className={`${summaryClass} bg-amber-50/70 text-sm text-amber-950`}>
            <strong>{countLabel(reimbursementCount, "reembolso por fazer", "reembolsos por fazer")}</strong>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="space-y-3 border-t border-amber-100 p-4">{employeeBalances.map((balance) => balance.expenses.map((expense) => <article key={`reimburse-${expense.id}`} className="rounded-md border border-amber-200 p-3">
            <div className="flex flex-wrap justify-between gap-2 text-sm"><span><strong>{balance.employee}</strong> · {expense.description}</span><strong>{money(expense.outstanding, language)}</strong></div>
            {canManageRecords ? <div className="mt-3">
              <CompanyReimbursementForm
                action={reimburseCompanyExpenseAction.bind(null, expense.id)}
                correctionAction={correctCompanyReimbursementAction.bind(null, expense.id)}
                reimbursement={{ employee: balance.employee, outstanding: expense.outstanding, canPay: true, bankAccounts, payments: [] }}
                requestKey={randomUUID()} today={today} translations={translations}
              />
            </div> : null}
          </article>))}</div>
        </details> : null}
        {missingDocumentsCount ? <details className={`${groupClass} border-amber-200`}>
          <summary className={`${summaryClass} bg-amber-50/70 text-sm text-amber-950`}>
            <strong>{formatTranslation(translations, "company_records_need_documents", "{count} movimentos precisam de documentos", { count: missingDocumentsCount })}</strong>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="border-t border-amber-100 p-4">
            <ul className="space-y-2 text-sm">{missingDocumentRecords.map((record) => <li key={record.id}><Link className="underline" href={canManageDocuments && canManageRecords ? record.addDocumentUrl : record.url}>{record.description} · {money(record.totalAmount, language)}</Link></li>)}</ul>
            {canManageDocuments && canManageRecords ? <Link href="/tracker/company/documents/add/?missing=1" className="mt-3 inline-block text-sm font-medium underline">{t("company_add_document", "Adicionar documento")}</Link> : null}
          </div>
        </details> : null}
        {toReconcileCount ? <details className={`${groupClass} border-sky-200`}>
          <summary className={`${summaryClass} bg-sky-50/70 text-sm text-sky-950`}>
            <span className="flex items-center gap-2"><Scale className="h-5 w-5 shrink-0" /><strong>{formatTranslation(translations, "company_bank_movements_to_match", "{count} movimentos bancários por reconciliar", { count: toReconcileCount })}</strong></span>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="border-t border-sky-100 p-4"><Link href="/tracker/company/bank-reconciliation/" className="text-sm font-medium text-sky-800 underline">{t("company_reconcile_bank", "Reconciliar movimentos")}</Link></div>
        </details> : null}
        {criticalObligations.length ? <details className={`${groupClass} border-rose-200`}>
          <summary className={`${summaryClass} bg-rose-50/70 text-sm text-rose-950`}>
            <span className="flex items-center gap-2"><AlertTriangle className="h-5 w-5 shrink-0" /><strong>{countLabel(criticalObligations.length, "obrigação urgente", "obrigações urgentes")}</strong></span>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="space-y-2 border-t border-rose-100 p-4">{criticalObligations.map((obligation) => <Link key={obligation.id} href={obligation.url} className="flex items-center gap-3 rounded-md bg-rose-50 p-3 text-sm text-rose-950 hover:bg-rose-100"><AlertTriangle className="h-5 w-5 shrink-0" /><span><strong>{obligation.title}</strong><span className="block text-xs">{obligation.typeLabel} · {t("company_due", "prazo")} {shortDate(obligation.dueDate, language)}</span></span></Link>)}</div>
        </details> : null}
      </CardContent>
    </Card>
  );
}
