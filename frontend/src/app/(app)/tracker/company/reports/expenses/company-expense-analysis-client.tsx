"use client";

import Link from "next/link";
import { useActionState, useMemo, useState } from "react";
import { BookmarkPlus, Check, RotateCcw, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { Choice, CompanyAnalysisGroupRow, CompanyExpenseAnalysisPayload, CompanyExpenseAnalysisRow } from "@/types/xpense";

type CompanyExpenseAnalysisClientProps = {
  payload: CompanyExpenseAnalysisPayload;
  translations?: TranslationMap;
  saveAction: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  deleteAction: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
};

type FilterKey =
  | "recordTypes"
  | "categories"
  | "costCenters"
  | "serviceKinds"
  | "paymentStatuses"
  | "counterparties"
  | "employees";

const queryNames: Record<FilterKey, string> = {
  recordTypes: "record_type",
  categories: "category",
  costCenters: "cost_center",
  serviceKinds: "service_kind",
  paymentStatuses: "payment_status",
  counterparties: "counterparty",
  employees: "employee",
};

function parseAmount(value: string) {
  const parsed = Number(String(value || "0").replace(",", "."));
  return Number.isFinite(parsed) ? parsed : 0;
}

function moneyFormatter(language: string) {
  return new Intl.NumberFormat(language === "pt" ? "pt-PT" : "en", {
    style: "currency",
    currency: "EUR",
  });
}

function percentFormatter(language: string) {
  return new Intl.NumberFormat(language === "pt" ? "pt-PT" : "en", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function groupRows(rows: CompanyExpenseAnalysisRow[], field: keyof CompanyExpenseAnalysisRow, fallback: string, language: string): CompanyAnalysisGroupRow[] {
  const totals = new Map<string, number>();
  rows.forEach((row) => {
    const rawLabel = String(row[field] || "").trim();
    const label = rawLabel || fallback;
    totals.set(label, (totals.get(label) || 0) + parseAmount(row.amountValue));
  });
  const entries = [...totals.entries()].sort((left, right) => right[1] - left[1]).slice(0, 6);
  const total = entries.reduce((sum, [, amount]) => sum + amount, 0);
  const formatter = moneyFormatter(language);
  return entries.map(([label, amount]) => ({
    label,
    value: formatter.format(amount),
    percent: total ? Math.round(amount / total * 100) : 0,
  }));
}

function checkedSet(values: string[]) {
  return new Set(values.map(String));
}

function FilterGroup({
  legend,
  name,
  choices,
  selected,
  emptyLabel,
}: {
  legend: string;
  name: string;
  choices: Choice[];
  selected: string[];
  emptyLabel: string;
}) {
  const selectedValues = checkedSet(selected);
  return (
    <fieldset className="min-w-0 rounded-md border border-slate-200 p-3">
      <legend className="px-1 text-sm font-semibold text-slate-800">{legend}</legend>
      <div className="mt-2 grid max-h-44 gap-2 overflow-y-auto pr-1">
        {choices.length ? (
          choices.map((choice) => (
            <label key={`${name}-${choice.code}`} className="flex min-w-0 items-start gap-2 text-sm text-slate-700">
              <input
                name={name}
                value={choice.code}
                type="checkbox"
                defaultChecked={selectedValues.has(String(choice.code))}
                className="mt-0.5 h-4 w-4 shrink-0"
              />
              <span className="min-w-0 break-words">{choice.label}</span>
            </label>
          ))
        ) : (
          <p className="text-sm text-slate-500">{emptyLabel}</p>
        )}
      </div>
    </fieldset>
  );
}

function BreakdownCard({ title, rows, emptyLabel }: { title: string; rows: CompanyAnalysisGroupRow[]; emptyLabel: string }) {
  return (
    <Card>
      <CardHeader>
        <h2 className="text-lg font-semibold text-slate-950">{title}</h2>
      </CardHeader>
      <CardContent className="space-y-3">
        {rows.length ? (
          rows.map((row) => (
            <div key={row.label} className="space-y-1.5">
              <div className="flex items-center justify-between gap-3 text-sm">
                <span className="min-w-0 truncate font-medium text-slate-700">{row.label}</span>
                <strong className="shrink-0 text-slate-950">{row.value}</strong>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                <div className="h-full rounded-full bg-emerald-500" style={{ width: `${Math.min(100, Math.max(0, row.percent))}%` }} />
              </div>
            </div>
          ))
        ) : (
          <p className="text-sm text-slate-500">{emptyLabel}</p>
        )}
      </CardContent>
    </Card>
  );
}

function HiddenCurrentFilters({ payload, excludedIds }: { payload: CompanyExpenseAnalysisPayload; excludedIds: string[] }) {
  return (
    <>
      <input type="hidden" name="start_date" value={payload.period.startDate} />
      <input type="hidden" name="end_date" value={payload.period.endDate} />
      <input type="hidden" name="excluded_ids" value={excludedIds.join(",")} />
      {(Object.keys(queryNames) as FilterKey[]).flatMap((key) =>
        payload.filters[key].map((value) => (
          <input key={`${key}-${value}`} type="hidden" name={`${queryNames[key]}[]`} value={value} />
        )),
      )}
    </>
  );
}

export function CompanyExpenseAnalysisClient({ payload, translations, saveAction, deleteAction }: CompanyExpenseAnalysisClientProps) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [excludedIds, setExcludedIds] = useState<string[]>(payload.filters.excludedIds);
  const [saveState, saveFormAction, saving] = useActionState(saveAction, initialMutationState);
  const [deleteState, deleteFormAction, deleting] = useActionState(deleteAction, initialMutationState);
  const excludedSet = useMemo(() => checkedSet(excludedIds), [excludedIds]);
  const includedRows = useMemo(
    () => payload.rows.filter((row) => !excludedSet.has(String(row.id))),
    [excludedSet, payload.rows],
  );
  const excludedRows = useMemo(
    () => payload.rows.filter((row) => excludedSet.has(String(row.id))),
    [excludedSet, payload.rows],
  );
  const formatter = moneyFormatter(payload.language);
  const percent = percentFormatter(payload.language);
  const selectedTotal = includedRows.reduce((sum, row) => sum + parseAmount(row.amountValue), 0);
  const excludedTotal = excludedRows.reduce((sum, row) => sum + parseAmount(row.amountValue), 0);
  const incomeTotal = parseAmount(payload.summary.income_total_value);
  const incomeRatio = incomeTotal ? selectedTotal / incomeTotal * 100 : 0;
  const undefinedLabel = t("undefined", "Not set");
  const emptyLabel = t("company_no_records", "No records");
  const categoryRows = groupRows(includedRows, "category", undefinedLabel, payload.language);
  const recordTypeRows = groupRows(includedRows, "recordTypeLabel", undefinedLabel, payload.language);
  const entityRows = groupRows(includedRows, "entity", undefinedLabel, payload.language);
  const workerRows = groupRows(includedRows, "worker", undefinedLabel, payload.language);

  function toggleExcluded(id: number, checked: boolean) {
    setExcludedIds((current) => {
      const next = new Set(current);
      if (checked) {
        next.add(String(id));
      } else {
        next.delete(String(id));
      }
      return [...next].sort((left, right) => Number(left) - Number(right));
    });
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="p-4">
          <form action="/tracker/company/reports/expenses/" className="space-y-4">
            <input type="hidden" name="excluded_ids" value={excludedIds.join(",")} />
            <div className="grid gap-3 sm:grid-cols-[minmax(0,160px)_minmax(0,160px)_auto] sm:items-end">
              <label className="space-y-1.5">
                <span className="text-sm font-medium text-slate-700">{t("company_field_start_date", "Start date")}</span>
                <Input name="start_date" type="date" defaultValue={payload.period.startDate} />
              </label>
              <label className="space-y-1.5">
                <span className="text-sm font-medium text-slate-700">{t("company_field_end_date", "End date")}</span>
                <Input name="end_date" type="date" defaultValue={payload.period.endDate} />
              </label>
              <div className="flex flex-wrap gap-2">
                <Button>
                  <Check className="h-4 w-4" />
                  {t("company_apply_filters", "Apply filters")}
                </Button>
                <Button asChild variant="secondary">
                  <Link href="/tracker/company/reports/expenses/">{t("company_clear_filters", "Clear")}</Link>
                </Button>
              </div>
            </div>

            <div className="grid gap-3 lg:grid-cols-3">
              <FilterGroup legend={t("company_field_record_type", "Record type")} name="record_type" choices={payload.choices.recordTypes} selected={payload.filters.recordTypes} emptyLabel={emptyLabel} />
              <FilterGroup legend={t("company_field_category", "Category")} name="category" choices={payload.choices.categories} selected={payload.filters.categories} emptyLabel={emptyLabel} />
              <FilterGroup legend={t("company_field_counterparty", "Counterparty")} name="counterparty" choices={payload.choices.counterparties} selected={payload.filters.counterparties} emptyLabel={t("company_no_entities", "No entities")} />
            </div>

            <details className="rounded-md border border-slate-200 p-3">
              <summary className="cursor-pointer text-sm font-semibold text-slate-800">{t("company_advanced_report_filters", "Advanced report filters")}</summary>
              <div className="mt-3 grid gap-3 lg:grid-cols-3">
                <FilterGroup legend={t("company_employee", "Employee")} name="employee" choices={payload.choices.employees} selected={payload.filters.employees} emptyLabel={t("company_no_employees", "No employees registered")} />
                <FilterGroup legend={t("company_field_service_kind", "Service kind")} name="service_kind" choices={payload.choices.serviceKinds} selected={payload.filters.serviceKinds} emptyLabel={emptyLabel} />
                <FilterGroup legend={t("company_field_cost_center", "Cost center")} name="cost_center" choices={payload.choices.costCenters} selected={payload.filters.costCenters} emptyLabel={emptyLabel} />
                <FilterGroup legend={t("company_field_payment_status", "Payment status")} name="payment_status" choices={payload.choices.paymentStatuses} selected={payload.filters.paymentStatuses} emptyLabel={emptyLabel} />
              </div>
            </details>
          </form>
        </CardContent>
      </Card>

      <section className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">{t("company_saved_views", "Saved views")}</h2>
          </CardHeader>
          <CardContent className="space-y-4">
            <form action="/tracker/company/reports/expenses/" className="grid gap-3 sm:grid-cols-[1fr_auto]">
              <label className="space-y-1.5">
                <span className="text-sm font-medium text-slate-700">{t("company_load_view", "Load view")}</span>
                <select
                  name="saved_view"
                  defaultValue={payload.filters.loadedSavedViewId}
                  className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
                >
                  <option value="">{t("company_select_saved_view", "Select saved view")}</option>
                  {payload.savedViews.map((view) => (
                    <option key={view.id} value={view.id}>
                      {view.name}{view.isDefault ? ` · ${t("company_default", "Default")}` : ""}
                    </option>
                  ))}
                </select>
              </label>
              <Button variant="secondary" className="self-end">{t("company_load", "Load")}</Button>
            </form>

            {deleteState.status !== "idle" ? (
              <p className={`rounded-md px-3 py-2 text-sm ${deleteState.status === "error" ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>
                {deleteState.message}
              </p>
            ) : null}

            <div className="space-y-2">
              {payload.savedViews.length ? (
                payload.savedViews.map((view) => (
                  <form key={view.id} action={deleteFormAction} className="flex items-center justify-between gap-3 rounded-md border border-slate-200 px-3 py-2">
                    <input type="hidden" name="view_id" value={view.id} />
                    <span className="min-w-0 truncate text-sm text-slate-700">
                      {view.name}{view.isDefault ? ` · ${t("company_default", "Default")}` : ""}
                    </span>
                    <Button variant="secondary" size="sm" disabled={deleting} title={t("tooltip_company_delete_saved_view", "Delete this saved analysis view.")}>
                      <Trash2 className="h-4 w-4" />
                      {t("delete", "Delete")}
                    </Button>
                  </form>
                ))
              ) : (
                <p className="text-sm text-slate-500">{emptyLabel}</p>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">{t("company_save_current_selection", "Save current selection")}</h2>
            <p className="text-sm text-slate-500">{t("company_report_preset", "Report preset")}</p>
          </CardHeader>
          <CardContent>
            <form action={saveFormAction} className="grid gap-4">
              <HiddenCurrentFilters payload={payload} excludedIds={excludedIds} />
              <label className="space-y-1.5">
                <span className="text-sm font-medium text-slate-700">{t("company_view_name", "View name")}</span>
                <Input name="saved_view_name" maxLength={120} placeholder={t("company_saved_view_placeholder", "Monthly insurance review")} />
              </label>
              <label className="space-y-1.5">
                <span className="text-sm font-medium text-slate-700">{t("company_date_mode", "Date mode")}</span>
                <select name="date_range_mode" className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100">
                  <option value="custom">{t("company_date_mode_custom", "Custom")}</option>
                  <option value="current_month">{t("company_date_mode_current_month", "Current month")}</option>
                  <option value="last_30_days">{t("company_date_mode_last_30_days", "Last 30 days")}</option>
                  <option value="current_quarter">{t("company_date_mode_current_quarter", "Current quarter")}</option>
                  <option value="current_year">{t("company_date_mode_current_year", "Current year")}</option>
                </select>
              </label>
              <label className="flex items-center gap-2 text-sm text-slate-700">
                <input type="hidden" name="__checkbox" value="is_default" />
                <input type="checkbox" name="is_default" className="h-4 w-4" />
                {t("company_use_default_report_view", "Use as default report view")}
              </label>
              {saveState.status !== "idle" ? (
                <p className={`rounded-md px-3 py-2 text-sm ${saveState.status === "error" ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>
                  {saveState.message}
                </p>
              ) : null}
              <Button disabled={saving}>
                <BookmarkPlus className="h-4 w-4" />
                {saving ? t("saving", "Saving") : t("company_save_view", "Save view")}
              </Button>
            </form>
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-4 md:grid-cols-4">
        {[
          [t("company_analysis_total", "Selected total"), formatter.format(selectedTotal)],
          [t("company_analysis_movements", "Movements"), String(includedRows.length)],
          [t("company_analysis_excluded", "Excluded"), `${excludedRows.length} · ${formatter.format(excludedTotal)}`],
          [t("company_analysis_income_ratio", "% of income"), `${percent.format(incomeRatio)}%`],
        ].map(([label, value]) => (
          <Card key={label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{label}</p>
            </CardHeader>
            <CardContent>
              <strong className="text-2xl font-semibold text-slate-950">{value}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <section className="grid gap-4 lg:grid-cols-4">
        <BreakdownCard title={t("company_by_category", "By category")} rows={categoryRows} emptyLabel={emptyLabel} />
        <BreakdownCard title={t("company_by_record_type", "By record type")} rows={recordTypeRows} emptyLabel={emptyLabel} />
        <BreakdownCard title={t("company_field_counterparty", "Counterparty")} rows={entityRows} emptyLabel={emptyLabel} />
        <BreakdownCard title={t("company_employee", "Employee")} rows={workerRows} emptyLabel={emptyLabel} />
      </section>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-slate-950">{t("company_analysis_table", "Selected movements")}</h2>
            <p className="text-sm text-slate-500">
              {includedRows.length} {t("company_tabs_records", "Records")}
            </p>
          </div>
          <Button type="button" variant="secondary" onClick={() => setExcludedIds([])}>
            <RotateCcw className="h-4 w-4" />
            {t("company_analysis_clear_exclusions", "Clear exclusions")}
          </Button>
        </CardHeader>
        <CardContent className="overflow-x-auto p-0">
          <table className="min-w-[920px] text-left text-sm">
            <thead className="border-b border-slate-100 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-5 py-3">{t("company_analysis_exclude", "Exclude")}</th>
                <th className="px-5 py-3">{t("company_export_date", "Date")}</th>
                <th className="px-5 py-3">{t("company_field_description", "Description")}</th>
                <th className="px-5 py-3">{t("company_field_record_type", "Type")}</th>
                <th className="px-5 py-3">{t("company_field_category", "Category")}</th>
                <th className="px-5 py-3">{t("company_field_counterparty", "Counterparty")}</th>
                <th className="px-5 py-3">{t("company_employee", "Employee")}</th>
                <th className="px-5 py-3">{t("company_field_payment_status", "Payment status")}</th>
                <th className="px-5 py-3 text-right">{t("company_field_total_amount", "Total")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {payload.rows.length ? (
                payload.rows.map((row) => {
                  const isExcluded = excludedSet.has(String(row.id));
                  return (
                    <tr key={row.id} className={isExcluded ? "bg-slate-50 text-slate-400" : "text-slate-700"}>
                      <td className="px-5 py-3">
                        <input
                          type="checkbox"
                          checked={isExcluded}
                          onChange={(event) => toggleExcluded(row.id, event.target.checked)}
                          className="h-4 w-4"
                          aria-label={`${t("company_analysis_exclude", "Exclude")} ${row.description}`}
                        />
                      </td>
                      <td className="whitespace-nowrap px-5 py-3">{row.date || ""}</td>
                      <td className="max-w-56 px-5 py-3">
                        <Link href={row.url} className="font-medium text-slate-950 hover:text-emerald-700">
                          {row.description}
                        </Link>
                        {row.costCenter ? <span className="mt-1 block text-xs text-slate-500">{row.costCenter}</span> : null}
                      </td>
                      <td className="px-5 py-3">{row.recordTypeLabel}</td>
                      <td className="px-5 py-3">{row.category || undefinedLabel}</td>
                      <td className="px-5 py-3">{row.entity || undefinedLabel}</td>
                      <td className="px-5 py-3">{row.worker || undefinedLabel}</td>
                      <td className="px-5 py-3">{row.paymentStatusLabel}</td>
                      <td className="whitespace-nowrap px-5 py-3 text-right font-semibold text-slate-950">{row.amount}</td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={9} className="px-5 py-10 text-center text-sm text-slate-500">
                    {t("company_analysis_empty", "No movements for this selection")}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
}
