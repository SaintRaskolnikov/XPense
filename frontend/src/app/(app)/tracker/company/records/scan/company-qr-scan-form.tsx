"use client";

import Script from "next/script";
import Link from "next/link";
import { useActionState, useRef, useState } from "react";
import { Camera, Check, QrCode, Sparkles, Square, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { scanCompanyReceiptAction } from "@/app/(app)/tracker/company/company-actions";
import { initialMutationState } from "@/lib/django/mutation-state";

type ScannerInstance = {
  start: (
    cameraConfig: { facingMode: string },
    scanConfig: { fps: number; qrbox: { width: number; height: number } },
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
  invoiceNumber: string;
  issueDate: string;
  baseAmount: number | null;
  vatAmount: number | null;
  totalAmount: number | null;
};

function parseDecimal(value: string | undefined) {
  if (!value) {
    return null;
  }
  const parsed = Number(value.trim().replace(",", ".").replace(/[^\d.-]/g, ""));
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
  const fallbackBase = totalAmount !== null ? totalAmount - vatAmount : null;
  const rawDate = fields.F || "";
  const issueDate = rawDate.length === 8 ? `${rawDate.slice(0, 4)}-${rawDate.slice(4, 6)}-${rawDate.slice(6, 8)}` : "";

  return {
    supplier: fields.A || "-",
    invoiceNumber: fields.G || fields.H || "-",
    issueDate: issueDate || "-",
    baseAmount: baseAmount ?? fallbackBase,
    vatAmount,
    totalAmount,
  };
}

export function CompanyQrScanForm() {
  const [state, formAction, pending] = useActionState(scanCompanyReceiptAction, initialMutationState);
  const scannerRef = useRef<ScannerInstance | null>(null);
  const [active, setActive] = useState(false);
  const [payload, setPayload] = useState("");
  const [manualPayload, setManualPayload] = useState("");
  const [parsed, setParsed] = useState<ParsedQr | null>(null);
  const [status, setStatus] = useState("Camera is off.");

  async function stopScanner(nextStatus = "Camera stopped.") {
    if (!scannerRef.current || !active) {
      setActive(false);
      return;
    }
    try {
      await scannerRef.current.stop();
    } catch {}
    try {
      await scannerRef.current.clear();
    } catch {}
    scannerRef.current = null;
    setActive(false);
    setStatus(nextStatus);
  }

  function capturePayload(rawPayload: string) {
    const nextPayload = rawPayload.trim();
    if (!nextPayload) {
      setStatus("Paste or scan a QR payload first.");
      return;
    }
    setPayload(nextPayload);
    setManualPayload(nextPayload);
    setParsed(parseFiscalQr(nextPayload));
    setStatus("Invoice QR captured. Attach the receipt photo and create the record.");
  }

  async function startScanner() {
    if (active) {
      return;
    }
    if (!window.Html5Qrcode) {
      setStatus("QR scanner library is unavailable. Paste the payload manually.");
      return;
    }
    scannerRef.current = new window.Html5Qrcode("company-qr-reader");
    setStatus("Requesting camera access...");
    try {
      await scannerRef.current.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 240, height: 240 } },
        (decodedText) => {
          capturePayload(decodedText);
          void stopScanner("Invoice QR captured.");
        },
        () => {},
      );
      setActive(true);
      setStatus("Camera active. Point it at the invoice QR code.");
    } catch {
      scannerRef.current = null;
      setStatus("Camera access failed. Paste the QR payload manually.");
    }
  }

  return (
    <form action={formAction} className="space-y-5">
      <Script src="https://unpkg.com/html5-qrcode" strategy="lazyOnload" />
      <input type="hidden" name="qr_payload" value={payload} />

      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}

      <section className="rounded-md border border-slate-200 bg-slate-50 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-950">Fiscal QR</h2>
            <p className="text-sm text-slate-500">Scan the invoice QR or paste its payload.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={startScanner} disabled={active}>
              <Camera className="h-4 w-4" />
              Start camera
            </Button>
            <Button type="button" variant="secondary" onClick={() => void stopScanner()} disabled={!active}>
              <Square className="h-4 w-4" />
              Stop
            </Button>
          </div>
        </div>
        <div id="company-qr-reader" className={active ? "mt-4 overflow-hidden rounded-md border border-slate-200 bg-white" : "hidden"} />
        <p className="mt-3 text-sm text-slate-600">{status}</p>
        <label className="mt-4 block space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Paste QR payload</span>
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
          Parse payload
        </Button>
      </section>

      {parsed ? (
        <section className="rounded-md border border-emerald-200 bg-emerald-50 p-4">
          <div className="mb-3 flex items-center gap-2 text-emerald-800">
            <QrCode className="h-5 w-5" />
            <h2 className="text-lg font-semibold">Invoice data</h2>
          </div>
          <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
            {[
              ["Invoice", parsed.invoiceNumber],
              ["Supplier NIF", parsed.supplier],
              ["Issue date", parsed.issueDate],
              ["Base", money(parsed.baseAmount)],
              ["VAT", money(parsed.vatAmount)],
              ["Total", money(parsed.totalAmount)],
            ].map(([label, value]) => (
              <div key={label} className="rounded-md bg-white px-3 py-2">
                <dt className="text-xs font-medium text-slate-500">{label}</dt>
                <dd className="mt-1 font-semibold text-slate-950">{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      <section className="rounded-md border border-slate-200 bg-white p-4">
        <label className="space-y-1.5">
          <span className="flex items-center gap-2 text-sm font-medium text-slate-700">
            <Upload className="h-4 w-4" />
            Receipt photo
          </span>
          <Input name="receipt_photo" type="file" accept="image/*" capture="environment" required />
        </label>
      </section>

      <div className="flex flex-wrap gap-2">
        <Button disabled={pending || !payload}>
          <Check className="h-4 w-4" />
          {pending ? "Creating" : "Create document and record"}
        </Button>
        <Button asChild variant="secondary">
          <Link href="/tracker/company/records/">Cancel</Link>
        </Button>
      </div>
    </form>
  );
}
