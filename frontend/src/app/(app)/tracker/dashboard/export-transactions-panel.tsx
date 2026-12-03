"use client";

import { useMemo, useRef, useState } from "react";
import { Download, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatTranslation, translate, type TranslationMap } from "@/lib/i18n";

type ExportTransactionsPanelProps = {
  startDate: string;
  endDate: string;
  translations?: TranslationMap;
};

export function selectedTransactionsExportHref(startDate: string, endDate: string) {
  const params = new URLSearchParams({ start: startDate, end: endDate });
  return `/tracker/export-transactions/selected/?${params.toString()}`;
}

export function ExportTransactionsPanel({
  startDate,
  endDate,
  translations,
}: ExportTransactionsPanelProps) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const selectedHref = useMemo(() => selectedTransactionsExportHref(startDate || "", endDate || ""), [startDate, endDate]);
  const [activeExport, setActiveExport] = useState<string | null>(null);
  const resetTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const options = [
    { key: "current_month", href: "/tracker/export-transactions/current_month/", label: t("current_month", "Current month") },
    { key: "last_month", href: "/tracker/export-transactions/last_month/", label: t("last_month", "Last month") },
    { key: "current_year", href: "/tracker/export-transactions/current_year/", label: t("current_year", "Current year") },
    { key: "last_year", href: "/tracker/export-transactions/last_year/", label: t("last_year", "Last year") },
    { key: "selected_period", href: selectedHref, label: t("selected_period", "Selected period"), disabled: !startDate || !endDate },
  ];

  function showExportState(key: string) {
    setActiveExport(key);
    if (resetTimer.current) {
      clearTimeout(resetTimer.current);
    }
    resetTimer.current = setTimeout(() => setActiveExport(null), 2500);
  }

  return (
    <section className="w-full rounded-md border border-slate-200 bg-slate-50/60 p-3 md:max-w-xl">
      <div className="mb-3">
        <h2 className="text-sm font-semibold text-slate-950">{t("export_transactions", "Export transactions")}</h2>
        <p className="mt-1 text-xs leading-5 text-slate-500">
          {formatTranslation(
            translations,
            "export_transactions_desc",
            "Downloads use your signed-in Django session for {start} to {end}.",
            { start: startDate, end: endDate },
          )}
        </p>
      </div>
      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3" role="group" aria-label={t("export_quick_range", "Export range")}>
        {options.map((option) => (
          <Button 
            key={option.key} 
            asChild={!option.disabled} 
            variant="secondary" 
            size="sm" 
            className="h-auto min-h-9 justify-start whitespace-normal px-3 py-2 text-left"
            disabled={option.disabled}
          >
            {!option.disabled ? (
              <a href={option.href} onClick={() => showExportState(option.key)}>
                {activeExport === option.key ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
                <span>{option.label}</span>
              </a>
            ) : (
              <>
                <Download className="h-4 w-4" />
                <span>{option.label}</span>
              </>
            )}
          </Button>
        ))}
      </div>
      <p aria-live="polite" className={activeExport ? "mt-2 text-xs text-slate-500" : "sr-only"}>
        {activeExport ? t("exporting", "Exporting...") : ""}
      </p>
    </section>
  );
}
