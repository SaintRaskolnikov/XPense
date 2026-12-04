import Link from "next/link";
import { generateUUID } from "@/lib/uuid-generator";
import { redirect } from "next/navigation";
import { Copy, Download, Edit, Link2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyResourceDetail } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { linkCompanyDocumentAction, payCompanyObligationAction, reimburseCompanyExpenseAction, correctCompanyReimbursementAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyDocumentLinkForm } from "@/app/(app)/tracker/company/company-document-link-form";
import { CompanyObligationPaymentForm } from "@/app/(app)/tracker/company/company-obligation-payment-form";
import { CompanyReimbursementForm } from "@/app/(app)/tracker/company/company-reimbursement-form";
import { CompanyRecordHistoryEntry } from "@/app/(app)/tracker/company/company-record-history-entry";
import { CompanyDuplicateReconcileForm } from "@/app/(app)/tracker/company/company-duplicate-reconcile-form";
import type { CompanyField } from "@/types/xpense";

type CompanyResourceDetailPageProps = {
  params: Promise<{ resource: string; itemId: string }>;
};

function displayFieldValue(field: CompanyField, yes: string, no: string) {
  if (typeof field.value === "boolean") {
    return field.value ? yes : no;
  }
  const label = (value: string) => value
    ? field.choices.find((choice) => choice.code === value)?.label ?? value
    : "";
  return Array.isArray(field.value) ? field.value.map(label).join(", ") : label(field.value);
}

export default async function CompanyResourceDetailPage({ params }: CompanyResourceDetailPageProps) {
  const { resource, itemId } = await params;
  const [payload, bootstrap] = await Promise.all([getCompanyResourceDetail(resource, itemId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const canEdit = resource === "records" ? Boolean(payload.profile?.access.canManageRecords)
    : resource === "documents" ? Boolean(payload.profile?.access.canManageDocuments) : true;
  const documentLinkAction = linkCompanyDocumentAction.bind(null, Number(itemId));
  const obligationPaymentAction = payCompanyObligationAction.bind(null, Number(itemId));
  const recordType = payload.fields.find((field) => field.name === "record_type")?.value;
  const paymentStatus = payload.fields.find((field) => field.name === "payment_status")?.value;

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{payload.resource.title}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.item.title}</h1>
          <p className="mt-2 text-sm text-slate-600">{["expense-rules", "cost-centers"].includes(resource) ? payload.resource.singular : payload.item.subtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {payload.documentLinking?.downloadUrl ? (
            <Button asChild variant="secondary">
              <a href={payload.documentLinking.downloadUrl} download>
                <Download className="h-4 w-4" />
                {translate(translations, "download", "Download")}
              </a>
            </Button>
          ) : null}
          {payload.documentLinking?.externalUrl ? (
            <Button asChild variant="secondary">
              <a href={payload.documentLinking.externalUrl} target="_blank" rel="noopener noreferrer">
                <Link2 className="h-4 w-4" />
                {translate(translations, "company_qr_open_document_link", "Open document link")}
              </a>
            </Button>
          ) : null}
          {canEdit && !payload.mergedIntoUrl && !payload.isSettlementMovement && !payload.isReimbursementPayment && !payload.isQrWithholding ? <Button asChild>
            <Link href={`/tracker/company/${resource}/${itemId}/edit/`}>
              <Edit className="h-4 w-4" />
              {translate(translations, "edit", "Edit")}
            </Link>
          </Button> : null}
          {resource === "records" && canEdit && !payload.mergedIntoUrl && !payload.isSettlementMovement && !payload.isReimbursementPayment && !payload.isQrWithholding ? (
            <Button asChild variant="secondary">
              <Link href={`/tracker/company/records/add/?repeat=${itemId}`}>
                <Copy className="h-4 w-4" />
                {translate(translations, "company_repeat_movement", "Repeat")}
              </Link>
            </Button>
          ) : null}
          {canEdit && !payload.mergedIntoUrl && !payload.mergedRecords?.length && !payload.isSettlementMovement && !payload.isReimbursementPayment && !payload.isQrWithholding ? <Button asChild variant="danger">
            <Link href={`/tracker/company/${resource}/${itemId}/delete/`}>
              <Trash2 className="h-4 w-4" />
              {translate(translations, "delete", "Delete")}
            </Link>
          </Button> : null}
        </div>
      </section>
      {payload.mergedIntoUrl ? <p className="rounded-md bg-amber-50 p-4 text-sm">
        {translate(translations, "company_duplicate_archived_notice", "This record was reconciled and is retained for audit.")}{" "}
        <Link className="underline" href={payload.mergedIntoUrl}>{translate(translations, "company_duplicate_open_primary", "Open primary record")}</Link>
        {payload.mergeAudit ? <span className="block mt-2">{translate(translations, "company_duplicate_original_status", "Original status")}: {payload.mergeAudit.originalStatus} · {translate(translations, "company_duplicate_reversed", "Balance reversed")}: {payload.mergeAudit.reversedAmount} € {payload.mergeAudit.account} · {payload.mergeAudit.actor} · {payload.mergeAudit.at}</span> : null}
      </p> : null}
      {payload.mergedRecords?.length ? <div className="rounded-md bg-slate-50 p-4 text-sm">
        <strong>{translate(translations, "company_duplicate_linked", "Reconciled records")}</strong>
        {payload.mergedRecords.map((record) => <p key={record.id}><Link className="underline" href={record.url}>#{record.id} · {record.description}</Link></p>)}
      </div> : null}
      {resource === "records" && recordType === "income" && paymentStatus !== "cancelled" && canEdit && !payload.mergedIntoUrl && !payload.isSettlementMovement && !payload.isReimbursementPayment && !payload.isQrWithholding
        ? <CompanyDuplicateReconcileForm id={Number(itemId)} translations={translations} /> : null}
      {canEdit && payload.missingDocumentUrl ? (
        <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
          <p>{translate(translations, "company_missing_file_warning", "No supporting file is attached to this record.")}</p>
          <Link className="mt-2 inline-block font-medium underline" href={payload.missingDocumentUrl}>
            {translate(translations, "company_missing_file_action", "Add supporting file")}
          </Link>
        </div>
      ) : null}
      {payload.attachedDocument ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold">{translate(translations, "company_field_document", "Document")}</h2>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-3 text-sm">
            <Link className="font-medium text-emerald-700 underline" href={payload.attachedDocument.url}>
              {payload.attachedDocument.title}
            </Link>
            {payload.attachedDocument.externalUrl ? (
              <a className="font-medium text-emerald-700 underline" href={payload.attachedDocument.externalUrl} target="_blank" rel="noopener noreferrer">
                {translate(translations, "company_qr_open_document_link", "Open document link")}
              </a>
            ) : null}
            {payload.attachedDocument.downloadUrl ? (
              <a className="font-medium text-emerald-700 underline" href={payload.attachedDocument.downloadUrl} download>
                {translate(translations, "download", "Download")}
              </a>
            ) : null}
          </CardContent>
        </Card>
      ) : null}
      {payload.sourceExpenseUrl ? (
        <Link className="inline-block text-sm font-medium text-emerald-700 underline" href={payload.sourceExpenseUrl}>
          {translate(translations, "company_reimbursement_source", "Open original employee expense")}
        </Link>
      ) : null}
      {payload.sourceRecordUrl ? (
        <Link className="inline-block text-sm font-medium text-emerald-700 underline" href={payload.sourceRecordUrl}>
          {translate(translations, "company_withholding_source", "Open original supplier movement")}
        </Link>
      ) : null}
      {payload.settlementSourceUrl ? (
        <Link className="inline-block text-sm font-medium text-emerald-700 underline" href={payload.settlementSourceUrl}>
          {translate(translations, "company_settlement_source", "Open original movement")}
        </Link>
      ) : null}
      {payload.serviceReceipts?.length ? (
        <Card>
          <CardHeader><h2 className="text-lg font-semibold">{translate(translations, "company_service_linked_notes", "Linked service notes")}</h2></CardHeader>
          <CardContent className="space-y-2">
            {payload.serviceReceipts.map((receipt) => (
              <p key={receipt.id}>
                <Link className="text-sm text-emerald-700 underline" href={`/tracker/company/services/#service-${receipt.serviceId}`}>
                  {receipt.entity} · {receipt.date} · {receipt.amount} €
                </Link>
              </p>
            ))}
          </CardContent>
        </Card>
      ) : null}
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_fields", "Fields")}
          </h2>
        </CardHeader>
        <CardContent className="grid gap-4 md:grid-cols-2">
          {payload.fields.map((field) => (
            <div key={field.name} className="rounded-md border border-slate-200 bg-white px-3 py-2">
              <span className="block text-xs font-medium uppercase tracking-wide text-slate-500">{field.label}</span>
              <span className="mt-1 block break-words text-sm text-slate-950">
                {displayFieldValue(field, translate(translations, "yes", "Yes"), translate(translations, "no", "No"))}
              </span>
            </div>
          ))}
        </CardContent>
      </Card>

      {canEdit && payload.reimbursement ? (
        <Card>
          <CardHeader><h2 className="text-lg font-semibold">{translate(translations, "company_reimbursements", "Employee reimbursement")}</h2></CardHeader>
          <CardContent>
            <CompanyReimbursementForm action={reimburseCompanyExpenseAction.bind(null, Number(itemId))} correctionAction={correctCompanyReimbursementAction.bind(null, Number(itemId))} reimbursement={payload.reimbursement} requestKey={generateUUID()} today={new Date().toISOString().slice(0, 10)} translations={translations} />
          </CardContent>
        </Card>
      ) : null}
      {resource === "records" && payload.audit ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold">{translate(translations, "company_record_history", "Record history")}</h2>
            <p className="text-sm text-slate-500">{translate(translations, "company_record_history_help", "Changes recorded from this feature onward. Older records may not have history.")}</p>
          </CardHeader>
          <CardContent className="space-y-2">
            {payload.settlementSummary ? <>
              <p className="text-sm text-slate-600">{translate(translations, "company_settlement_original_total", "Original total")}: {money(payload.settlementSummary.original)} · {translate(translations, "remaining_label", "Remaining")}: {money(payload.settlementSummary.remaining)}</p>
              {Number(payload.settlementSummary.previouslySettled) > 0 ? <p className="text-sm text-slate-600">{translate(translations, "company_settlement_previous", "Previously paid without installment details")}: {money(payload.settlementSummary.previouslySettled)}</p> : null}
              {payload.settlementSummary.payments.map((payment, index) => (
                <p key={payment.id} className="text-sm">
                  <Link className="font-medium text-emerald-700 underline" href={payment.url}>
                    {translate(translations, "company_bank_installment", "Installment")} {index + 1} · {shortDate(payment.date)} · {money(payment.amount)}{payment.account ? ` · ${payment.account}` : ""}
                  </Link>
                </p>
              ))}
            </> : null}
            {payload.audit.map((entry, index) => (
              <CompanyRecordHistoryEntry key={`${entry.at}-${index}`} entry={entry} translations={translations} />
            ))}
          </CardContent>
        </Card>
      ) : null}

      {resource === "obligations" && payload.payment ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_payment_accounting", "Payment and accounting")}
            </h2>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_tax_obligation_form_subtitle", "Track deadlines, statuses, estimated values and proofs.")}
            </p>
          </CardHeader>
          <CardContent>
            <CompanyObligationPaymentForm
              action={obligationPaymentAction}
              payment={payload.payment}
              translations={translations}
            />
          </CardContent>
        </Card>
      ) : null}

      {resource === "documents" && canEdit && payload.profile?.access.canManageRecords && payload.documentLinking ? (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Link2 className="h-5 w-5 text-slate-500" />
              <h2 className="text-lg font-semibold text-slate-950">
                {translate(translations, "company_link_document", "Link document")}
              </h2>
            </div>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_link_document_help", "Connect this file to an existing company movement or fiscal obligation.")}
            </p>
          </CardHeader>
          <CardContent>
            <CompanyDocumentLinkForm
              action={documentLinkAction}
              linking={payload.documentLinking}
              translations={translations}
            />
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
