"use client";

import Script from "next/script";
import { useRef, useState } from "react";
import { Camera, QrCode, Sparkles, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { translate, type TranslationMap } from "@/lib/i18n";

declare global {
  interface Window {
    Html5Qrcode?: new (elementId: string) => {
      start: (
        cameraConfig: { facingMode: string },
        scanConfig: { fps: number; qrbox?: { width: number; height: number } },
        onSuccess: (decodedText: string) => void,
        onFailure?: () => void,
      ) => Promise<void>;
      stop: () => Promise<void>;
      clear: () => Promise<void>;
    };
  }
}

function parseDecimal(value: string | null) {
  if (!value) {
    return null;
  }
  const normalized = value.trim().replace(",", ".").replace(/[^\d.-]/g, "");
  if (!normalized) {
    return null;
  }
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

function parseQueryLikePayload(rawPayload: string) {
  try {
    const url = new URL(rawPayload);
    const amountCandidate = url.searchParams.get("amount") || url.searchParams.get("total") || url.searchParams.get("price") || url.searchParams.get("sum");
    const merchantCandidate = url.searchParams.get("merchant") || url.searchParams.get("seller") || url.searchParams.get("store") || url.searchParams.get("name") || url.searchParams.get("nif");
    return {
      amount: parseDecimal(amountCandidate),
      merchant: merchantCandidate ? merchantCandidate.trim() : null,
    };
  } catch {
    return { amount: null, merchant: null };
  }
}

function parsePortugueseFiscalQr(rawPayload: string) {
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
  const totalWithTax = parseDecimal(fields.O || fields.T);
  const issuerNif = fields.A ? String(fields.A).trim() : null;
  return {
    amount: totalWithTax,
    merchant: issuerNif ? `Merchant NIF ${issuerNif}` : null,
  };
}

function extractInvoiceData(rawPayload: string) {
  const payload = rawPayload.trim();
  if (!payload) {
    return { amount: null, merchant: null };
  }
  if (payload.includes("*") && /[A-Z]\d?:/.test(payload)) {
    return parsePortugueseFiscalQr(payload);
  }
  if (/^https?:\/\//i.test(payload)) {
    return parseQueryLikePayload(payload);
  }
  return { amount: null, merchant: null };
}

function setFormValue(selector: string, value: string) {
  const input = document.querySelector<HTMLInputElement | HTMLSelectElement>(selector);
  if (!input) {
    return;
  }
  input.value = value;
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
}

type PersonalQrToolsProps = {
  translations?: TranslationMap;
};

export function PersonalQrTools({ translations }: PersonalQrToolsProps) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const scannerRef = useRef<InstanceType<NonNullable<typeof window.Html5Qrcode>> | null>(null);
  const [open, setOpen] = useState(false);
  const [scannerLibraryRequested, setScannerLibraryRequested] = useState(false);
  const [active, setActive] = useState(false);
  const [starting, setStarting] = useState(false);
  const [cameraVisible, setCameraVisible] = useState(false);
  const [manualPayload, setManualPayload] = useState("");
  const [status, setStatus] = useState(() => t("personal_qr_camera_off", "Camera is off."));

  async function stopScanner(nextStatus = t("personal_qr_camera_stopped", "Camera stopped.")) {
    const scanner = scannerRef.current;
    scannerRef.current = null;
    if (!scanner) {
      setActive(false);
      setStarting(false);
      setCameraVisible(false);
      return;
    }
    try {
      await scanner.stop();
    } catch {}
    try {
      await scanner.clear();
    } catch {}
    setActive(false);
    setStarting(false);
    setCameraVisible(false);
    setStatus(nextStatus);
  }

  function applyPayload(rawPayload: string) {
    const parsed = extractInvoiceData(rawPayload);
    const hasAmount = parsed.amount !== null && parsed.amount > 0;
    const hasMerchant = Boolean(parsed.merchant);
    if (hasAmount) {
      setFormValue('input[name="amount"]', parsed.amount!.toFixed(2));
    }
    if (hasMerchant) {
      const description = document.querySelector<HTMLInputElement>('input[name="description"]');
      if (description && !description.value.trim()) {
        setFormValue('input[name="description"]', parsed.merchant!);
      }
    }
    if (hasAmount || hasMerchant) {
      setFormValue('select[name="transaction_type"]', "expense");
      setStatus(t("personal_qr_data_captured", "Invoice data captured. Review the transaction before saving."));
    } else {
      setStatus(t("personal_qr_no_supported_data", "QR read succeeded, but no supported amount or merchant was found."));
    }
  }

  async function startScanner(libraryReady = false) {
    if (active || starting || (scannerLibraryRequested && !libraryReady)) {
      return;
    }
    if (!window.Html5Qrcode) {
      setScannerLibraryRequested(true);
      setStatus(t("loading", "Loading..."));
      return;
    }
    scannerRef.current = new window.Html5Qrcode("personal-qr-reader");
    setCameraVisible(true);
    setStarting(true);
    setStatus(t("personal_qr_requesting_camera", "Requesting camera access..."));
    try {
      await new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve()));
      await scannerRef.current.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 240, height: 240 } },
        (decodedText) => {
          applyPayload(decodedText);
          void stopScanner(t("personal_qr_data_captured", "Invoice data captured. Review the transaction before saving."));
        },
        () => {},
      );
      setActive(true);
      setStarting(false);
      setStatus(t("personal_qr_camera_active", "Camera active. Point it at the invoice QR code."));
    } catch {
      scannerRef.current = null;
      setStarting(false);
      setCameraVisible(false);
      setStatus(t("personal_qr_camera_failed", "Camera access failed. Paste the QR payload manually."));
    }
  }

  return (
    <div className="rounded-md border border-slate-200 bg-slate-50 p-3">
      {scannerLibraryRequested ? (
        <Script
          src="https://unpkg.com/html5-qrcode"
          strategy="afterInteractive"
          onReady={() => {
            setScannerLibraryRequested(false);
            void startScanner(true);
          }}
          onError={() => {
            setScannerLibraryRequested(false);
            setStatus(t("personal_qr_library_missing", "QR scanner library is unavailable. You can paste the payload manually."));
          }}
        />
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-950">{t("personal_qr_invoice", "Invoice QR")}</p>
          <p className="text-xs text-slate-500">{t("personal_qr_help", "Scan or paste a fiscal QR to prefill this transaction.")}</p>
        </div>
        <Button type="button" variant="secondary" onClick={() => setOpen((value) => !value)}>
          <QrCode className="h-4 w-4" />
          {open ? t("personal_qr_hide_scanner", "Hide scanner") : t("personal_qr_scan", "Scan QR")}
        </Button>
      </div>

      {open ? (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={() => void startScanner()} disabled={active || starting || scannerLibraryRequested}>
              <Camera className="h-4 w-4" />
              {t("personal_qr_start_camera", "Start camera")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => void stopScanner()} disabled={!active}>
              <Square className="h-4 w-4" />
              {t("personal_qr_stop_camera", "Stop")}
            </Button>
          </div>
          <div
            id="personal-qr-reader"
            className={cameraVisible ? "xpense-qr-reader relative min-h-64 overflow-hidden rounded-md border border-slate-200 bg-slate-950" : "hidden"}
          >
            <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center">
              <div className="h-48 w-48 rounded-md border-2 border-white/90 shadow-[0_0_0_9999px_rgba(15,23,42,0.28)]" />
            </div>
            {starting ? (
              <div className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center bg-slate-950/60 px-4 text-center text-sm font-medium text-white">
                {status}
              </div>
            ) : null}
          </div>
          <p className="text-xs text-slate-600">{status}</p>
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">{t("personal_qr_paste_payload", "Paste QR payload")}</span>
            <textarea
              value={manualPayload}
              onChange={(event) => setManualPayload(event.target.value)}
              rows={3}
              className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
              placeholder="A:123456789*...*O:12.34*..."
            />
          </label>
          <Button type="button" variant="secondary" onClick={() => applyPayload(manualPayload)}>
            <Sparkles className="h-4 w-4" />
            {t("personal_qr_parse_payload", "Parse payload")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
