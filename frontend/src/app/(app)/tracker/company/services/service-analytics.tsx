"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { ServiceAnalyticsData } from "./service-analytics-data";
import { filterServicePoints, formatServiceAmount } from "./service-analytics-data";

type Option = { value: string; label: string };

function MultiFilter({ label, allLabel, selected, options, onChange }: {
  label: string;
  allLabel: string;
  selected: Set<string>;
  options: Option[];
  onChange: (selection: Set<string>) => void;
}) {
  return <details className="relative min-w-0 rounded-md border border-slate-200 bg-white">
    <summary className="cursor-pointer px-3 py-2 text-sm font-medium text-slate-700">
      {label}: {selected.size || allLabel}
    </summary>
    <fieldset className="max-h-60 space-y-1 overflow-y-auto border-t border-slate-100 p-3">
      <legend className="sr-only">{label}</legend>
      {options.map((option) => <label key={option.value} className="flex items-start gap-2 rounded px-1 py-1 text-sm hover:bg-slate-50">
        <input type="checkbox" className="mt-1" checked={selected.has(option.value)} onChange={() => {
          const next = new Set(selected);
          if (next.has(option.value)) next.delete(option.value);
          else next.add(option.value);
          onChange(next);
        }} />
        <span>{option.label}</span>
      </label>)}
    </fieldset>
  </details>;
}

export function ServiceAnalytics({ data, translations, language }: {
  data: ServiceAnalyticsData;
  translations: TranslationMap;
  language: string;
}) {
  const [procedures, setProcedures] = useState<Set<string>>(new Set());
  const [clients, setClients] = useState<Set<string>>(new Set());
  const [dates, setDates] = useState<Set<string>>(new Set());
  const [pageSize, setPageSize] = useState(5);
  const [page, setPage] = useState(1);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const formatAmount = (cents: bigint) => formatServiceAmount(cents, language);
  const formatDate = (date: string) => new Intl.DateTimeFormat(language === "pt" ? "pt-PT" : "en", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(`${date}T00:00:00Z`));
  const points = filterServicePoints(data.points, procedures, clients, dates);
  const procedureOptions = [...new Set(data.points.map((point) => point.procedure))].sort((a, b) => a.localeCompare(b, "pt-PT")).map((value) => ({ value, label: value }));
  const clientNames = new Map(data.points.map((point) => [String(point.counterpartyId), point.counterparty]));
  const nameCounts = new Map<string, number>();
  for (const name of clientNames.values()) nameCounts.set(name, (nameCounts.get(name) || 0) + 1);
  const clientLabels = new Map([...clientNames].map(([id, name]) => [id, nameCounts.get(name)! > 1 ? `${name} (#${id})` : name]));
  const clientOptions = [...clientLabels].map(([value, label]) => ({ value, label })).sort((a, b) => a.label.localeCompare(b.label, "pt-PT") || a.value.localeCompare(b.value));
  const clientLabel = (id: number) => clientLabels.get(String(id));
  const dateOptions = [...new Set(data.points.map((point) => point.date))].sort().map((value) => ({ value, label: formatDate(value) }));
  const maximum = points.reduce((max, point) => point.cents > max ? point.cents : max, BigInt(0));
  const firstTime = points.length ? Date.parse(`${points[0].date}T00:00:00Z`) : 0;
  const lastTime = points.length ? Date.parse(`${points[points.length - 1].date}T00:00:00Z`) : 0;
  const x = (date: string) => firstTime === lastTime ? 520 : 120 + 800 * (Date.parse(`${date}T00:00:00Z`) - firstTime) / (lastTime - firstTime);
  const y = (cents: bigint) => 250 - 210 * Number(cents) / Number(maximum);
  const total = points.reduce((sum, point) => sum + point.cents, BigInt(0));
  const pageCount = Math.max(1, Math.ceil(points.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const pagePoints = points.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  useEffect(() => setPage(1), [procedures, clients, dates, pageSize]);

  return <Card id="service-analytics">
    <CardHeader>
      <h2 className="text-lg font-semibold text-slate-900">{t("company_service_chart_title", "Receipts by procedure")}</h2>
      <p className="mt-1 text-sm text-slate-600">{t("company_service_chart_help", "Each point is the amount received and allocated to a procedure, by client and payment date.")}</p>
    </CardHeader>
    <CardContent className="space-y-4">
      {data.points.length ? <>
        <div className="grid gap-2 md:grid-cols-3">
          <MultiFilter label={t("company_service_procedures", "Procedures")} allLabel={t("company_service_filter_all", "All")} selected={procedures} options={procedureOptions} onChange={setProcedures} />
          <MultiFilter label={t("company_service_filter_clients", "Clients")} allLabel={t("company_service_filter_all", "All")} selected={clients} options={clientOptions} onChange={setClients} />
          <MultiFilter label={t("company_service_filter_dates", "Payment dates")} allLabel={t("company_service_filter_all", "All")} selected={dates} options={dateOptions} onChange={setDates} />
        </div>
        {(procedures.size || clients.size || dates.size) ? <Button type="button" variant="secondary" size="sm" onClick={() => { setProcedures(new Set()); setClients(new Set()); setDates(new Set()); }}>{t("company_service_filter_clear", "Clear filters")}</Button> : null}
      </> : null}
      {points.length ? <>
        <p className="text-sm font-medium text-slate-700">{t("company_service_chart_total", "Total shown")}: {formatAmount(total)}</p>
        <div className="overflow-x-auto">
          <svg viewBox="0 0 960 300" role="img" aria-label={t("company_service_chart_accessible", "Amounts allocated by payment date, procedure and client. Details follow in the table.")} className="h-auto min-w-[34rem] w-full">
            {[0, 1, 2, 3, 4].map((tick) => {
              const tickY = 250 - 210 * tick / 4;
              return <g key={tick}>
                <line x1="120" x2="920" y1={tickY} y2={tickY} stroke="#e2e8f0" />
                <text x="112" y={tickY + 4} textAnchor="end" fill="#64748b" fontSize="11">{formatAmount(maximum * BigInt(tick) / BigInt(4))}</text>
              </g>;
            })}
            {points.map((point) => <circle key={JSON.stringify([point.date, point.counterpartyId, point.procedure])} cx={x(point.date)} cy={y(point.cents)} r="6" fill="#059669" fillOpacity="0.8" stroke="white" tabIndex={0} aria-label={`${formatDate(point.date)} · ${clientLabel(point.counterpartyId)} · ${point.procedure} · ${formatAmount(point.cents)}`}>
              <title>{`${formatDate(point.date)} · ${clientLabel(point.counterpartyId)} · ${point.procedure} · ${formatAmount(point.cents)}`}</title>
            </circle>)}
            <text x="120" y="280" fill="#64748b" fontSize="11">{formatDate(points[0].date)}</text>
            {firstTime !== lastTime ? <text x="920" y="280" textAnchor="end" fill="#64748b" fontSize="11">{formatDate(points[points.length - 1].date)}</text> : null}
          </svg>
        </div>
        <div className="overflow-x-auto rounded-md border border-slate-200">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">{t("company_service_chart_table", "Amounts received by payment date, client and procedure")}</caption>
            <thead className="bg-slate-50 text-slate-700"><tr>
              <th scope="col" className="p-3">{t("company_service_receipt_date", "Receipt date")}</th>
              <th scope="col" className="p-3">{t("company_service_entity", "Entity")}</th>
              <th scope="col" className="p-3">{t("company_service_description", "Procedure description")}</th>
              <th scope="col" className="p-3 text-right">{t("company_service_received", "Received")}</th>
            </tr></thead>
            <tbody>{pagePoints.map((point) => <tr key={JSON.stringify([point.date, point.counterpartyId, point.procedure])} className="border-t border-slate-100">
              <td className="whitespace-nowrap p-3">{formatDate(point.date)}</td><td className="p-3">{clientLabel(point.counterpartyId)}</td><td className="p-3">{point.procedure}</td><td className="whitespace-nowrap p-3 text-right">{formatAmount(point.cents)}</td>
            </tr>)}</tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span className="text-slate-600">{t("pagination_page", "Page")} {currentPage} / {pageCount} · {points.length} {t("pagination_items", "items")}</span>
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-2 text-slate-600">{t("pagination_items_per_page", "Items per page")}
              <select value={pageSize} onChange={(event) => setPageSize(Number(event.target.value))} className="h-9 rounded-md border border-slate-200 bg-white px-2 text-slate-950">
                {[5, 10, 20, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}
              </select>
            </label>
            <Button type="button" size="sm" variant="secondary" disabled={currentPage <= 1} onClick={() => setPage(currentPage - 1)}>{t("previous", "Previous")}</Button>
            <Button type="button" size="sm" variant="secondary" disabled={currentPage >= pageCount} onClick={() => setPage(currentPage + 1)}>{t("next", "Next")}</Button>
          </div>
        </div>
      </> : <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">{data.points.length ? t("company_service_chart_no_matches", "No allocated receipts match these filters.") : t("company_service_chart_empty", "There are no dated receipts allocated to procedures yet.")}</p>}
      {(data.unallocatedCount || data.undatedCount) ? <div className="space-y-1 rounded-md bg-amber-50 p-3 text-sm text-amber-900">
        <p className="font-medium">{t("company_service_chart_exclusions", "Not included in the chart (all services, regardless of filters)")}</p>
        {data.unallocatedCount ? <p>{t("company_service_chart_unallocated", "Receipts recorded only as a total")}: {data.unallocatedCount} · {formatAmount(data.unallocatedCents)}</p> : null}
        {data.undatedCount ? <p>{t("company_service_chart_undated", "Allocated receipts without a payment date")}: {data.undatedCount} · {formatAmount(data.undatedCents)}</p> : null}
      </div> : null}
    </CardContent>
  </Card>;
}
