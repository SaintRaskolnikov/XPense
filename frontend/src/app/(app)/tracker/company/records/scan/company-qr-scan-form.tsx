"use client";

import Script from "next/script";
import Link from "next/link";
import { useActionState, useEffect, useRef, useState } from "react";
import { Camera, Check, QrCode, Sparkles, Square, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { scanCompanyReceiptAction } from "@/app/(app)/tracker/company/company-actions";
import { initialMutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { Choice } from "@/types/xpense";

type ScannerInstance = {
  start: (
    cameraConfig: { facingMode: string },
    scanConfig: { fps: number; qrbox?: { width: number; height: number } },
    onSuccess: (decodedText: string) => void,
    onFailure?: () => void,
  ) => Promise<void>;
  stop: () => Promise<void>;
  clear: () => Promise<void>;
};

declare global {
  interface Window {
    Html5Qrcode?: new (elementId: string) => ScannerInstance;
  }
}

type ParsedQr = {
  supplier: string;
  buyer: string;
  invoiceNumber: string;
  atcud: string;
  issueDate: string;
  baseAmount: number | null;
  vatAmount: number | null;
  totalAmount: number | null;
  withholdingAmount: number | null;
  supplierAmount: number | null;
  paymentMethodCode: string;
  paymentIban: string;
  paymentAmount: number | null;
  documentType: string;
  documentStatus: string;
};

type CompanyQrScanFormProps = {
  translations?: TranslationMap;
  projectId?: string;
  companyNipc: string;
  today: string;
  employees: Choice[];
  accounts: Choice[];
};

function parseDecimal(value: string | undefined) {
  if (!value) {
    return null;
  }
  const normalized = value.trim().replace(",", ".");
  if (!/^-?\d+(?:\.\d+)?$/.test(normalized)) {
    return null;
  }
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

function money(value: number | null) {
  if (value === null || Number.isNaN(value)) {
    return "-";
  }
  return new Intl.NumberFormat("en", { style: "currency", currency: "EUR" }).format(value);
}

function parseFiscalQr(rawPayload: string): ParsedQr {
  const fields: Record<string, string> = {};
  rawPayload.split("*").forEach((chunk) => {
    const separator = chunk.indexOf(":");
    if (separator <= 0) {
      return;
    }
    const code = chunk.slice(0, separator).trim();
    const value = chunk.slice(separator + 1).trim();
    if (code && value) {
      fields[code] = value;
    }
  });

  const vatAmount = parseDecimal(fields.N) ?? parseDecimal(fields.I8) ?? parseDecimal(fields.I6) ?? parseDecimal(fields.I4) ?? 0;
  const baseAmount = parseDecimal(fields.I7) ?? parseDecimal(fields.I5) ?? parseDecimal(fields.I3) ?? parseDecimal(fields.I2);
  const totalAmount = parseDecimal(fields.O) ?? parseDecimal(fields.T);
  const withholdingAmount = fields.P ? parseDecimal(fields.P) : 0;
  const supplierAmount = totalAmount !== null && withholdingAmount !== null ? totalAmount - withholdingAmount : null;
  const fallbackBase = totalAmount !== null ? totalAmount - vatAmount : null;
  const rawDate = fields.F || "";
  const issueDate = rawDate.length === 8 ? `${rawDate.slice(0, 4)}-${rawDate.slice(4, 6)}-${rawDate.slice(6, 8)}` : "";
  const paymentParts = (fields.S || "").split(";").map((part) => part.trim());

  return {
    supplier: fields.A || "-",
    buyer: fields.B || "-",
    invoiceNumber: fields.G || "-",
    atcud: fields.H || "",
    issueDate: issueDate || "-",
    baseAmount: baseAmount ?? fallbackBase,
    vatAmount,
    totalAmount,
    withholdingAmount,
    supplierAmount,
    paymentMethodCode: paymentParts[0] || "",
    paymentIban: paymentParts[1] || "",
    paymentAmount: parseDecimal(paymentParts[2]),
    documentType: fields.D || "",
    documentStatus: fields.E || "",
  };
}

function normalizeNipc(value: string) {
  const normalized = value.replace(/\s+/g, "").toUpperCase().replace(/^PT/, "");
  return /^[0-9]{9}$/.test(normalized) ? normalized : "";
}

export function CompanyQrScanForm({ translations, projectId, companyNipc, employees, accounts, today }: CompanyQrScanFormProps) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [state, formAction, pending] = useActionState(scanCompanyReceiptAction, initialMutationState);
  const scannerRef = useRef<ScannerInstance | null>(null);
  const mountedRef = useRef(false);
  const startingRef = useRef(false);
  const [active, setActive] = useState(false);
  const [starting, setStarting] = useState(false);
  const [cameraVisible, setCameraVisible] = useState(false);
  const [scannerLibraryRequested, setScannerLibraryRequested] = useState(false);
  const [payload, setPayload] = useState("");
  const [manualPayload, setManualPayload] = useState("");
  const [parsed, setParsed] = useState<ParsedQr | null>(null);
  const [status, setStatus] = useState(() => t("company_qr_camera_off", "Camera is off."));
  const [payer, setPayer] = useState("");
  const [direction, setDirection] = useState<"received" | "issued">("received");
  const [creationMode, setCreationMode] = useState<"document_only" | "document_and_record">("document_and_record");
  const [issuedPaymentStatus, setIssuedPaymentStatus] = useState<"unpaid" | "paid">("unpaid");
  const [paymentDate, setPaymentDate] = useState(today);
  const [attachmentMode, setAttachmentMode] = useState<"link" | "file" | "photo">("file");
  const companyId = normalizeNipc(companyNipc);
  const ownInvoice = Boolean(companyId && parsed && companyId === normalizeNipc(parsed.supplier));
  const effectiveDirection = ownInvoice ? "issued" : direction;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      const scanner = scannerRef.current;
      if (scanner && !startingRef.current) {
        scannerRef.current = null;
        void scanner.stop().then(() => scanner.clear()).catch((error: unknown) => {
          console.error("Could not release the QR camera:", error);
        });
      }
    };
  }, []);

  async function stopScanner(nextStatus = t("company_qr_camera_stopped", "Camera stopped.")) {
    const scanner = scannerRef.current;
    if (!scanner) {
      setActive(false);
      setStarting(false);
      setCameraVisible(false);
      return;
    }
    try {
      await scanner.stop();
      await scanner.clear();
    } catch (error) {
      console.error("Could not stop the QR camera:", error);
      setStatus(t("company_qr_stop_failed", "Unable to stop the camera. Please close or reload this page."));
      return;
    }
    scannerRef.current = null;
    setActive(false);
    setStarting(false);
    setCameraVisible(false);
    setStatus(nextStatus);
  }

  function capturePayload(rawPayload: string) {
    const nextPayload = rawPayload.trim();
    if (!nextPayload) {
      setStatus(t("company_qr_empty_payload", "Scan or paste the QR first."));
      return;
    }
    setPayload(nextPayload);
    setManualPayload(nextPayload);
    const nextParsed = parseFiscalQr(nextPayload);
    if (companyId && companyId === normalizeNipc(nextParsed.supplier)) {
      setPayer((current) => current.startsWith("employee:") ? "" : current);
    }
    setParsed(nextParsed);
    setStatus(t("company_qr_payload_captured", "QR captured. Now photograph the receipt."));
  }

  async function startScanner() {
    if (active || starting || scannerRef.current) {
      return;
    }
    if (!window.Html5Qrcode) {
      setScannerLibraryRequested(true);
      setStatus(t("loading", "Loading..."));
      return;
    }
    setCameraVisible(true);
    setStarting(true);
    startingRef.current = true;
    setStatus(t("company_qr_requesting_camera", "Requesting camera access..."));
    try {
      await new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve()));
      const scanner = new window.Html5Qrcode("company-qr-reader");
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: "environment" },
        { fps: 10 },
        (decodedText) => {
          capturePayload(decodedText);
          void stopScanner(t("company_qr_payload_captured", "QR captured. Now photograph the receipt."));
        },
        () => {},
      );
      if (!mountedRef.current) {
        await scanner.stop();
        await scanner.clear();
        scannerRef.current = null;
        return;
      }
      setActive(true);
      startingRef.current = false;
      if (mountedRef.current) setStarting(false);
      setStatus(t("company_qr_camera_active", "Camera active. Point it at the invoice QR."));
    } catch (error) {
      console.error("Could not start the QR camera:", error);
      const scanner = scannerRef.current;
      if (scanner) {
        try {
          await scanner.clear();
        } catch (clearError) {
          console.error("Could not clear the QR reader:", clearError);
        }
      }
      scannerRef.current = null;
      setStarting(false);
      setCameraVisible(false);
      setStatus(t("company_qr_camera_failed", "Camera access failed. You can paste the QR payload."));
    }
  }

  return (
    <form action={formAction} className="space-y-5">
      {scannerLibraryRequested ? (
        <Script
          src="https://unpkg.com/html5-qrcode"
          strategy="afterInteractive"
          onReady={() => {
            setScannerLibraryRequested(false);
            void startScanner();
          }}
          onError={() => {
            setScannerLibraryRequested(false);
            setStatus(t("company_qr_library_missing", "The QR reader is unavailable."));
          }}
        />
      ) : null}
      <input type="hidden" name="qr_payload" value={payload} />
      {projectId ? <input type="hidden" name="project" value={projectId} /> : null}

      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}

      <fieldset className="rounded-md border border-slate-200 bg-white p-4">
        <legend className="px-1 text-sm font-medium">{t("company_qr_creation_mode", "What would you like to create?")}</legend>
        <div className="flex flex-wrap gap-4">
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" name="creation_mode" value="document_only" checked={creationMode === "document_only"} onChange={() => setCreationMode("document_only")} />
            {t("company_qr_document_only", "Document only")}
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" name="creation_mode" value="document_and_record" checked={creationMode === "document_and_record"} onChange={() => setCreationMode("document_and_record")} />
            {t("company_qr_document_and_record", "Document and financial record")}
          </label>
        </div>
        <p className="mt-2 text-xs text-slate-500">{creationMode === "document_only"
          ? t("company_qr_document_only_help", "Only the document is saved; no financial record or bank movement is created.")
          : t("company_qr_document_and_record_help", "A financial record is created with the document attached.")}</p>
      </fieldset>

      <fieldset className="rounded-md border border-slate-200 bg-white p-4">
        <legend className="px-1 text-sm font-medium">{t("company_qr_direction", "Invoice type")}</legend>
        <div className="flex flex-wrap gap-4">
          {(["received", "issued"] as const).map((value) => (
            <label key={value} className="flex items-center gap-2 text-sm">
              <input type="radio" name="invoice_direction" value={value} checked={effectiveDirection === value} disabled={ownInvoice && value === "received"}
                onChange={() => { setDirection(value); setPayer(""); }} />
              {value === "received" ? t("company_qr_received", "Received invoice (expense)") : t("company_qr_issued", "Issued invoice (receipt)")}
            </label>
          ))}
        </div>
        {creationMode === "document_and_record" ? <p className="mt-2 text-xs text-slate-500">{effectiveDirection === "issued"
          ? t("company_qr_issued_status_help", "Issued invoices start as unpaid. They only affect the account balance after you mark them as paid.")
          : t("company_qr_paid_notice", "This creates a paid movement dated on the invoice date.")}</p> : null}
        {ownInvoice ? <p className="mt-2 text-sm text-emerald-800">{t("company_qr_own_invoice", "The issuer tax ID matches this company, so this invoice is recorded as issued.")}</p> : null}
      </fieldset>

      <section className="rounded-md border border-slate-200 bg-slate-50 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-950">
              {t("company_qr_scan_step", "Scan fiscal QR")}
            </h2>
            <p className="text-sm text-slate-500">
              {t("company_qr_scan_help", "Use the camera to scan a Portuguese invoice QR code or paste the payload manually.")}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={startScanner} disabled={active || starting || scannerLibraryRequested}>
              <Camera className="h-4 w-4" />
              {t("company_qr_start_camera", "Open camera")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => void stopScanner()} disabled={!active}>
              <Square className="h-4 w-4" />
              {t("company_qr_stop_camera", "Stop")}
            </Button>
          </div>
        </div>
        <div
          className={cameraVisible ? "xpense-qr-reader relative mt-4 min-h-64 overflow-hidden rounded-md border border-slate-200 bg-slate-950" : "hidden"}
        >
          <div id="company-qr-reader" />
          <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center">
            <div className="h-48 w-48 rounded-md border-2 border-white/90 shadow-[0_0_0_9999px_rgba(15,23,42,0.28)]" />
          </div>
          {starting ? (
            <div className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center bg-slate-950/60 px-4 text-center text-sm font-medium text-white">
              {status}
            </div>
          ) : null}
        </div>
        <p className="mt-3 text-sm text-slate-600">{status}</p>
        <label className="mt-4 block space-y-1.5">
          <span className="text-sm font-medium text-slate-700">
            {t("company_qr_paste_payload", "Or paste QR payload")}
          </span>
          <textarea
            value={manualPayload}
            onChange={(event) => setManualPayload(event.target.value)}
            rows={4}
            className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
            placeholder="A:123456789*...*O:12.34*..."
          />
        </label>
        <Button type="button" className="mt-3" variant="secondary" onClick={() => capturePayload(manualPayload)}>
          <Sparkles className="h-4 w-4" />
          {t("company_qr_parse_payload", "Parse payload")}
        </Button>
      </section>

      {parsed ? (
        <section className="rounded-md border border-emerald-200 bg-emerald-50 p-4">
          <div className="mb-3 flex items-center gap-2 text-emerald-800">
            <QrCode className="h-5 w-5" />
            <h2 className="text-lg font-semibold">
              {t("company_qr_data_found", "Data found")}
            </h2>
          </div>
          <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
            {[
              [t("company_qr_invoice", "Invoice"), parsed.invoiceNumber],
              [t("company_qr_atcud", "ATCUD"), parsed.atcud || "-"],
              [effectiveDirection === "issued" ? t("company_qr_customer_nif", "Customer tax ID") : t("company_qr_supplier_nif", "Supplier tax ID"), effectiveDirection === "issued" ? parsed.buyer : parsed.supplier],
              [t("company_field_issue_date", "Issue date"), parsed.issueDate],
              [t("company_qr_base", "Base"), money(parsed.baseAmount)],
              [t("company_fiscal_vat", "VAT"), money(parsed.vatAmount)],
              [t("company_qr_total", "Total"), money(parsed.totalAmount)],
              [t("company_qr_withholding", "IRS withholding"), money(parsed.withholdingAmount)],
              [effectiveDirection === "issued" ? t("company_qr_receivable_amount", "Amount received") : t("company_qr_supplier_amount", "Amount payable to supplier"), money(parsed.supplierAmount)],
              [t("company_qr_payment_method_code", "Payment method code"), parsed.paymentMethodCode || "-"],
              [t("company_qr_payment_iban", "Payment IBAN"), parsed.paymentIban || "-"],
              [t("company_qr_payment_amount", "Payment amount indicated in QR"), money(parsed.paymentAmount)],
              [t("company_qr_document_type", "Document type / status"), [parsed.documentType, parsed.documentStatus].filter(Boolean).join(" / ") || "-"],
            ].map(([label, value]) => (
              <div key={label} className="rounded-md bg-white px-3 py-2">
                <dt className="text-xs font-medium text-slate-500">{label}</dt>
                <dd className="mt-1 font-semibold text-slate-950">{value}</dd>
              </div>
            ))}
          </dl>
          {creationMode === "document_and_record" ? <p className="mt-3 text-xs leading-relaxed text-emerald-900">
            {effectiveDirection === "issued" ? t("company_qr_customer_match_help", "The buyer tax ID is matched to an existing customer or used to create one.") : t(
              "company_qr_supplier_match_help",
              "The issuer tax ID is matched to an existing supplier. If none exists, XPense creates a supplier record with this ID.",
            )}
          </p> : null}
        </section>
      ) : null}

      <section className="rounded-md border border-slate-200 bg-white p-4">
        {creationMode === "document_and_record" && effectiveDirection === "issued" ? (
          <fieldset className="mb-5 grid gap-3 sm:grid-cols-2">
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">{t("company_field_payment_status", "Payment status")}</span>
              <select name="payment_status" value={issuedPaymentStatus} onChange={(event) => setIssuedPaymentStatus(event.target.value as "unpaid" | "paid")}
                className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950">
                <option value="unpaid">{t("company_qr_invoice_unpaid", "Unpaid")}</option>
                <option value="paid">{t("company_qr_invoice_paid", "Paid")}</option>
              </select>
            </label>
            <label className="space-y-1.5">
              <span className="text-sm font-medium text-slate-700">{t("company_field_due_date", "Due date")}</span>
              <Input name="due_date" type="date" min={parsed?.issueDate && parsed.issueDate !== "-" ? parsed.issueDate : undefined} />
            </label>
            {issuedPaymentStatus === "paid" ? (
              <label className="space-y-1.5 sm:col-span-2">
                <span className="text-sm font-medium text-slate-700">{t("company_record_income_payment_date", "Date received")}</span>
                <Input name="payment_date" type="date" value={paymentDate} min={parsed?.issueDate && parsed.issueDate !== "-" ? parsed.issueDate : undefined}
                  onChange={(event) => setPaymentDate(event.target.value)} required />
              </label>
            ) : null}
          </fieldset>
        ) : null}
        {creationMode === "document_and_record" ? <><fieldset className="mb-5 space-y-3">
          <legend className="mb-2 text-sm font-medium">{effectiveDirection === "issued" ? t("company_qr_receiving_account", "Receiving account") : t("company_qr_payer", "Who paid?")}</legend>
          <label className="flex min-h-11 items-center gap-3 rounded-md border border-slate-200 px-3 py-2 text-sm">
            <input type="radio" name="payer_choice" value="" checked={!payer} onChange={() => setPayer("")} />
            {t("company_qr_payer_unknown", "Not specified")}
          </label>
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{t("company_qr_company_account", "Company account")}</p>
            {accounts.length ? accounts.map((choice) => (
                <label key={`account:${choice.code}`} className="flex min-h-11 items-center gap-3 rounded-md border border-slate-200 px-3 py-2 text-sm">
                  <input type="radio" name="payer_choice" value={`account:${choice.code}`} checked={payer === `account:${choice.code}`} onChange={() => setPayer(`account:${choice.code}`)} />
                  {choice.label}
                </label>
              )) : <p className="text-sm text-slate-500">{t("company_qr_no_accounts", "No company accounts are registered.")}</p>}
          </div>
          {effectiveDirection === "received" ? <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{t("company_qr_employee", "Employee paid personally")}</p>
            {employees.length ? employees.map((choice) => (
                <label key={`employee:${choice.code}`} className="flex min-h-11 items-center gap-3 rounded-md border border-slate-200 px-3 py-2 text-sm">
                  <input type="radio" name="payer_choice" value={`employee:${choice.code}`} checked={payer === `employee:${choice.code}`} onChange={() => setPayer(`employee:${choice.code}`)} />
                  {choice.label}
                </label>
              )) : <p className="text-sm text-slate-500">{t("company_qr_no_employees", "No employees are registered.")}</p>}
          </div> : null}
          <span className="block text-xs text-slate-500">{effectiveDirection === "issued"
            ? issuedPaymentStatus === "paid"
              ? t("company_qr_income_balance_help", "The amount received increases the selected company account balance.")
              : t("company_qr_unpaid_account_help", "The selected account balance will only change when the invoice is marked as paid.")
            : t("company_qr_payer_help", "Select an employee to track the amount owed to them.")}</span>
          {effectiveDirection === "received" ? <span className="block text-xs text-slate-500">{t("company_expense_bank_balance_help", "A paid expense reduces the selected company account balance.")}</span> : null}
        </fieldset>
        <input type="hidden" name="payer_employee" value={payer.startsWith("employee:") ? payer.slice(9) : ""} />
        <input type="hidden" name="bank_account" value={payer.startsWith("account:") ? payer.slice(8) : ""} />
        </> : null}
        <fieldset className="space-y-3">
          <legend className="mb-2 text-sm font-medium text-slate-700">{t("company_qr_attachment_method", "How would you like to attach the document?")}</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {([
              ["link", t("company_qr_attachment_link", "Use a link")],
              ["file", t("company_qr_attachment_file", "Choose a file")],
              ["photo", t("company_qr_attachment_photo", "Take a photo")],
            ] as const).map(([mode, label]) => (
              <label key={mode} className="flex min-h-11 items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-sm">
                <input type="radio" name="attachment_mode" value={mode} checked={attachmentMode === mode} onChange={() => setAttachmentMode(mode)} />
                {label}
              </label>
            ))}
          </div>
          {attachmentMode === "link" ? (
            <label className="block space-y-1.5">
              <span className="text-sm font-medium">{t("company_qr_attachment_link", "Use a link")}</span>
              <Input name="source_url" type="url" placeholder="https://" required />
            </label>
          ) : (
            <label className="block space-y-1.5">
              <span className="flex items-center gap-2 text-sm font-medium text-slate-700">
                <Upload className="h-4 w-4" />
                {attachmentMode === "photo"
                  ? t("company_qr_attachment_photo", "Take a photo")
                  : t("company_qr_receipt_file", "Receipt file")}
              </span>
              <Input
                name="receipt_photo"
                type="file"
                accept="image/*,.pdf,application/pdf"
                capture={attachmentMode === "photo" ? "environment" : undefined}
                required
              />
            </label>
          )}
        </fieldset>
      </section>

      <div className="flex flex-wrap gap-2">
        <Button disabled={pending || !payload}>
          <Check className="h-4 w-4" />
          {pending ? t("saving", "Saving") : creationMode === "document_only" ? t("company_qr_create_document", "Create document") : t("company_qr_create_document_record", "Create document and record")}
        </Button>
        <Button asChild variant="secondary">
          <Link href="/tracker/company/records/">
            {t("cancel", "Cancel")}
          </Link>
        </Button>
      </div>
    </form>
  );
}
