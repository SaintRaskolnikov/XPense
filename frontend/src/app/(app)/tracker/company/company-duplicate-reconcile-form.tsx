"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { reconcileCompanyDuplicateAction, type DuplicateReconcileState } from "./company-actions";
import { translate, type TranslationMap } from "@/lib/i18n";

const initialState: DuplicateReconcileState = { status: "idle" };

export function CompanyDuplicateReconcileForm({ id, translations }: { id: number; translations: TranslationMap }) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [state, action, pending] = useActionState(reconcileCompanyDuplicateAction.bind(null, id), initialState);
  const preview = state.preview;
  return <details className="rounded-md border border-amber-200 bg-amber-50 p-4">
    <summary className="cursor-pointer font-medium">{t("company_duplicate_title", "Reconcile a duplicate income record")}</summary>
    <form action={action} className="mt-3 space-y-3 text-sm">
      {state.status === "error" ? <p role="alert" className="text-rose-700">{state.message}</p> : null}
      {!preview ? <>
        <p>{t("company_duplicate_help", "This record will remain the primary record. Enter the ID of the duplicate, found in its URL. Review both records before confirming.")}</p>
        <label className="block space-y-1">{t("company_duplicate_id", "Duplicate record ID")}
          <Input name="duplicate_id" type="number" min="1" required />
        </label>
        <Button disabled={pending}>{t("company_duplicate_review", "Review records")}</Button>
      </> : <>
        <input type="hidden" name="duplicate_id" value={preview.duplicate.id} />
        <input type="hidden" name="preview_token" value={preview.previewToken} />
        <div className="grid gap-3 md:grid-cols-2">{[preview.primary, preview.duplicate].map((record, index) => <div key={record.id} className="rounded border bg-white p-3">
          <strong>{index === 0 ? t("company_duplicate_primary", "Primary record") : t("company_duplicate_archived", "Duplicate to preserve for audit")} #{record.id}</strong>
          <p>{record.description} · {record.counterparty || "—"}</p>
          <p>NIF: {record.counterpartyTaxId || "—"} · {t("company_field_project", "Project")}: {record.project || "—"}</p>
          <p>{t("company_service_invoice_date", "Invoice date")}: {record.issueDate} · {record.invoiceNumber || "—"}</p>
          <p>{t("company_service_invoice_due_date", "Payment due date")}: {record.dueDate || "—"} · {t("company_field_service_kind", "Service type")}: {record.serviceKind}</p>
          <p>{t("company_field_payment_status", "Payment status")}: {record.paymentStatus} · {record.paymentDate || "—"} · {record.account || "—"}</p>
          <p>{t("company_service_invoice_base", "Amount before VAT")}: {record.base} € · IVA: {record.vat} € · {t("company_service_invoice_withholding", "Withholding")}: {record.withholding} € · {t("company_service_invoice_net", "Net receipt")}: {record.total} €</p>
          <p>{t("company_field_document", "Document")}: {record.documentId ? `#${record.documentId}` : "—"}</p>
          <p>{t("company_duplicate_service_links", "Service invoices / receipts")}: {record.serviceInvoiceCount} / {record.serviceReceiptCount}</p>
          {record.previouslySettled !== null ? <p>{t("company_duplicate_previously_settled", "Previously settled")}: {record.previouslySettled} €</p> : null}
          {record.payments.map((payment, paymentIndex) => <p key={`${payment.date}-${paymentIndex}`}>{payment.date} · {payment.amount} €</p>)}
          {record.notes ? <p className="whitespace-pre-wrap">{record.notes}</p> : null}
        </div>)}</div>
        <p>{t("company_duplicate_audit_help", "The duplicate is cancelled but retained, with its original information, for audit. Its service-invoice link and document are retained on the primary record.")}</p>
        {preview.duplicatePaid ? <>
          <p>{t("company_duplicate_balance", "The duplicate's recorded bank balance effect to reverse")}: {preview.balanceToReverse} €</p>
          <label className="flex items-start gap-2"><input type="checkbox" name="same_payment" required />{t("company_duplicate_same_payment", "I confirm both records represent the same payment, not separate payments.")}</label>
        </> : null}
        <label className="flex items-start gap-2"><input type="checkbox" name="confirm" required />{t("company_duplicate_confirm", "I have reviewed the records and confirm the reconciliation.")}</label>
        <div className="flex gap-2"><Button disabled={pending}>{t("company_duplicate_merge", "Reconcile records")}</Button><a className="underline" href={`/tracker/company/records/${id}/`}>{t("cancel", "Cancel")}</a></div>
      </>}
    </form>
  </details>;
}
