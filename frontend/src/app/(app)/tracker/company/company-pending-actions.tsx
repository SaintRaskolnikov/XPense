"use client";

import Link from "next/link";
import { generateUUID } from "@/lib/uuid-generator";
import { AlertTriangle, ChevronDown, Scale } from "lucide-react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { formatTranslation, translate, type TranslationMap } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import type { CompanyBankAccount, CompanyMissingDocumentRecord, CompanyObligation, CompanyOverviewPayload, CompanyRecord } from "@/types/xpense";
import { CompanyIncomePaymentForm } from "./company-income-payment-form";
import { CompanyReimbursementForm } from "./company-reimbursement-form";
import { CompanyDismissDeadlineAlert } from "./company-dismiss-deadline-alert";
import { ServiceInvoiceReceiveForm } from "./services/service-invoice-receive-form";
import { correctCompanyReimbursementAction, dismissCompanyDeadlineAlertAction, markCompanyIncomePaidAction, reimburseCompanyExpenseAction } from "./company-actions";

type EmployeeBalance = { employee: string; total: string; expenses: Array<{ id: number; description: string; outstanding: string; url: string }> };

export function CompanyPendingActions({
  translations, language, today, canManageRecords, canManageDocuments, pendingIncomeRecords = [], pendingPaymentRecords = [],
  employeeBalances = [], bankAccounts = [], missingDocumentsCount = 0, missingDocumentRecords = [],
  toReconcileCount = 0, criticalObligations = [], serviceActions, serviceKinds = [],
}: {
  translations?: TranslationMap;
  language: string;
  today: string;
  canManageRecords: boolean;
  canManageDocuments: boolean;
  pendingIncomeRecords?: CompanyRecord[];
  pendingPaymentRecords?: CompanyRecord[];
  employeeBalances?: EmployeeBalance[];
  bankAccounts?: CompanyBankAccount[];
  missingDocumentsCount?: number;
  missingDocumentRecords?: CompanyMissingDocumentRecord[];
  toReconcileCount?: number;
  criticalObligations?: CompanyObligation[];
  serviceActions?: CompanyOverviewPayload["serviceActions"];
  serviceKinds?: Array<{ code: string; label: string }>;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const reimbursementCount = employeeBalances.reduce((n, item) => n + item.expenses.length, 0);
  const totalActions = pendingIncomeRecords.length + pendingPaymentRecords.length + reimbursementCount
    + missingDocumentsCount + toReconcileCount + criticalObligations.length
    + (serviceActions?.unbilled.length || 0) + (serviceActions?.invoices.length || 0);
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
        {serviceActions?.unbilled.length ? <details className={`${groupClass} border-amber-200`}>
          <summary className={`${summaryClass} bg-amber-50/70 text-sm text-amber-950`}>
            <strong>{formatTranslation(translations, "company_unbilled_services_count", "{count} services to invoice", { count: serviceActions.unbilled.length })}</strong>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="space-y-2 border-t border-amber-100 p-4">
            {serviceActions.unbilled.map((service) => <Link key={service.id} href={`/tracker/company/services/?open_page=${service.page}#service-${service.id}`} className="block text-sm text-amber-950 underline">
              {service.counterparty} · {shortDate(service.date, language)} ·{" "}
              {t("company_service_unbilled_known", "Unbilled amount before VAT")}: {Number(service.knownAmount) > 0 ? money(service.knownAmount, language) : t("company_service_unknown", "Unknown")}
              {service.unknown && Number(service.knownAmount) > 0 ? ` · ${t("company_service_unknown", "Unknown")}` : ""}
            </Link>)}
          </div>
        </details> : null}
        {serviceActions?.invoices.length ? <details className={`${groupClass} border-emerald-200`}>
          <summary className={`${summaryClass} bg-emerald-50/70 text-sm text-emerald-950`}>
            <strong>{formatTranslation(translations, "company_unpaid_service_invoices_count", "{count} service invoices awaiting receipt", { count: serviceActions.invoices.length })}</strong>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="space-y-3 border-t border-emerald-100 p-4">
            {serviceActions.invoices.map((invoice) => <article key={invoice.id} className="rounded-md border border-emerald-200 bg-white p-3 space-y-2">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <Link href={`/tracker/company/services/#service-invoices`} className="min-w-0 flex-1">
                  <strong className="block truncate text-sm text-slate-950">{invoice.counterparty}</strong>
                  <span className="mt-1 block text-xs text-slate-600">{invoice.reference || shortDate(invoice.issueDate, language)} · {invoice.paymentStatus === "unpaid" ? t("company_service_invoice_unpaid", "Unpaid") : invoice.paymentStatus === "partial" ? t("company_service_invoice_partial", "Partially received") : t("company_service_invoice_paid", "Paid")}</span>
                </Link>
                <strong className="text-lg text-slate-950 shrink-0">{invoice.paymentStatus === "partial" ? (invoice.remaining === null ? t("company_service_unknown", "Unknown") : money(invoice.remaining, language)) : money(invoice.net, language)}</strong>
              </div>
              {canManageRecords && invoice.paymentStatus !== "paid" ? <ServiceInvoiceReceiveForm invoice={invoice} accounts={bankAccounts} serviceKinds={serviceKinds} today={today} translations={translations || {}} /> : null}
            </article>)}
          </div>
        </details> : null}
        {[{ records: pendingIncomeRecords, income: true }, { records: pendingPaymentRecords, income: false }].map(({ records, income }) => records.length ? <details key={income ? "income" : "payment"} className={`${groupClass} border-amber-200`}>
          <summary className={`${summaryClass} bg-amber-50/70 text-sm text-amber-950`}>
            <strong>{income
              ? formatTranslation(translations, "company_pending_receipts_count", "{count} pending receipts", { count: records.length })
              : formatTranslation(translations, "company_pending_payments_count", "{count} pending payments", { count: records.length })}</strong>
            <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="space-y-3 border-t border-amber-100 p-4">{records.map((record) => <article key={record.id} className="rounded-md border border-amber-200 bg-amber-50/40 p-3 space-y-2">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <Link href={record.url} className="min-w-0 flex-1">
                <strong className="block truncate text-sm text-slate-950">{record.description}</strong>
                <span className="mt-1 block text-xs text-amber-900">{record.counterparty} · {shortDate(record.dueDate || record.issueDate, language)} · {record.paymentStatusLabel}</span>
              </Link>
              <strong className="text-lg text-amber-900 shrink-0">{money(record.outstandingAmount ?? record.totalAmount, language)}</strong>
            </div>
            {canManageRecords && record.canMarkPaid ? <CompanyIncomePaymentForm action={markCompanyIncomePaidAction.bind(null, record.id)} today={today} translations={translations} record={record} bankAccounts={bankAccounts} /> : null}
            {canManageRecords && !record.canMarkPaid ? <p className="text-xs text-amber-800">{t("company_payment_unavailable", "Review this movement before recording payment.")}</p> : null}
          </article>)}</div>
        </details> : null)}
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
                requestKey={generateUUID()} today={today} translations={translations}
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
          <div className="space-y-2 border-t border-rose-100 p-4">
            <p className="text-xs text-rose-800">{t("company_dismiss_deadline_help", "Dismissed alerts are hidden only for you. The obligation remains open and the alert returns if its deadline changes.")}</p>
            {criticalObligations.map((obligation) => <div key={obligation.id} className="flex flex-wrap items-center gap-3 rounded-md bg-rose-50 p-3 text-sm text-rose-950">
            <Link href={obligation.url} className="flex min-w-0 flex-1 items-center gap-3 hover:underline"><AlertTriangle className="h-5 w-5 shrink-0" /><span><strong>{obligation.title}</strong><span className="block text-xs">{obligation.typeLabel} · {t("company_due", "prazo")} {shortDate(obligation.dueDate, language)}</span></span></Link>
            {obligation.dueDate ? <CompanyDismissDeadlineAlert action={dismissCompanyDeadlineAlertAction.bind(null, obligation.id, obligation.dueDate)} translations={translations} title={obligation.title} /> : null}
          </div>)}</div>
        </details> : null}
      </CardContent>
    </Card>
  );
}
