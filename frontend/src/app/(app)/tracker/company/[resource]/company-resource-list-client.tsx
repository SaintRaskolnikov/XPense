"use client";

import Link from "next/link";
import { useActionState, useMemo, useState } from "react";
import { Banknote, CheckSquare, Copy, Pencil, Square, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";
import type { CompanyResourceListPayload } from "@/types/xpense";

type CompanyResourceListClientProps = {
  resource: string;
  payload: CompanyResourceListPayload;
  translations?: TranslationMap;
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
};

function formattedAmount(value: string) {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? money(value) : value;
}

export function CompanyResourceListClient({
  resource,
  payload,
  translations,
  action,
}: CompanyResourceListClientProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [selected, setSelected] = useState<Set<number>>(() => new Set());
  const selectedCount = selected.size;
  const selectedSummary = useMemo(() => {
    if (resource !== "records" || !payload.summary || !selectedCount) {
      return payload.summary || null;
    }

    const selectedItems = payload.items.filter((item) => selected.has(item.id));
    const incoming = selectedItems.reduce(
      (total, item) => item.amountTone === "positive" ? total + Number(item.amount || 0) : total,
      0,
    );
    const outgoing = selectedItems.reduce(
      (total, item) => item.amountTone === "positive" ? total : total + Number(item.amount || 0),
      0,
    );
    return {
      total: String(incoming + outgoing),
      incoming: String(incoming),
      outgoing: String(outgoing),
      net: String(incoming - outgoing),
      unknownCount: selectedItems.filter((item) => !item.amount).length,
    };
  }, [payload.items, payload.summary, resource, selected, selectedCount]);
  const allVisibleSelected = useMemo(
    () => payload.items.length > 0 && payload.items.every((item) => selected.has(item.id)),
    [payload.items, selected],
  );
  const hasBulkActions = payload.bulkFields.length > 0 || payload.bulkDeleteEnabled;
  const canEdit = resource === "records" ? payload.profile.access.canManageRecords
    : resource === "documents" ? payload.profile.access.canManageDocuments : true;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  function toggleItem(id: number, checked: boolean) {
    setSelected((current) => {
      const next = new Set(current);
      if (checked) {
        next.add(id);
      } else {
        next.delete(id);
      }
      return next;
    });
  }

  function toggleAllVisible() {
    setSelected((current) => {
      const next = new Set(current);
      if (allVisibleSelected) {
        payload.items.forEach((item) => next.delete(item.id));
      } else {
        payload.items.forEach((item) => next.add(item.id));
      }
      return next;
    });
  }

  return (
    <>
      {resource === "records" && selectedSummary ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {selectedCount
                ? t("company_selected_movements_summary", "Selected movements")
                : t("company_filtered_movements_summary", "Filtered movements")}
            </h2>
            <p className="text-sm text-slate-500">
              {selectedCount
                ? `${selectedCount} ${t("company_selected", "selected")}`
                : t("company_summary_all_filtered", "Totals for all movements matching the current filters.")}
            </p>
            {selectedSummary.unknownCount ? <p className="text-sm text-amber-700">{t("company_partial_debt_unknown", "Some partially paid movements have an unknown outstanding amount.")}</p> : null}
          </CardHeader>
          <CardContent className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
            <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3">
              <p className="text-sm text-emerald-800">{t("company_summary_incoming", "Entries")}</p>
              <strong className="mt-1 block text-xl font-semibold text-emerald-800">{formattedAmount(selectedSummary.incoming)}</strong>
            </div>
            <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-3">
              <p className="text-sm text-rose-800">{t("company_summary_outgoing", "Exits")}</p>
              <strong className="mt-1 block text-xl font-semibold text-rose-800">{formattedAmount(selectedSummary.outgoing)}</strong>
            </div>
            <div className="rounded-md border border-slate-200 bg-white px-4 py-3">
              <p className="text-sm text-slate-500">{t("company_summary_net", "Net balance")}</p>
              <strong className={`mt-1 block text-xl font-semibold ${Number(selectedSummary.net) < 0 ? "text-rose-700" : "text-slate-950"}`}>
                {formattedAmount(selectedSummary.net)}
              </strong>
            </div>
          </CardContent>
        </Card>
      ) : null}

      <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-950">{t("company_items", "Items")}</h2>
          <p className="text-sm text-slate-500">
            {payload.pagination.total} {payload.resource.title.toLowerCase()}
          </p>
        </div>
        {payload.items.length && hasBulkActions ? (
          <Button type="button" variant="secondary" size="sm" onClick={toggleAllVisible}>
            {allVisibleSelected ? <CheckSquare className="h-4 w-4" /> : <Square className="h-4 w-4" />}
            {allVisibleSelected ? t("company_clear_selection", "Clear selection") : t("company_select_all", "Select all")}
          </Button>
        ) : null}
      </CardHeader>
      <CardContent className="p-0">
        <form action={formAction}>
          {state.message ? (
            <div className={`border-b px-5 py-3 text-sm ${state.status === "error" ? "border-rose-100 bg-rose-50 text-rose-700" : "border-emerald-100 bg-emerald-50 text-emerald-700"}`}>
              {state.message}
            </div>
          ) : null}

          {hasBulkActions ? (
            <div className="border-b border-slate-100 bg-slate-50 px-5 py-4">
              {selectedCount ? (
                <div className="grid gap-3 lg:grid-cols-[1fr_auto] lg:items-end">
                  <div className="grid gap-3 sm:grid-cols-[repeat(auto-fit,minmax(16rem,1fr))]">
                    {payload.bulkFields.map((field) => (
                      <label key={field.name} className="min-w-0 space-y-1.5">
                        <span className="text-sm font-medium text-slate-700">{field.label}</span>
                        <select
                          name={field.name}
                          className="h-10 w-full min-w-64 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
                        >
                          <option value="">{field.emptyLabel}</option>
                          {field.options.map((option) => (
                            <option key={`${field.name}-${option.code}`} value={option.code}>
                              {option.label}
                            </option>
                          ))}
                        </select>
                      </label>
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {resource === "obligations" && payload.bulkPayEnabled ? (
                      <Button type="submit" name="bulk_pay" value="1" disabled={pending}>
                        <Banknote className="h-4 w-4" />
                        {pending ? t("loading", "Loading...") : t("company_pay_selected", "Pay selected")}
                      </Button>
                    ) : (
                      <Button type="submit" disabled={pending}>
                        {pending ? t("loading", "Loading...") : t("company_update_selected", "Update selected")}
                      </Button>
                    )}
                    {payload.bulkDeleteEnabled ? (
                      <Button
                        type="submit"
                        name="bulk_delete"
                        value="1"
                        variant="danger"
                        disabled={pending}
                        onClick={(event) => {
                          if (!window.confirm(payload.bulkDeleteConfirm)) {
                            event.preventDefault();
                          }
                        }}
                      >
                        <Trash2 className="h-4 w-4" />
                        {t("company_delete_selected", "Delete selected")}
                      </Button>
                    ) : null}
                  </div>
                </div>
              ) : (
                <div className="flex items-center gap-2 text-sm text-slate-500">
                  <CheckSquare className="h-4 w-4" />
                  {t("company_select_items_bulk_hint", "Select items to edit several statuses or delete selected rows.")}
                </div>
              )}
              {selectedCount ? (
                <p className="mt-3 text-xs font-medium text-slate-500">
                  {selectedCount} {t("company_selected", "selected")}
                </p>
              ) : null}
            </div>
          ) : null}

          {payload.items.length ? (
            <div className="divide-y divide-slate-100">
              {payload.items.map((item) => (
                <article key={item.id} className="grid gap-3 px-5 py-4 transition hover:bg-slate-50 md:grid-cols-[auto_1fr_auto] md:items-center">
                  {hasBulkActions ? <label className="flex h-10 w-10 items-center justify-center rounded-md border border-slate-200 bg-white">
                    <input
                      type="checkbox"
                      name="item_ids"
                      value={item.id}
                      checked={selected.has(item.id)}
                      onChange={(event) => toggleItem(item.id, event.target.checked)}
                      className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                      aria-label={t("company_select_item", "Select item")}
                    />
                  </label> : null}
                  <Link href={`/tracker/company/${resource}/${item.id}/`} className="min-w-0">
                    <h3 className="truncate text-sm font-semibold text-slate-950">{item.title}</h3>
                    <p className="mt-1 truncate text-xs text-slate-500">{["expense-rules", "cost-centers"].includes(resource) ? payload.resource.singular : item.subtitle}</p>
                    {item.chips?.length ? (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {item.chips.map((chip) => (
                          <span key={`${item.id}-${chip}`} className="rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-600">
                            {chip}
                          </span>
                        ))}
                      </div>
                    ) : null}
                  </Link>
                  <div className="flex items-center gap-2 md:justify-end">
                    {item.amount ? (
                      <strong className={`text-sm ${item.amountTone === "negative" ? "text-rose-700" : item.amountTone === "positive" ? "text-emerald-700" : "text-slate-950"}`}>
                        {formattedAmount(item.amount)}
                      </strong>
                    ) : resource === "records" ? <span className="text-sm text-amber-700">{t("company_debt_amount_unknown", "Outstanding amount unknown")}</span> : null}
                    {canEdit && !item.isSettlementMovement ? <Button asChild variant="secondary" size="sm">
                      <Link href={`/tracker/company/${resource}/${item.id}/edit/`}>
                        <Pencil className="h-4 w-4" />
                        {t("edit", "Edit")}
                      </Link>
                    </Button> : null}
                    {resource === "records" && canEdit && !item.isSettlementMovement ? (
                      <Button asChild variant="secondary" size="sm">
                        <Link href={`/tracker/company/records/add/?repeat=${item.id}`}>
                          <Copy className="h-4 w-4" />
                          {t("company_repeat_movement", "Repeat")}
                        </Link>
                      </Button>
                    ) : null}
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <p className="px-5 py-10 text-sm text-slate-500">{payload.emptyMessage}</p>
          )}
        </form>
      </CardContent>
      </Card>
    </>
  );
}
