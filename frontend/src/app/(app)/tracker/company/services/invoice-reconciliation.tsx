"use client";

import Link from "next/link";
import { useActionState, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { ServiceInvoice, ServiceOptions } from "./page";
import { ServiceInvoiceReceiveForm } from "./service-invoice-receive-form";
import { attachServiceInvoiceDocument, createServiceInvoice, deleteServiceInvoice, receiveServiceInvoice, unlinkServiceInvoicePayment } from "./actions";
import { ConfirmButton } from "./service-forms";

const selectClass = "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm";

function normalizeSearch(value: string) {
  return value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLocaleLowerCase();
}

function cents(value: string) {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value);
  return match ? BigInt(match[1]) * BigInt(100) + BigInt((match[2] || "").padEnd(2, "0")) : null;
}

function amount(value: bigint) {
  return `${value / BigInt(100)}.${String(value % BigInt(100)).padStart(2, "0")}`;
}

function percentAmount(base: bigint | null, rate: string, manual: string) {
  if (rate === "manual") return cents(manual);
  const rateUnits = cents(rate);
  return base === null || rateUnits === null ? null : (base * rateUnits + BigInt(5000)) / BigInt(10000);
}

function baseFromGross(gross: string, rate: string) {
  const grossCents = cents(gross);
  const rateUnits = cents(rate);
  if (grossCents === null || rateUnits === null) return "";
  const denominator = BigInt(10000) + rateUnits;
  return amount((grossCents * BigInt(10000) + denominator / BigInt(2)) / denominator);
}

export function InvoiceReconciliation({ payload, procedures: procedureRows, translations, today, requestKey, view = "invoice" }: {
  payload: Omit<ServiceOptions, "services" | "employees">; procedures: Array<{ id: number; description: string; patientReference: string; expected: string | null; allocated: string; invoicedPending: string; invoiceReserved: boolean; invoiceTotalReserved: boolean; date: string; counterpartyId: number }>;
  translations: TranslationMap; today: string; requestKey: string; view?: "invoice" | "receive";
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [state, action, pending] = useActionState(createServiceInvoice, initialMutationState);
  const [entity, setEntity] = useState("");
  const [date, setDate] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Record<number, string>>({});
  const [billingMode, setBillingMode] = useState<"itemized" | "total">("itemized");
  const [totalGross, setTotalGross] = useState("");
  const [issueDate, setIssueDate] = useState(today);
  const [reference, setReference] = useState("");
  const [selectedDocument, setSelectedDocument] = useState("");
  const [invoicePage, setInvoicePage] = useState(1);
  const [invoicePageSize, setInvoicePageSize] = useState(5);
  const [initialStatus, setInitialStatus] = useState<"unpaid" | "paid">("unpaid");
  const [attachment, setAttachment] = useState<"none" | "document">("none");
  const [vatRate, setVatRate] = useState(payload.fiscalOptions.defaultVatRate);
  const [withholdingRate, setWithholdingRate] = useState("0.00");
  const [manualVat, setManualVat] = useState("0.00");
  const [manualWithholding, setManualWithholding] = useState("0.00");
  const normalizedSearch = normalizeSearch(search.trim());
  const procedures = procedureRows.filter((procedure) => String(procedure.counterpartyId) === entity)
    .filter((procedure) => {
      if (procedure.invoiceTotalReserved) return false;
      if (procedure.expected === null) return !procedure.invoiceReserved;
      const expected = cents(procedure.expected);
      return expected !== null && expected > (cents(procedure.allocated) ?? BigInt(0)) + (cents(procedure.invoicedPending) ?? BigInt(0));
    });
  const dates = [...new Set(procedures.map((procedure) => procedure.date))].sort().reverse();
  const visibleProcedures = procedures.filter((procedure) => {
    return (!date || procedure.date === date) && (!normalizedSearch || normalizeSearch(`${procedure.patientReference} ${procedure.description} ${procedure.date}`).includes(normalizedSearch));
  });
  const visibleInvoices = payload.invoices.filter((invoice) => view === "invoice" || invoice.paymentStatus !== "paid").filter((invoice) => {
    if (!normalizedSearch) return true;
    const searchable = normalizeSearch([invoice.counterparty, invoice.reference, invoice.issueDate, invoice.dueDate || "", ...invoice.items.flatMap((item) => [item.date, item.patientReference, item.description])].join(" "));
    return searchable.includes(normalizedSearch);
  });
  const invoicePageCount = Math.max(1, Math.ceil(visibleInvoices.length / invoicePageSize));
  const currentInvoicePage = Math.min(invoicePage, invoicePageCount);
  const pageInvoices = visibleInvoices.slice((currentInvoicePage - 1) * invoicePageSize, currentInvoicePage * invoicePageSize);
  const itemizedBase = Object.values(selected).reduce<bigint | null>((sum, value) => {
    const parsed = cents(value);
    return sum === null || parsed === null ? null : sum + parsed;
  }, BigInt(0));
  const grossCents = cents(totalGross);
  const manualVatCents = cents(manualVat);
  const totalOnlyBase = billingMode === "total"
    ? vatRate === "manual"
      ? grossCents !== null && manualVatCents !== null && grossCents >= manualVatCents ? grossCents - manualVatCents : null
      : cents(baseFromGross(totalGross, vatRate))
    : null;
  const base = billingMode === "total" ? totalOnlyBase : itemizedBase;
  const vat = percentAmount(base, vatRate, manualVat);
  const withheld = percentAmount(base, withholdingRate, manualWithholding);
  const total = base === null || vat === null ? null : base + vat;
  return <section id="service-invoices" className="space-y-4 rounded-md border border-emerald-200 bg-white p-4">
    <h2 className="text-xl font-semibold">{view === "receive" ? "Recebimentos pendentes" : t("company_service_invoice_reconcile", "Invoice and reconcile")}</h2>
    <p className="text-sm text-slate-600">{view === "receive" ? "Registe pagamentos totais ou parciais. Cada recebimento cria ou associa um movimento." : t("company_service_invoice_intro", "Select pending procedures across service dates. Register the invoice first; associate its receipt after payment.")}</p>
    {view === "receive" ? <label className="block space-y-1 text-sm">{t("company_service_search", "Search by patient reference, date or procedure")}
      <Input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setInvoicePage(1); }} placeholder={t("company_service_search_placeholder", "Patient reference, date or procedure")} />
    </label> : <form action={action} className="space-y-4">
      {state.status === "error" ? <p role="alert" className="rounded bg-rose-50 p-3 text-sm text-rose-700">{state.message}</p> : null}
      <input type="hidden" name="request_key" value={requestKey} />
      <input type="hidden" name="next" value={initialStatus === "paid" ? "/tracker/company/bank-reconciliation/?flow=service" : "/tracker/company/services/receipts/?invoice_created=1"} />
      <input type="hidden" name="billing_mode" value={billingMode} />
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">{t("company_service_entity", "Entity")}
          <select className={selectClass} name="counterparty" value={entity} required onChange={(event) => { setEntity(event.target.value); setDate(""); setSelected({}); }}>
            <option value="">{t("company_service_select", "Select")}</option>
            {payload.counterparties.map((counterparty) => <option key={counterparty.id} value={counterparty.id}>{counterparty.name}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-sm">{t("company_service_filter_date", "Filter service date")}
          <select className={selectClass} value={date} onChange={(event) => setDate(event.target.value)}>
            <option value="">{t("company_service_all_dates", "All dates")}</option>
            {dates.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
      </div>
      <p className="text-sm text-slate-600">{t("company_service_invoice_selection_help", "Selections are kept when changing dates. Enter the amount before VAT for each selected procedure.")}</p>
      <label className="block space-y-1 text-sm">{t("company_service_invoice_amount_mode", "Invoice amount entry")}
        <select className={selectClass} value={billingMode} onChange={(event) => setBillingMode(event.target.value as "itemized" | "total")}>
          <option value="itemized">{t("company_service_invoice_itemized", "Enter an amount for each procedure")}</option>
          <option value="total">{t("company_service_invoice_total_only", "Enter one total for the selected procedures")}</option>
        </select>
      </label>
      <label className="block space-y-1 text-sm">{t("company_service_search", "Search by patient reference, date or procedure")}
        <Input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setInvoicePage(1); }} placeholder={t("company_service_search_placeholder", "Patient reference, date or procedure")} />
      </label>
      {entity && !procedures.length ? <p className="text-sm text-slate-500">{t("company_service_no_pending_procedures", "No procedures available for invoicing.")}</p> : null}
      <div className="max-h-96 space-y-2 overflow-auto">
        {visibleProcedures.map((procedure) => {
          const checked = Object.hasOwn(selected, procedure.id);
          const remainder = procedure.expected === null ? "" : amount((cents(procedure.expected) ?? BigInt(0)) - (cents(procedure.allocated) ?? BigInt(0)) - (cents(procedure.invoicedPending) ?? BigInt(0)));
          return <div key={procedure.id} className="grid gap-2 rounded border border-slate-200 p-3 sm:grid-cols-[1fr_10rem]">
            <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={checked} onChange={(event) => {
              const next = { ...selected };
              if (event.target.checked) next[procedure.id] = remainder;
              else delete next[procedure.id];
              setSelected(next);
            }} /><span>{procedure.date} · {procedure.patientReference || t("company_service_no_patient_reference", "No patient reference")} · {procedure.description}<br />
              <span className="text-slate-500">{t("company_service_allocated", "Allocated")}: {procedure.allocated} € · {t("company_service_invoiced_pending", "Invoiced, awaiting payment")}: {procedure.invoicedPending} €</span></span></label>
            {checked && billingMode === "itemized" ? <Input type="number" min="0.01" step="0.01" max={remainder || "9999999999.99"} value={selected[procedure.id]} required onChange={(event) => setSelected({ ...selected, [procedure.id]: event.target.value })} aria-label={`${procedure.description} — ${t("company_service_invoice_item_amount", "Invoice amount")}`} /> : null}
          </div>;
        })}
      </div>
      {Object.entries(selected).map(([id, value]) => <span key={id}><input type="hidden" name="procedure_id" value={id} />{billingMode === "itemized" ? <input type="hidden" name="item_amount" value={value} /> : null}</span>)}
      {billingMode === "total" ? <>
        <label className="block space-y-1 text-sm">{t("company_service_invoice_total", "Invoice total, including VAT")}<Input type="number" min="0.01" step="0.01" name="total_gross" value={totalGross} onChange={(event) => setTotalGross(event.target.value)} required /></label>
        <input type="hidden" name="base_amount" value={base === null ? "" : amount(base)} />
      </> : null}
      <p className="text-sm font-medium">{t("company_service_selected", "Selected")}: {Object.keys(selected).length} · {t("company_service_invoice_base", "Amount before VAT")}: {base === null ? "—" : `${amount(base)} €`}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">{t("company_service_invoice_date", "Invoice date")}<Input type="date" name="issue_date" value={issueDate} onChange={(event) => setIssueDate(event.target.value)} required /></label>
        <label className="space-y-1 text-sm">{t("company_service_invoice_due_date", "Payment due date")}<Input type="date" name="due_date" /></label>
        <label className="space-y-1 text-sm">{t("company_service_invoice_reference", "Invoice reference")}<Input name="reference" value={reference} onChange={(event) => setReference(event.target.value)} maxLength={180} /></label>
        <label className="space-y-1 text-sm">{t("company_service_invoice_status", "Payment status")}
          <select className={selectClass} name="initial_status" value={initialStatus} onChange={(event) => setInitialStatus(event.target.value as "unpaid" | "paid")}>
            <option value="unpaid">{t("company_service_invoice_unpaid", "Unpaid")}</option>
            <option value="paid">{t("company_service_invoice_paid", "Paid")}</option>
          </select>
        </label>
      </div>
      {initialStatus === "paid" ? <div className="grid gap-3 rounded-md border border-emerald-200 bg-emerald-50 p-3 sm:grid-cols-3">
        <label className="space-y-1 text-sm">{t("company_record_income_payment_date", "Payment date")}<Input type="date" name="payment_date" max={today} defaultValue={today} required /></label>
        <label className="space-y-1 text-sm">{t("company_record_income_bank_account", "Account")}
          <select className={selectClass} name="payment_bank_account" defaultValue="" required><option value="">{t("company_service_select", "Select")}</option>{payload.accounts.map((account) => <option key={account.id} value={account.id}>{account.label}</option>)}</select>
        </label>
        <label className="space-y-1 text-sm">{t("company_field_service_kind", "Service type")}
          <select className={selectClass} name="payment_service_kind" defaultValue="" required><option value="">{t("company_service_select", "Select")}</option>{payload.fiscalOptions.serviceKinds.filter((kind) => kind.code).map((kind) => <option key={kind.code} value={kind.code}>{kind.label}</option>)}</select>
        </label>
      </div> : null}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">{t("company_service_invoice_vat_rate", "VAT rate")}
          <select className={selectClass} value={vatRate} onChange={(event) => setVatRate(event.target.value)}>
            {payload.fiscalOptions.vatRates.map((rate) => <option key={rate.code} value={rate.code}>{rate.label}</option>)}
            <option value="manual">{t("company_service_tax_manual", "Enter amount manually")}</option>
          </select>
        </label>
        <label className="space-y-1 text-sm">{t("company_service_invoice_withholding_rate", "Withholding rate")}
          <select className={selectClass} value={withholdingRate} onChange={(event) => setWithholdingRate(event.target.value)}>
            {payload.fiscalOptions.withholdingRates.map((rate) => <option key={rate.code} value={rate.code}>{rate.label}</option>)}
            <option value="manual">{t("company_service_tax_manual", "Enter amount manually")}</option>
          </select>
        </label>
        {vatRate === "manual" ? <label className="space-y-1 text-sm">{t("company_service_invoice_vat", "VAT amount")}<Input type="number" min="0" step="0.01" value={manualVat} onChange={(event) => setManualVat(event.target.value)} required /></label> : null}
        {withholdingRate === "manual" ? <label className="space-y-1 text-sm">{t("company_service_invoice_withholding", "Withholding amount")}<Input type="number" min="0" step="0.01" value={manualWithholding} onChange={(event) => setManualWithholding(event.target.value)} required /></label> : null}
      </div>
      <input type="hidden" name="vat_amount" value={vat === null ? "" : amount(vat)} />
      <input type="hidden" name="withholding_amount" value={withheld === null ? "" : amount(withheld)} />
      <p className="text-sm">{t("company_service_invoice_vat", "VAT amount")}: {vat === null ? "—" : `${amount(vat)} €`} · {t("company_service_invoice_withholding", "Withholding amount")}: {withheld === null ? "—" : `${amount(withheld)} €`} · {t("company_service_invoice_total", "Invoice total")}: {total === null ? "—" : `${amount(total)} €`} · {t("company_service_invoice_net", "Net receipt")}: {total !== null && withheld !== null && withheld < total ? `${amount(total - withheld)} €` : "—"}</p>
      {payload.canManageDocuments ? <div className="space-y-2">
        <label className="block space-y-1 text-sm">{t("company_service_invoice_attachment", "Invoice document (optional)")}
          <select className={selectClass} value={attachment} onChange={(event) => setAttachment(event.target.value as "none" | "document")}>
            <option value="none">{t("company_service_no_attachment", "Attach later")}</option>
            <option value="document">{t("company_service_existing_document", "Existing document")}</option>
                      </select>
        </label>
        {attachment === "document" ? <select className={selectClass} name="document_id" value={selectedDocument} onChange={(event) => {
          const id = event.target.value;
          setSelectedDocument(id);
          const document = payload.documents.find((item) => String(item.id) === id);
          if (document?.issueDate) setIssueDate(document.issueDate);
          if (document?.invoiceNumber) setReference(document.invoiceNumber);
          if (document?.extractedTotal) setTotalGross(document.extractedTotal);
          if (document?.extractedVat !== null && document?.extractedVat !== undefined) {
            setVatRate("manual");
            setManualVat(document.extractedVat);
          }
          if (document?.extractedWithholding !== null && document?.extractedWithholding !== undefined) {
            setWithholdingRate("manual");
            setManualWithholding(document.extractedWithholding);
          }
        }} required><option value="">{t("company_service_select", "Select")}</option>{payload.documents.map((document) => <option key={document.id} value={document.id}>{document.title}</option>)}</select> : null}
        {attachment === "document" && selectedDocument ? <p className="text-xs text-slate-500">{payload.documents.find((item) => String(item.id) === selectedDocument)?.extractedTotal ? `${t("company_service_document_extracted_total", "Document total detected")}: ${payload.documents.find((item) => String(item.id) === selectedDocument)?.extractedTotal} €` : ""}</p> : null}        <Link href="/tracker/company/documents/add/" target="_blank" className="text-sm text-emerald-700 underline">{t("company_service_upload_document", "Upload a file to documents")}</Link>
      </div> : null}
      <Button disabled={pending || !Object.keys(selected).length || total === null || withheld === null || withheld >= total}>{t("company_service_register_invoice", "Register invoice")}</Button>
    </form>}
    <div className="space-y-3">
      <h3 className="text-lg font-semibold">{t("company_service_invoices", "Invoices")}</h3>
      {visibleInvoices.length ? <>
        {pageInvoices.map((invoice) => <InvoiceRow key={invoice.id} invoice={invoice} payload={payload} translations={translations} today={today} allowReceipt={view === "receive"} />)}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 py-3 text-sm">
          <span className="text-slate-600">{t("pagination_page", "Page")} {currentInvoicePage} / {invoicePageCount} · {visibleInvoices.length} {t("pagination_items", "items")}</span>
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-2 text-slate-600">{t("pagination_items_per_page", "Items per page")}
              <select value={invoicePageSize} onChange={(event) => { setInvoicePageSize(Number(event.target.value)); setInvoicePage(1); }} className={selectClass}>
                {[5, 10, 20, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}
              </select>
            </label>
            <Button type="button" size="sm" variant="secondary" disabled={currentInvoicePage <= 1} onClick={() => setInvoicePage(currentInvoicePage - 1)}>{t("previous", "Previous")}</Button>
            <Button type="button" size="sm" variant="secondary" disabled={currentInvoicePage >= invoicePageCount} onClick={() => setInvoicePage(currentInvoicePage + 1)}>{t("next", "Next")}</Button>
          </div>
        </div>
      </> : <p className="text-sm text-slate-500">{normalizedSearch ? t("company_service_search_empty", "No matching invoices or procedures.") : t("company_service_no_invoices", "No invoices registered yet.")}</p>}
    </div>
  </section>;
}

function InvoiceRow({ invoice, payload, translations, today, allowReceipt }: { invoice: ServiceInvoice; payload: Omit<ServiceOptions, "services" | "employees">; translations: TranslationMap; today: string; allowReceipt: boolean }) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [documentState, documentAction, documentPending] = useActionState(attachServiceInvoiceDocument.bind(null, invoice.id), initialMutationState);
  const [documentMode, setDocumentMode] = useState<"none" | "document">(invoice.documentId ? "document" : "none");
  
  return <article className={`space-y-3 rounded border p-4 text-sm ${invoice.paymentStatus === "paid" ? "border-slate-200 bg-white" : "border-amber-300 bg-amber-50/40"}`}>
    <div className="flex items-start justify-between gap-4">
      <div className="flex-1">
        <h4 className="font-semibold">{invoice.reference || `#${invoice.id}`}</h4>
        <p className="text-xs text-slate-600">{invoice.counterparty} · {invoice.issueDate}</p>
      </div>
      <div className="text-right">
        <p className="text-lg font-semibold">{invoice.paymentStatus === "partial" && invoice.remaining === null ? t("company_service_unknown", "Unknown") : `${invoice.paymentStatus === "partial" ? invoice.remaining : invoice.net} €`}</p>
        <p className="text-xs">{invoice.paymentStatus === "unpaid" ? <span className="text-amber-700 font-medium">{t("company_service_invoice_unpaid", "Unpaid")}{invoice.dueDate ? ` · ${t("company_service_invoice_due_date", "Due")}: ${invoice.dueDate}` : ""}</span> : invoice.paymentStatus === "partial" ? <span className="text-blue-700 font-medium">{t("company_service_invoice_partial", "Partially received")} · {t("company_service_invoice_received", "Received")}: {invoice.received === null ? t("company_service_unknown", "Unknown") : `${invoice.received} €`} {invoice.bankAccountLabel ? `· ${invoice.bankAccountLabel}` : ""}</span> : <span className="text-emerald-700 font-medium">{t("company_service_invoice_paid", "Paid")}{invoice.paymentDate ? ` · ${invoice.paymentDate}` : ""}{invoice.bankAccountLabel ? ` · ${invoice.bankAccountLabel}` : ""}</span>}</p>
      </div>
    </div>

    {allowReceipt && invoice.paymentStatus !== "paid" ? (
      <div className="rounded-lg bg-white/50 p-3">
        <ServiceInvoiceReceiveForm
          invoice={invoice}
          accounts={payload.accounts}
          today={today}
          translations={translations}
        />
      </div>
    ) : null}

    {payload.canManageDocuments && invoice.paymentStatus !== "paid" ? (
      <details className="text-xs">
        <summary className="cursor-pointer text-emerald-700 hover:underline">{invoice.documentId ? t("company_service_change_document", "Change document") : t("company_service_attach_document", "Attach document")}</summary>
        <form action={documentAction} className="mt-2 space-y-2">
          {documentState.status === "error" ? <p role="alert" className="text-rose-700">{documentState.message}</p> : null}
          <select className={selectClass} value={documentMode} onChange={(event) => setDocumentMode(event.target.value as "none" | "document")}>
            <option value="none">{t("company_service_no_attachment", "Attach later")}</option>
            <option value="document">{t("company_service_existing_document", "Existing document")}</option>
          </select>
          {documentMode === "document" ? <select className={selectClass} name="document_id" defaultValue={invoice.documentId || ""} required><option value="">{t("company_service_select", "Select")}</option>{payload.documents.map((document) => <option key={document.id} value={document.id}>{document.title}</option>)}</select> : null}
          <Button size="sm" disabled={documentPending}>{t("company_service_save", "Save")}</Button>
        </form>
      </details>
    ) : invoice.documentId ? (
      <p className="text-xs"><Link className="text-emerald-700 underline" href={`/tracker/company/documents/${invoice.documentId}/`}>{t("company_service_open_document", "Open document")}</Link></p>
    ) : null}

    {invoice.recordId ? <p className="text-xs"><Link className="text-emerald-700 underline" href={`/tracker/company/records/${invoice.recordId}/`}>{t("company_service_existing_movement", "Income movement")}</Link></p> : null}

    {invoice.paymentStatus === "paid" && !(invoice.documentId && invoice.recordDocumentId === invoice.documentId) ? <ConfirmButton action={unlinkServiceInvoicePayment.bind(null, invoice.id)} label={t("company_service_unlink_receipt", "Remove receipt association")} confirmLabel={t("company_service_confirm", "I understand and confirm")} message={t("company_service_unlink_receipt_help", "The movement and bank balance remain unchanged; the invoice becomes pending again.")} /> : null}

    {invoice.paymentStatus === "unpaid" ? <ConfirmButton action={deleteServiceInvoice.bind(null, invoice.id)} label={t("company_service_remove_invoice", "Remove invoice registration")} confirmLabel={t("company_service_confirm", "I understand and confirm")} message={t("company_service_remove_invoice_help", "The procedures become available again. The attached document is kept.")} /> : null}
  </article>;
}
