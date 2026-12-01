"use client";

import Script from "next/script";
import { useEffect, useRef, useState } from "react";
import { QrCode, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { translate, type TranslationMap } from "@/lib/i18n";

type InvoiceQrReader = {
  scanFile: (file: File, showImage?: boolean) => Promise<string>;
  clear: () => Promise<void>;
};

export type ParsedInvoiceQr = {
  issuerNif: string;
  buyerNif: string;
  invoiceNumber: string;
  issueDate: string;
  baseAmount: number;
  vatAmount: number;
  totalAmount: number;
  withholdingAmount: number;
  atcud: string;
  paymentMethodCode: string;
  paymentIban: string;
  paymentAmount: number | null;
  documentType: string;
  documentStatus: string;
};

function parseAmount(value?: string) {
  const parsed = Number(String(value || "").trim().replace(",", "."));
  return Number.isFinite(parsed) ? parsed : null;
}

export function parseInvoiceQr(raw: string): ParsedInvoiceQr | null {
  const fields: Record<string, string> = {};
  for (const chunk of raw.split("*")) {
    const separator = chunk.indexOf(":");
    if (separator <= 0) continue;
    fields[chunk.slice(0, separator).trim()] = chunk.slice(separator + 1).trim();
  }
  if (!Object.keys(fields).length) return null;

  const bucketBase = ["I2", "I3", "I5", "I7"].reduce((sum, code) => sum + (parseAmount(fields[code]) || 0), 0);
  const bucketVat = ["I4", "I6", "I8"].reduce((sum, code) => sum + (parseAmount(fields[code]) || 0), 0);
  const vatAmount = parseAmount(fields.N) ?? (bucketVat || 0);
  const rawTotal = parseAmount(fields.O) ?? parseAmount(fields.T);
  const baseAmount = bucketBase || (rawTotal !== null ? rawTotal - vatAmount : 0);
  const totalAmount = rawTotal ?? baseAmount + vatAmount;
  const withholdingAmount = parseAmount(fields.P) || 0;
  const rawDate = fields.F || "";
  const issueDate = /^\d{8}$/.test(rawDate)
    ? `${rawDate.slice(0, 4)}-${rawDate.slice(4, 6)}-${rawDate.slice(6, 8)}`
    : "";
  const paymentParts = (fields.S || "").split(";").map((part) => part.trim());
  if (!baseAmount && !totalAmount) return null;

  return {
    issuerNif: fields.A || "",
    buyerNif: fields.B || "",
    invoiceNumber: fields.G || fields.H || "",
    issueDate,
    baseAmount: Number(baseAmount.toFixed(2)),
    vatAmount: Number(vatAmount.toFixed(2)),
    totalAmount: Number(totalAmount.toFixed(2)),
    withholdingAmount: Number(withholdingAmount.toFixed(2)),
    atcud: fields.H || "",
    paymentMethodCode: paymentParts[0] || "",
    paymentIban: paymentParts[1] || "",
    paymentAmount: parseAmount(paymentParts[2]),
    documentType: fields.D || "",
    documentStatus: fields.E || "",
  };
}

export function CompanyInvoiceDocumentUpload({
  companyNipc,
  onInvoiceParsed,
  translations,
  name,
}: {
  companyNipc: string;
  onInvoiceParsed: (invoice: ParsedInvoiceQr) => void;
  translations?: TranslationMap;
  name: string;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [scriptRequested, setScriptRequested] = useState(false);
  const [scriptReady, setScriptReady] = useState(false);
  const [fileToScan, setFileToScan] = useState<File | null>(null);
  const [qrPayload, setQrPayload] = useState("");
  const [status, setStatus] = useState("");
  const onInvoiceParsedRef = useRef(onInvoiceParsed);
  onInvoiceParsedRef.current = onInvoiceParsed;

  useEffect(() => {
    const QrReader = (window as unknown as { Html5Qrcode?: new (elementId: string) => InvoiceQrReader }).Html5Qrcode;
    if (!fileToScan || !scriptReady || !QrReader) return;
    if (!fileToScan.type.startsWith("image/")) {
      setStatus(t("company_invoice_qr_image_help", "PDF guardado. Para importar os dados, usa uma imagem da fatura ou cola o conteúdo do QR."));
      setFileToScan(null);
      return;
    }
    const reader = new QrReader("company-invoice-qr-file-reader");
    reader.scanFile(fileToScan, false).then((decoded) => {
      const invoice = parseInvoiceQr(decoded);
      if (!invoice) {
        setStatus(t("company_invoice_qr_not_found", "Ficheiro anexado, mas não encontrei um QR fiscal legível."));
      } else {
        onInvoiceParsedRef.current(invoice);
        setStatus(t("company_invoice_qr_filled", "Dados da fatura importados. Confirma os campos antes de guardar."));
      }
    }).catch(() => {
      setStatus(t("company_invoice_qr_not_found", "Ficheiro anexado, mas não encontrei um QR fiscal legível."));
    }).finally(() => {
      void reader.clear();
      setFileToScan(null);
    });
  }, [fileToScan, scriptReady, translations]);

  function applyQrPayload() {
    const invoice = parseInvoiceQr(qrPayload);
    if (!invoice) {
      setStatus(t("company_invoice_qr_invalid", "Não consegui ler os dados fiscais deste QR."));
      return;
    }
    onInvoiceParsed(invoice);
    setStatus(t("company_invoice_qr_filled", "Dados da fatura importados. Confirma os campos antes de guardar."));
  }

  return (
    <div className="space-y-2">
      {scriptRequested ? <Script src="https://unpkg.com/html5-qrcode" strategy="afterInteractive" onReady={() => setScriptReady(true)} onError={() => {
        setScriptRequested(false);
        setStatus(t("company_invoice_qr_library_missing", "Não foi possível ler o QR automaticamente. Podes colar o conteúdo abaixo."));
      }} /> : null}
      <Input
        name={name}
        type="file"
        accept="image/*,application/pdf"
        onChange={(event) => {
          const file = event.target.files?.[0] || null;
          setStatus("");
          if (!file) return;
          if (!file.type.startsWith("image/")) {
            setStatus(t("company_invoice_qr_image_help", "PDF guardado. Para importar os dados, usa uma imagem da fatura ou cola o conteúdo do QR."));
            return;
          }
          if (!(window as unknown as { Html5Qrcode?: unknown }).Html5Qrcode) {
            setScriptRequested(true);
          }
          setFileToScan(file);
        }}
        aria-label={t("company_upload_invoice", "Adicionar fatura ou documento")}
      />
      <div className="flex gap-2">
        <Input
          value={qrPayload}
          onChange={(event) => setQrPayload(event.target.value)}
          placeholder={t("company_invoice_qr_placeholder", "Conteúdo QR: A:123456789*F:20260101*O:123.45*...")}
          aria-label={t("company_invoice_qr_payload", "Conteúdo do QR fiscal")}
          autoComplete="off"
        />
        <Button type="button" variant="secondary" onClick={applyQrPayload} disabled={!qrPayload.trim()}>
          <QrCode className="h-4 w-4" />
          <span className="hidden sm:inline">{t("company_invoice_qr_import", "Importar")}</span>
        </Button>
      </div>
      <div id="company-invoice-qr-file-reader" className="hidden" />
      {status ? <p className="text-xs text-slate-600" role="status">{status}</p> : null}
      <p className="flex items-center gap-1 text-xs text-slate-500"><Upload className="h-3 w-3" />{t("company_invoice_document_help", "Anexa o ficheiro aqui. Imagens com QR fiscal preenchem automaticamente os dados da fatura.")}</p>
    </div>
  );
}
