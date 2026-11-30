"use client";

import Link from "next/link";
import { useActionState, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { ServiceInvoice, ServiceOptions } from "./page";
import { attachServiceInvoiceDocument, createServiceInvoice, deleteServiceInvoice, receiveServiceInvoice, reconcileServiceInvoice, unlinkServiceInvoicePayment } from "./actions";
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

export function InvoiceReconciliation({ payload, procedures: procedureRows, translations, today, requestKey }: {
  payload: Omit<ServiceOptions, "services" | "employees">; procedures: Array<{ id: number; description: string; patientReference: string; expected: string | null; allocated: string; invoicedPending: string; invoiceReserved: boolean; invoiceTotalReserved: boolean; date: string; counterpartyId: number }>;
  translations: TranslationMap; today: string; requestKey: string;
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
  const [attachment, setAttachment] = useState<"none" | "document" | "link">("none");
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
  const visibleInvoices = payload.invoices.filter((invoice) => {
    if (!normalizedSearch) return true;
    const searchable = normalizeSearch([invoice.counterparty, invoice.reference, invoice.issueDate, invoice.dueDate || "", ...invoice.items.flatMap((item) => [item.date, item.patientReference, item.description])].join(" "));
    return searchable.includes(normalizedSearch);
  });
  const invoicePageCount = Math.max(1, Math.ceil(visibleInvoices.length / invoicePageSize));
  const currentInvoicePage = Math.min(invoicePage, invoicePageCount);
  const pageInvoices = visibleInvoices.slice((currentInvoicePage - 1) * invoicePageSize, currentInvoicePage * invoicePageSize);
  useEffect(() => setInvoicePage(1), [normalizedSearch, invoicePageSize]);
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
    <h2 className="text-xl font-semibold">{t("company_service_invoice_reconcile", "Invoice and reconcile")}</h2>
    <p className="text-sm text-slate-600">{t("company_service_invoice_intro", "Select pending procedures across service dates. Register the invoice first; associate its receipt after payment.")}</p>
    <form action={action} className="space-y-4">
      {state.status === "error" ? <p role="alert" className="rounded bg-rose-50 p-3 text-sm text-rose-700">{state.message}</p> : null}
      <input type="hidden" name="request_key" value={requestKey} />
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
        <Input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={t("company_service_search_placeholder", "Patient reference, date or procedure")} />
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
          <select className={selectClass} value={attachment} onChange={(event) => setAttachment(event.target.value as "none" | "document" | "link")}>
            <option value="none">{t("company_service_no_attachment", "Attach later")}</option>
            <option value="document">{t("company_service_existing_document", "Existing document")}</option>
            <option value="link">{t("company_service_document_link", "Document link")}</option>
          </select>
        </label>
        {attachment === "document" ? <select className={selectClass} name="document_id" value={selectedDocument} onChange={(event) => {
          const id = event.target.value;
          setSelectedDocument(id);
          const document = payload.documents.find((item) => String(item.id) === id);
          if (document?.issueDate) setIssueDate(document.issueDate);
          if (document?.invoiceNumber) setReference(document.invoiceNumber);
          if (document?.extractedTotal) setTotalGross(document.extractedTotal);
        }} required><option value="">{t("company_service_select", "Select")}</option>{payload.documents.map((document) => <option key={document.id} value={document.id}>{document.title}</option>)}</select> : null}
        {attachment === "document" && selectedDocument ? <p className="text-xs text-slate-500">{payload.documents.find((item) => String(item.id) === selectedDocument)?.extractedTotal ? `${t("company_service_document_extracted_total", "Document total detected")}: ${payload.documents.find((item) => String(item.id) === selectedDocument)?.extractedTotal} €` : ""}</p> : null}
        {attachment === "link" ? <Input type="url" name="source_url" placeholder="https://" required /> : null}
        <Link href="/tracker/company/documents/add/" target="_blank" className="text-sm text-emerald-700 underline">{t("company_service_upload_document", "Upload a file to documents")}</Link>
      </div> : null}
      <Button disabled={pending || !Object.keys(selected).length || total === null || withheld === null || withheld >= total}>{t("company_service_register_invoice", "Register invoice")}</Button>
    </form>
    <div className="space-y-3">
      <h3 className="text-lg font-semibold">{t("company_service_invoices", "Invoices")}</h3>
      {visibleInvoices.length ? <>
        {pageInvoices.map((invoice) => <InvoiceRow key={invoice.id} invoice={invoice} payload={payload} translations={translations} today={today} />)}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 py-3 text-sm">
          <span className="text-slate-600">{t("pagination_page", "Page")} {currentInvoicePage} / {invoicePageCount} · {visibleInvoices.length} {t("pagination_items", "items")}</span>
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-2 text-slate-600">{t("pagination_items_per_page", "Items per page")}
              <select value={invoicePageSize} onChange={(event) => setInvoicePageSize(Number(event.target.value))} className={selectClass}>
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

function InvoiceRow({ invoice, payload, translations, today }: { invoice: ServiceInvoice; payload: Omit<ServiceOptions, "services" | "employees">; translations: TranslationMap; today: string }) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [state, action, pending] = useActionState(reconcileServiceInvoice.bind(null, invoice.id), initialMutationState);
  const [receiptState, receiptAction, receiptPending] = useActionState(receiveServiceInvoice.bind(null, invoice.id), initialMutationState);
  const [documentState, documentAction, documentPending] = useActionState(attachServiceInvoiceDocument.bind(null, invoice.id), initialMutationState);
  const [documentMode, setDocumentMode] = useState<"none" | "document" | "link" | "file">(invoice.documentId ? "document" : "none");
  return <article className={`space-y-2 rounded border p-3 text-sm ${invoice.recordId ? "border-slate-200 bg-white" : "border-amber-300 bg-amber-50"}`}>
    <h4 className="font-semibold">{invoice.counterparty} · {invoice.issueDate} · {invoice.reference || `#${invoice.id}`}</h4>
    {invoice.billingMode === "total" ? <p className="text-slate-600">{t("company_service_invoice_total_only", "One total for the selected procedures")}</p> : null}
    <p>{t("company_service_invoice_base", "Amount before VAT")}: {invoice.base} € · {t("company_service_invoice_vat", "VAT amount")}: {invoice.vat} € · {t("company_service_invoice_total", "Invoice total")}: {invoice.total} € · {t("company_service_invoice_withholding", "Withholding amount")}: {invoice.withholding} € · {t("company_service_invoice_net", "Net receipt")}: {invoice.net} €</p>
    <p>{invoice.recordId ? <><span className="font-medium text-emerald-700">{t("company_service_invoice_paid", "Paid")}</span> · {t("company_record_income_payment_date", "Payment date")}: {invoice.paymentDate}{invoice.dueDate ? ` · ${t("company_service_invoice_due_date", "Due")}: ${invoice.dueDate}` : ""} · <Link className="text-emerald-700 underline" href={`/tracker/company/records/${invoice.recordId}/`}>{t("company_service_existing_movement", "Income movement")}</Link></> : <span className="font-medium text-amber-700">{t("company_service_invoice_unpaid", "Unpaid")}{invoice.dueDate ? ` · ${t("company_service_invoice_due_date", "Due")}: ${invoice.dueDate}` : ""}</span>}</p>
    <ul className="text-slate-600">{invoice.items.map((item) => <li key={item.procedureId}>{item.date} · {item.patientReference || t("company_service_no_patient_reference", "No patient reference")} · {item.description}{item.amount === null ? "" : ` · ${item.amount} €`}</li>)}</ul>
    {invoice.documentId ? <Link className="block text-emerald-700 underline" href={`/tracker/company/documents/${invoice.documentId}/`}>{t("company_service_open_document", "Open document")}</Link> : null}
    {payload.canManageDocuments ? <details><summary className="cursor-pointer text-emerald-700">{t("company_service_change_document", "Attach or change document")}</summary>
      <form action={documentAction} className="mt-2 space-y-2">
        {documentState.status === "error" ? <p role="alert" className="text-rose-700">{documentState.message}</p> : null}
        <select className={selectClass} value={documentMode} onChange={(event) => setDocumentMode(event.target.value as "none" | "document" | "link" | "file")}>
          <option value="none">{t("company_service_no_attachment", "Attach later")}</option>
          <option value="document">{t("company_service_existing_document", "Existing document")}</option>
          <option value="link">{t("company_service_document_link", "Document link")}</option>
          <option value="file">{t("company_service_document_file", "Upload a file")}</option>
        </select>
        {documentMode === "document" ? <select className={selectClass} name="document_id" defaultValue={invoice.documentId || ""} required><option value="">{t("company_service_select", "Select")}</option>{payload.documents.map((document) => <option key={document.id} value={document.id}>{document.title}</option>)}</select> : null}
        {documentMode === "link" ? <Input type="url" name="source_url" placeholder="https://" required /> : null}
        {documentMode === "file" ? <Input type="file" name="document_file" required /> : null}
        <Button size="sm" disabled={documentPending}>{t("company_service_save", "Save")}</Button>
      </form></details> : null}
    {!invoice.recordId ? <>
    <details>
    <summary className="cursor-pointer rounded-md bg-emerald-50 px-3 py-2 font-medium text-emerald-800">{t("company_service_mark_received", "Mark as received")}</summary>
    <form action={receiptAction} className="mt-2 space-y-2">
      {receiptState.status === "error" ? <p role="alert" className="text-rose-700">{receiptState.message}</p> : null}
      <p>{t("company_service_direct_receipt_help", "Register the net amount received in the selected account. Tax amounts must match the configured rates.")}</p>
      <div className="grid gap-2 sm:grid-cols-3">
        <label>{t("company_record_income_payment_date", "Payment date")}<Input type="date" name="payment_date" max={today} defaultValue={today} required /></label>
        <label>{t("company_record_income_bank_account", "Account")}<select className={selectClass} name="bank_account" defaultValue="" required><option value="">{t("company_service_select", "Select")}</option>{payload.accounts.map((account) => <option key={account.id} value={account.id}>{account.label}</option>)}</select></label>
        <label>{t("company_field_service_kind", "Service type")}<select className={selectClass} name="service_kind" defaultValue="" required><option value="">{t("company_service_select", "Select")}</option>{payload.fiscalOptions.serviceKinds.filter((kind) => kind.code).map((kind) => <option key={kind.code} value={kind.code}>{kind.label}</option>)}</select></label>
      </div>
      <Button size="sm" disabled={receiptPending}>{t("company_service_confirm_received", "Confirm receipt and create movement")}</Button>
    </form>
    </details>
    <details><summary className="cursor-pointer text-sm text-emerald-700">{t("company_service_link_existing_receipt", "Associate an existing movement")}</summary><form action={action} className="mt-2 space-y-2">
      {state.status === "error" ? <p role="alert" className="text-rose-700">{state.message}</p> : null}
      <p>{t("company_service_invoice_payment_help", "Once paid, associate an existing income movement with the same gross total, VAT and withholding. You can scan the invoice or create a movement using the existing fiscal settings.")}</p>
      <div className="flex flex-wrap gap-3"><Link href="/tracker/company/records/scan/" target="_blank" className="text-emerald-700 underline">{t("company_scan_invoice", "Scan invoice")}</Link><Link href="/tracker/company/records/add/" target="_blank" className="text-emerald-700 underline">{t("company_service_create_movement", "Create a new income movement")}</Link></div>
      <p className="text-xs text-slate-500">{t("company_service_reload_options", "After creating a movement or document, reload this page to select it.")}</p>
      <select className={selectClass} name="record_id" defaultValue="" required><option value="">{t("company_service_select", "Select")}</option>{payload.availableRecords.filter((record) => record.paymentDate && (!record.counterpartyId || record.counterpartyId === invoice.counterpartyId) && record.available === invoice.net && record.available === record.total).map((record) => <option key={record.id} value={record.id}>{record.date} · {record.description} · {record.total} €</option>)}</select>
      <Button size="sm" disabled={pending}>{t("company_service_link_receipt", "Associate receipt")}</Button>
    </form></details></> : <ConfirmButton action={unlinkServiceInvoicePayment.bind(null, invoice.id)} label={t("company_service_unlink_receipt", "Remove receipt association")} confirmLabel={t("company_service_confirm", "I understand and confirm")} message={t("company_service_unlink_receipt_help", "The movement and bank balance remain unchanged; the invoice becomes pending again.")} />}
    {!invoice.recordId ? <ConfirmButton action={deleteServiceInvoice.bind(null, invoice.id)} label={t("company_service_remove_invoice", "Remove invoice registration")} confirmLabel={t("company_service_confirm", "I understand and confirm")} message={t("company_service_remove_invoice_help", "The procedures become available again. The attached document is kept.")} /> : null}
  </article>;
}
